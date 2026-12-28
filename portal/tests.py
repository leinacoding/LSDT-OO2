import json
import os
import subprocess
import sys
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.exceptions import ValidationError
from django.core.management import call_command, CommandError
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from .models import AccessCode, AdvertisementCampaign, Announcement, AuditLog, CampaignAttribution, CampaignCommission, CampaignProofSubmission, CampaignVisit, Category, CommissionWithdrawal, DashboardAdvertisement, DashboardAdvertisementDismissal, DigitalListing, DeviceListing, DocumentCommentReaction, DocumentDownload, DocumentViewRequest, DownloadRequest, EmployerProfile, HomePageTraffic, Job, JobApplication, MediaAsset, UserWorkspace, NavigationLink, Notification, Payment, PortfolioItem, Project, ProjectComment, ProjectProgress, ProjectProposal, ProjectProposalAttachment, ReferralAttribution, ReferralClick, ReferralCommission, ReferralLink, RepairService, Service, SiteSection, SocialLink, StylePreference, SupportTicket, SystemSetting, UserProfile, WorkDocument, WorkProfile, validate_portal_upload
from .admin_area.backend.registry import ADMIN_MODULES
from .campaigns import award_campaign_commission
from .views import RegistrationForm
from .password_validation import RoleBasedMinimumLengthValidator
from .workflow import update_proposal


def image_upload(name, image_format):
    buffer = BytesIO()
    Image.new('RGB', (2, 2), color=(100, 140, 110)).save(buffer, format=image_format)
    content_type = 'image/jpeg' if image_format == 'JPEG' else 'image/png'
    return SimpleUploadedFile(name, buffer.getvalue(), content_type=content_type)


class DeploymentSettingsTests(SimpleTestCase):
    def test_debug_mode_rejects_non_local_allowed_hosts(self):
        environment = os.environ.copy()
        environment.pop('DJANGO_DEBUG', None)
        environment['DJANGO_ALLOWED_HOSTS'] = 'portal.example.test'
        result = subprocess.run(
            [sys.executable, '-c', 'import config.settings'],
            cwd=os.path.dirname(os.path.dirname(__file__)),
            env=environment,
            capture_output=True,
            text=True,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Set DJANGO_DEBUG=False', result.stderr)


class PortalFlowTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user(
            username='tester',
            email='tester@example.com',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=self.user, role='super_admin')
        self.category = Category.objects.create(name='Development')
        self.service = Service.objects.create(category=self.category, title='Django Development')
        self.project = Project.objects.create(
            title='Private project',
            summary='A protected deliverable.',
            price=100,
            download_file=SimpleUploadedFile('deliverable.txt', b'private file'),
            download_ready=True,
        )

    def test_homepage_separates_device_repair_and_support_listings(self):
        DeviceListing.objects.create(
            title='LSDT Laptop',
            brand='Test Brand',
            model='T1',
            specifications='16 GB RAM\n512 GB SSD',
            condition='new',
            price='80000',
            stock_quantity=3,
            location='LSDT shop',
            image=image_upload('laptop.png', 'PNG'),
            image_display_style='3d',
        )
        RepairService.objects.create(
            title='Screen replacement',
            device_types='Laptop and tablet',
            description='Screen diagnosis and replacement.',
            starting_price='5000',
            turnaround='Same day',
            location='LSDT workshop',
            image_display_style='3d',
        )
        DigitalListing.objects.create(
            title='Remote IT support',
            listing_type='support',
            description='Remote troubleshooting and setup.',
            price='2000',
            stock_quantity=10,
            image_display_style='3d',
        )

        response = self.client.get(reverse('home'))

        self.assertEqual(
            response.content.decode().count('<span class="btn-51" aria-hidden="true">'),
            Category.objects.count(),
        )
        self.assertContains(response, 'home-page')
        self.assertContains(response, '/static/css/home-page.css')
        self.assertNotContains(response, 'Explore</span>')
        self.assertNotContains(response, '<strong>Service areas</strong>')
        self.assertNotContains(response, 'areas available</small>')
        self.assertContains(response, f'href="?category={self.category.pk}"')
        self.assertContains(response, 'id="laptop-sales"')
        self.assertContains(response, 'id="repairs"')
        self.assertContains(response, 'id="products-and-support"')
        self.assertContains(response, 'LSDT Laptop')
        self.assertEqual(
            response.content.decode().count('lsdt-listing-card-3d'),
            3,
        )
        self.assertContains(response, 'Screen replacement')
        self.assertContains(response, 'Remote IT support')

    def test_homepage_traffic_counts_sessions_and_page_views_by_device(self):
        mobile_client = self.client_class()
        mobile_headers = {
            'HTTP_USER_AGENT': 'Mozilla/5.0 (Linux; Android 14; Pixel) Mobile',
        }
        mobile_client.get(reverse('home'), **mobile_headers)
        mobile_client.get(reverse('home'), **mobile_headers)

        desktop_client = self.client_class()
        desktop_client.get(
            reverse('home'),
            HTTP_USER_AGENT='Mozilla/5.0 (Windows NT 10.0; Win64; x64)',
        )
        tablet_client = self.client_class()
        tablet_client.get(
            reverse('home'),
            HTTP_USER_AGENT=(
                'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15) '
                'AppleWebKit/605.1.15 (KHTML, like Gecko) '
                'Version/17.0 Mobile/15E148 Safari/604.1'
            ),
        )

        today = timezone.localdate()
        mobile_traffic = HomePageTraffic.objects.get(date=today, device_type='mobile')
        desktop_traffic = HomePageTraffic.objects.get(date=today, device_type='desktop')
        tablet_traffic = HomePageTraffic.objects.get(date=today, device_type='tablet')
        self.assertEqual(mobile_traffic.page_views, 2)
        self.assertEqual(mobile_traffic.unique_daily_sessions, 1)
        self.assertEqual(desktop_traffic.page_views, 1)
        self.assertEqual(desktop_traffic.unique_daily_sessions, 1)
        self.assertEqual(tablet_traffic.unique_daily_sessions, 1)

        self.client.force_login(self.user)
        insights = self.client.get(reverse('admin_module', args=['analytics']))
        self.assertContains(insights, 'Homepage visits by device')
        self.assertContains(insights, 'Mobile')
        device_metrics = {
            device['label']: device
            for device in insights.context['homepage_traffic_devices']
        }
        self.assertEqual(device_metrics['Mobile']['page_views'], 2)
        self.assertEqual(device_metrics['Mobile']['unique_daily_sessions'], 1)
        self.assertEqual(device_metrics['Desktop']['page_views'], 1)
        self.assertEqual(device_metrics['Tablet']['unique_daily_sessions'], 1)

    def test_admin_can_mark_device_sold_and_public_listing_shows_status(self):
        device = DeviceListing.objects.create(
            title='Sold test laptop',
            stock_quantity=2,
            image_url='https://example.com/sold-laptop.jpg',
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse('admin_device_mark_sold', args=[device.pk]),
        )

        self.assertRedirects(response, reverse('admin_module', args=['devices']))
        device.refresh_from_db()
        self.assertTrue(device.is_sold)
        self.assertFalse(device.is_available)
        self.assertEqual(device.stock_quantity, 0)
        self.assertEqual(
            AuditLog.objects.filter(
                action='Marked device as sold',
                object_id=str(device.pk),
            ).count(),
            1,
        )
        public_response = self.client.get(reverse('home'))
        self.assertContains(public_response, 'Already sold')
        self.assertNotContains(public_response, 'Ask to buy')

    def test_storefront_catalogues_paginate_independently_at_eighteen_items(self):
        for number in range(19):
            DeviceListing.objects.create(
                title=f'Paged device {number:02d}',
                image_url=f'https://example.com/device-{number}.jpg',
            )
        RepairService.objects.create(
            title='Independent repair page',
            device_types='Laptop',
            description='A repair catalogue entry.',
            image_url='https://example.com/repair.jpg',
        )
        DigitalListing.objects.create(
            title='Independent product page',
            description='A product catalogue entry.',
            image_url='https://example.com/product.jpg',
        )

        first_page = self.client.get(reverse('home'))
        self.assertContains(first_page, 'Paged device 18')
        self.assertNotContains(first_page, 'Paged device 00')
        self.assertContains(first_page, 'Independent repair page')
        self.assertContains(first_page, 'Independent product page')
        self.assertContains(first_page, 'Page 1 of 2')

        second_page = self.client.get(reverse('home'), {
            'devices_page': '2',
            'repairs_page': '1',
            'products_page': '1',
        })
        self.assertContains(second_page, 'Paged device 00')
        self.assertNotContains(second_page, 'Paged device 18')
        self.assertContains(second_page, 'Independent repair page')
        self.assertContains(second_page, 'Independent product page')
        self.assertContains(
            second_page,
            '?devices_page=1&amp;repairs_page=1&amp;products_page=1',
        )

    def test_admin_manages_and_publishes_each_storefront_independently(self):
        self.client.force_login(self.user)
        catalogues = (
            (
                'devices',
                DeviceListing,
                {
                    'title': 'Managed laptop',
                    'machine_type': 'laptop',
                    'brand': 'LSDT',
                    'model': 'Workstation',
                    'processor': 'Core i7',
                    'ram': '16 GB',
                    'storage': '512 GB SSD',
                    'description': 'A managed public device.',
                    'specifications': '',
                    'condition': 'new',
                    'price': '75000',
                    'stock_quantity': '3',
                    'is_available': 'on',
                    'location': 'Nairobi',
                    'image_url': 'https://example.com/laptop.jpg',
                    'action_url': '',
                    'is_published': 'on',
                    'image_display_style': '3d',
                },
            ),
            (
                'repairs',
                RepairService,
                {
                    'title': 'Managed repair',
                    'repair_type': 'laptop',
                    'device_types': 'Laptops',
                    'description': 'A managed public repair service.',
                    'starting_price': '2500',
                    'turnaround': 'One day',
                    'is_available': 'on',
                    'location': 'Nairobi',
                    'image_url': '',
                    'image_display_style': 'image',
                    'action_url': '',
                    'is_published': 'on',
                },
            ),
            (
                'digital-listings',
                DigitalListing,
                {
                    'title': 'Managed support package',
                    'listing_type': 'support',
                    'category': 'technical-support',
                    'description': 'A managed public support package.',
                    'price': '1500',
                    'stock_quantity': '1',
                    'is_available': 'on',
                    'location': 'Online',
                    'image_url': 'https://example.com/support.jpg',
                    'image_display_style': 'image',
                    'action_url': '',
                    'is_published': 'on',
                },
            ),
        )

        records = {}
        for module_name, model, form_data in catalogues:
            post_data = dict(form_data)
            if module_name == 'repairs':
                post_data['image'] = image_upload('managed-repair.png', 'PNG')
            response = self.client.post(
                reverse('admin_module_add', args=[module_name]),
                post_data,
            )
            self.assertRedirects(
                response,
                reverse('admin_module', args=[module_name]),
            )
            record = model.objects.get(title=form_data['title'])
            records[module_name] = record
            if module_name == 'devices':
                self.assertEqual(record.image_display_style, '3d')
            self.assertContains(
                self.client.get(reverse('admin_module', args=[module_name])),
                reverse('admin_module_edit', args=[module_name, record.pk]),
            )
            self.assertContains(
                self.client.get(reverse('admin_module', args=[module_name])),
                reverse('admin_module_delete', args=[module_name, record.pk]),
            )

        home_response = self.client.get(reverse('home'))
        for _, _, form_data in catalogues:
            self.assertContains(home_response, form_data['title'])
        self.assertContains(home_response, 'lsdt-listing-card-3d')
        self.assertContains(home_response, records['repairs'].image.url)

        for module_name, _, _ in catalogues:
            form_response = self.client.get(
                reverse('admin_module_add', args=[module_name]),
            )
            self.assertContains(form_response, 'name="image_display_style"')
            self.assertContains(form_response, '3D card effect')

        device_data = dict(catalogues[0][2], title='Updated managed laptop')
        edit_response = self.client.post(
            reverse('admin_module_edit', args=['devices', records['devices'].pk]),
            device_data,
        )
        self.assertRedirects(edit_response, reverse('admin_module', args=['devices']))
        self.assertContains(self.client.get(reverse('home')), 'Updated managed laptop')

        delete_response = self.client.post(
            reverse('admin_module_delete', args=['devices', records['devices'].pk]),
        )
        self.assertRedirects(delete_response, reverse('admin_module', args=['devices']))
        self.assertFalse(DeviceListing.objects.filter(pk=records['devices'].pk).exists())
        self.assertNotContains(self.client.get(reverse('home')), 'Updated managed laptop')

    def test_public_detail_pages_do_not_reserve_an_empty_right_sidebar(self):
        right_sidebar = SiteSection.objects.create(
            slug='empty-detail-sidebar',
            section_type='right_sidebar',
        )
        responses = (
            self.client.get(reverse('service_detail', args=[self.service.pk])),
            self.client.get(reverse('project_detail', args=[self.project.pk])),
        )
        for response in responses:
            self.assertContains(response, 'class="detail-shell inner-page">')
            self.assertNotContains(response, 'aria-label="Portal updates and media"')

        right_sidebar.content = '<aside class="right-panel">Useful updates</aside>'
        right_sidebar.save(update_fields=['content'])
        response = self.client.get(reverse('service_detail', args=[self.service.pk]))
        self.assertContains(response, 'class="detail-shell inner-page has-right-sidebar"')
        self.assertContains(response, 'Useful updates')

    def test_student_dashboard_shows_assigned_workspace_panels(self):
        student = get_user_model().objects.create_user(username='clean_student', password='strong-password-123')
        UserProfile.objects.create(user=student, role='student')
        document = WorkDocument.objects.create(
            owner=student,
            title='Completed student work',
            file=SimpleUploadedFile('completed.txt', b'Finished work'),
            progress_status='completed',
            progress_percent=0,
        )
        self.client.force_login(student)

        response = self.client.get(reverse('student_dashboard'))

        document.refresh_from_db()
        self.assertEqual(document.progress_percent, 100)
        self.assertContains(response, 'Completed student work')
        self.assertContains(response, reverse('work_document_view', args=[document.pk]))
        self.assertContains(response, 'id="user-overview"')
        self.assertContains(response, 'id="user-files"')
        self.assertContains(response, 'id="user-requests"')
        self.assertContains(response, 'id="user-support"')
        self.assertContains(response, 'id="campaigns"')
        self.assertContains(response, 'data-user-support-open')
        self.assertContains(response, 'data-user-request-open')
        self.assertContains(response, 'admin-media/leina_system.jpeg')
        self.assertNotContains(response, 'Quick start')
        self.assertNotContains(response, 'How to use this section')
        work_response = self.client.get(reverse('work_dashboard'), follow=True)
        self.assertContains(work_response, 'Completed student work')
        self.assertContains(work_response, reverse('work_document_view', args=[document.pk]))
        self.assertContains(work_response, reverse('download_work_document', args=[document.pk]))

    def test_student_overview_keeps_due_payment_action_without_file_panels(self):
        student = get_user_model().objects.create_user(username='proposal_actions_student', password='strong-password-123')
        UserProfile.objects.create(user=student, role='student')
        proposal = ProjectProposal.objects.create(
            user=student,
            title='Completed proposal',
            price=125,
            status='awaiting_payment',
        )
        document = WorkDocument.objects.create(
            owner=student,
            proposal=proposal,
            title='Proposal deliverable',
            file=SimpleUploadedFile('proposal.txt', b'Completed deliverable'),
            progress_status='completed',
        )
        self.addCleanup(document.file.storage.delete, document.file.name)
        self.client.force_login(student)

        response = self.client.get(reverse('student_dashboard'))

        self.assertContains(response, proposal.title)
        self.assertContains(response, reverse('pay_for_proposal', args=[proposal.pk]))
        self.assertContains(response, 'Proposal deliverable')
        self.assertContains(response, reverse('work_document_view', args=[document.pk]))
        self.assertNotContains(response, reverse('download_work_document', args=[document.pk]))
        work_response = self.client.get(reverse('work_dashboard'), follow=True)
        self.assertContains(work_response, 'Continue payment')
        self.assertNotContains(work_response, reverse('download_work_document', args=[document.pk]))

    def test_signed_in_dashboard_keeps_home_and_account_navigation_distinct(self):
        student = get_user_model().objects.create_user(username='private_student', password='strong-password-123')
        UserProfile.objects.create(user=student, role='student')
        self.client.force_login(student)

        response = self.client.get(reverse('student_dashboard'))

        self.assertContains(response, 'user-workspace.css')
        self.assertNotContains(response, 'class="brand" href="/" aria-label="LSDT home"')
        self.assertNotContains(response, 'class="profile-link" href="/dashboard/">private_student</a>')
        self.assertContains(response, f'href="{reverse("user_dashboard")}#user-overview"')
        self.assertEqual(response.content.decode().count('Sign out'), 1)

        home_response = self.client.get(reverse('home'))
        self.assertContains(home_response, 'class="brand" href="/" aria-label="LSDT home"')
        self.assertEqual(home_response.content.decode().count('Sign out'), 1)

    def test_banner_options_scroll_to_listings_without_opening_helper(self):
        response = self.client.get(reverse('home'))
        page = response.content.decode()

        self.assertContains(response, 'data-lsdt-view="laptop-sales"')
        self.assertContains(response, 'data-lsdt-view="repairs"')
        self.assertContains(response, 'data-lsdt-view="products-and-support"')
        self.assertNotContains(response, 'Guided design helper')
        self.assertNotContains(response, 'design-helper-dialog')
        self.assertNotContains(response, 'Find the right technical path.')

    def test_company_assistant_rejects_invalid_service_area(self):
        response = self.client.post(
            reverse('company_assistant_request'),
            {'type': 'other', 'goal': 'General help'},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'Choose a valid LSDT service area', status_code=400)

    @override_settings(OPENAI_API_KEY='')
    def test_company_assistant_reports_missing_live_configuration(self):
        response = self.client.post(
            reverse('company_assistant_request'),
            {'type': 'software', 'goal': 'Build a clinic booking system', 'audience': 'Patients', 'needs': 'Appointments'},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 503)
        self.assertTrue(response.json()['configuration_required'])

    @override_settings(OPENAI_API_KEY='test-key', OPENAI_MODEL='gpt-4o-mini')
    @patch('portal.frontend.home.views.urllib_request.urlopen')
    def test_company_assistant_calls_openai_only_for_submitted_request(self, urlopen):
        urlopen.return_value.__enter__.return_value.read.return_value = (
            b'{"choices":[{"message":{"content":"Recommended LSDT scope: clinic booking system"}}]}'
        )

        response = self.client.post(
            reverse('company_assistant_request'),
            {'type': 'software', 'goal': 'Build a clinic booking system', 'audience': 'Patients', 'needs': 'Appointments'},
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn('clinic booking system', response.json()['answer'])
        api_request = urlopen.call_args.args[0]
        self.assertIn('/chat/completions', api_request.full_url)
        self.assertIn('Bearer test-key', api_request.headers['Authorization'])

    def test_home_page_navbar_includes_requested_sections(self):
        response = self.client.get(reverse('home'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(response['X-Frame-Options'], 'DENY')
        self.assertEqual(response['Referrer-Policy'], 'same-origin')
        self.assertContains(response, 'class="brand-mark"')
        self.assertContains(response, 'css/branding.css')
        self.assertContains(response, 'css/app-ui.css')
        self.assertContains(response, 'css/boundaries.css')
        self.assertNotContains(response, 'googlelogo')
        for label in ['About', 'Services', 'Portfolio', 'Skills', 'Hire Me', 'Jobs', 'Consultations', 'Blog', 'Resources']:
            self.assertContains(response, label)
        self.assertNotContains(response, '<span class="button_text">Contact</span>')
        self.assertContains(response, 'href="/#hire-me"')
        self.assertContains(response, 'class="main-nav-link btn-65')
        self.assertContains(response, 'data-nav-toggle')
        self.assertContains(response, 'id="main-nav-panel"')
        self.assertNotContains(response, 'main-nav-brand')
        self.assertContains(response, 'id="about"')
        self.assertContains(response, 'id="hire-me"')
        self.assertEqual(response.content.decode().count('id="contact"'), 1)
        self.assertContains(response, 'Computer Science graduate with certificate, diploma, and degree-level training.')
        self.assertContains(response, 'Application development: feature planning')
        self.assertContains(response, 'LAN and Wi-Fi setup')
        self.assertContains(response, 'Agree on schedule and milestones')
        self.assertContains(response, '<li>Phone: 0780392384</li>')
        self.assertContains(response, 'tel:0780392384')
        self.assertContains(response, 'mailto:lsdtcomapny@gmail.com')
        self.assertContains(response, 'class="main-nav-contact-link btn-65" href="tel:0780392384"')
        self.assertContains(response, 'class="main-nav-contact-link btn-65" href="mailto:lsdtcomapny@gmail.com"')
        self.assertContains(response, '0780392384')
        self.assertContains(response, 'lsdtcomapny@gmail.com')
        page = response.content.decode()
        self.assertLess(page.index('class="portal-banner"'), page.index('class="main-nav"'))
        self.assertLess(page.index('class="main-nav"'), page.index('class="portal-grid'))

    def test_navbar_center_sections_are_available_with_a_category_selected(self):
        response = self.client.get(reverse('home'), {'category': self.category.pk})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['selected_category'], self.category)
        self.assertContains(response, 'studio-overview home-default-hero nav-context-only')
        for section_id in ['about', 'services', 'portfolio', 'skills', 'hire-me', 'jobs', 'consultations', 'blog', 'resources']:
            self.assertContains(response, f'id="{section_id}"')

    def test_admin_can_create_navigation_link_with_center_content(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)

        response = self.client.post(reverse('admin_module_add', args=['navigation-links']), {
            'label': 'AI Lab',
            'url': '/#ai-lab',
            'center_content': 'Custom AI section content',
            'kind': 'link',
            'is_active': 'on',
            'sort_order': 110,
        })

        self.assertRedirects(response, reverse('admin_module', args=['navigation-links']))
        self.assertTrue(NavigationLink.objects.filter(label='AI Lab').exists())
        home_response = self.client.get(reverse('home'))
        self.assertContains(home_response, 'href="/#ai-lab"')
        self.assertContains(home_response, 'id="ai-lab"')
        self.assertContains(home_response, 'Custom AI section content')

    def test_navigation_sections_share_about_description_and_bullet_layout(self):
        about = NavigationLink.objects.get(label='About')
        about.center_content = 'Thoughtful digital systems.\n\nBusiness-first thinking\nClean product design'
        about.save()
        NavigationLink.objects.create(
            label='AI Lab',
            url='/#ai-lab',
            center_content='Practical AI solutions.\n\nUseful automation\nResponsible design',
            kind='link',
            is_active=True,
            sort_order=110,
        )

        response = self.client.get(reverse('home'))

        self.assertContains(response, '<article class="studio-panel" id="about">')
        self.assertContains(response, '<article class="studio-panel" id="ai-lab">')
        for content in [
            '<p>Thoughtful digital systems.</p>',
            '<li>Business-first thinking</li>',
            '<li>Clean product design</li>',
            '<p>Practical AI solutions.</p>',
            '<li>Useful automation</li>',
            '<li>Responsible design</li>',
        ]:
            self.assertContains(response, content)

    def test_admin_must_add_center_content_for_same_page_navigation_link(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)

        response = self.client.post(reverse('admin_module_add', args=['navigation-links']), {
            'label': 'Empty section',
            'url': '/#empty-section',
            'center_content': '',
            'kind': 'link',
            'is_active': 'on',
            'sort_order': 120,
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Add the text to display in the center panel')
        self.assertFalse(NavigationLink.objects.filter(label='Empty section').exists())

    def test_admin_cannot_add_javascript_navigation_destination(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)

        response = self.client.post(reverse('admin_module_add', args=['navigation-links']), {
            'label': 'Unsafe link',
            'url': 'javascript:alert(1)',
            'center_content': '',
            'kind': 'link',
            'is_active': 'on',
            'sort_order': 120,
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Use a local path, an HTTP(S) URL')
        self.assertFalse(NavigationLink.objects.filter(label='Unsafe link').exists())

    def test_navigation_center_content_is_rendered_as_escaped_text(self):
        link = NavigationLink.objects.get(label='About')
        link.center_content = '<script>alert(1)</script>'
        link.save()

        response = self.client.get(reverse('home'))

        self.assertContains(response, '&lt;script&gt;alert(1)&lt;/script&gt;')
        self.assertNotContains(response, '<script>alert(1)</script>')

    def test_registration_page_uses_shared_auth_assets(self):
        response = self.client.get(reverse('register'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'css/auth.css')
        self.assertContains(response, 'js/auth.js')
        self.assertContains(response, 'auth-register-card')
        self.assertNotContains(response, '<style>')
        self.assertNotContains(response, 'countryOptions.sort')

    def test_banner_capabilities_link_to_independent_storefront_sections(self):
        response = self.client.get(reverse('home'))

        for section in ['laptop-sales', 'repairs', 'products-and-support']:
            self.assertContains(response, f'data-lsdt-view="{section}"')
        self.assertEqual(response.content.decode().count('aria-controls="lsdt-business-areas"'), 3)
        self.assertEqual(response.content.decode().count('aria-pressed="false"'), 3)
        self.assertEqual(
            response.content.decode().count('class="banner-capability-photo banner-capability-photo-'),
            3,
        )
        for photo in ['laptops.jpg', 'repairs.jpg', 'support.jpg']:
            self.assertContains(response, f'images/service-areas/{photo}')
        self.assertContains(response, 'Browse available devices')
        self.assertContains(response, 'Find device repair help')
        self.assertContains(response, 'Explore digital services')
        self.assertNotContains(response, 'id="design-helper-dialog"')
        self.assertNotContains(response, 'Guided design helper')

    def test_public_header_has_clear_login_action(self):
        response = self.client.get(reverse('home'))

        self.assertContains(response, 'class="btn btn-accent btn-sm login-action"')
        self.assertContains(response, f'href="{reverse("login")}"')
        self.assertContains(response, 'aria-label="Log in to your account"')
        self.assertContains(response, '<span>Login</span>')

    def test_home_jobs_panel_links_to_the_work_board(self):
        response = self.client.get(reverse('home'))

        self.assertContains(response, reverse('work_board'))
        self.assertContains(response, 'Browse available work')

    def test_active_center_content_does_not_replace_interactive_home_sections(self):
        SiteSection.objects.create(
            slug='admin-center-copy',
            section_type='center_content',
            content='<p>Legacy admin center copy</p>',
            is_active=True,
        )

        response = self.client.get(reverse('home'))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'studio-empty-state')
        self.assertContains(response, 'id="services"')
        self.assertNotContains(response, 'Legacy admin center copy')

    def test_default_center_image_hides_when_navbar_or_sidebar_are_active(self):
        SiteSection.objects.create(
            slug='nav-custom',
            section_type='nav_bar',
            content='<nav><a href="#">Custom nav</a></nav>',
            is_active=True,
        )
        SiteSection.objects.create(
            slug='sidebar-custom',
            section_type='left_sidebar',
            content='<aside><a href="#">Custom links</a></aside>',
            is_active=True,
        )

        response = self.client.get(reverse('home'))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'studio-empty-state')

    def test_default_center_image_state_is_available_for_empty_homepage(self):
        response = self.client.get(reverse('home'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'home-default-hero')

    def test_home_search_filters_job_areas_and_services_and_keeps_query_visible(self):
        matching_category = Category.objects.create(name='Hardware Support')
        matching_service = Service.objects.create(
            category=matching_category,
            title='ScreenHingeRepair',
        )
        Service.objects.create(category=matching_category, title='BatteryReplacementUnique')
        nonmatching_category = Category.objects.create(name='NonmatchingJobAreaXYZ')
        Service.objects.create(category=nonmatching_category, title='Logo design')

        search_response = self.client.get(reverse('home'), {'q': 'ScreenHingeRepair'})

        self.assertEqual(search_response.status_code, 200)
        self.assertContains(search_response, 'value="ScreenHingeRepair"')
        self.assertContains(search_response, 'Search job areas')
        self.assertContains(search_response, 'Clear search')
        self.assertNotContains(search_response, 'oninput=')
        self.assertContains(search_response, matching_category.name)
        self.assertNotContains(search_response, nonmatching_category.name)

        category_response = self.client.get(
            reverse('home'),
            {'category': matching_category.pk, 'q': 'ScreenHingeRepair'},
        )
        self.assertContains(category_response, matching_service.title)
        self.assertNotContains(category_response, 'BatteryReplacementUnique')
        self.assertEqual(
            list(category_response.context['selected_category_services']),
            [matching_service],
        )

    def test_home_ignores_malformed_category_and_service_ids(self):
        response = self.client.get(
            reverse('home'),
            {
                'category': 'not-an-id',
                'service': '999999999999999999999999999999999',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context['selected_category'])
        self.assertIsNone(response.context['selected_service'])

    def test_sidebar_label_and_service_button_are_present(self):
        response = self.client.get(reverse('home'), {'category': self.category.pk})

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Job titles')
        self.assertContains(response, 'Find a job area')
        self.assertNotContains(response, 'Next')

    def test_selected_service_is_preserved_when_search_query_does_not_match(self):
        response = self.client.get(reverse('home'), {'service': self.service.pk, 'q': 'missing'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.service.title)

    def test_category_page_renders_service_cards_without_request_form(self):
        student = get_user_model().objects.create_user(username='multi_select_student', password='strong-password-123')
        UserProfile.objects.create(user=student, role='student')
        self.client.force_login(student)
        Service.objects.create(category=self.category, title='Frontend Development')
        Service.objects.create(category=self.category, title='Backend Development')

        response = self.client.get(reverse('home'), {'category': self.category.pk})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'service-choice-list')
        self.assertContains(response, self.service.title)
        self.assertContains(response, 'Frontend Development')
        self.assertNotContains(response, 'name="services"')
        self.assertNotContains(response, 'Send selected service request')

    def test_unauthenticated_category_sidebar_has_no_login_form(self):
        response = self.client.get(reverse('home'), {'category': self.category.pk})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Development')
        self.assertNotContains(response, '<div class="service-auth-popin is-open"')
        self.assertNotContains(response, 'Write a short message for the admin')
        self.assertNotContains(response, 'name="username"')
        self.assertNotContains(response, 'action="/login/"')
        self.assertContains(response, 'service-choice-item')

    def test_category_sidebar_renders_bold_internal_job_links(self):
        self.category.icon = '💻'
        self.category.save(update_fields=['icon'])
        self.service.title = 'Custom service'
        self.service.subtitle = 'A service with a subtitle to help align the card.'
        self.service.save(update_fields=['title', 'subtitle'])

        response = self.client.get(reverse('home'), {'category': self.category.pk})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '?category=')
        self.assertContains(response, 'job-title-link')
        self.assertNotContains(response, 'catalog-icon')
        self.assertContains(response, 'service-choice-list')
        self.assertContains(response, 'service-choice-item')

    def test_center_service_cards_have_select_buttons(self):
        Service.objects.create(category=self.category, title='Frontend Development')
        response = self.client.get(reverse('home'), {'service': self.service.pk})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'service-card-button')
        self.assertContains(response, 'Select')

    def test_guest_service_selection_requires_an_account_and_shows_signup_actions(self):
        response = self.client.get(reverse('home'), {'service': self.service.pk})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.service.title)
        self.assertContains(response, 'service-auth-modal')
        self.assertContains(response, 'data-auth-required hidden')
        self.assertNotContains(response, 'Sign in or create an account to submit.')
        self.assertContains(response, 'Close message panel')
        self.assertContains(response, 'guest-service-request-details')
        self.assertNotContains(response, 'id="service-request-channel"')
        self.assertContains(response, 'Submit request')
        self.assertContains(response, 'data-guest-request-empty-status')
        self.assertContains(response, 'Please write your message before continuing.')
        self.assertContains(response, 'Submit request')
        self.assertNotContains(response, 'We will reply as soon as we see your message by email, WhatsApp, or social media.')
        self.assertNotContains(response, 'Choose how to continue')
        self.assertNotContains(response, 'service-auth-popin')
        self.assertNotContains(response, 'service-auth-close')
        self.assertNotContains(response, 'aria-modal="true"')
        self.assertNotContains(response, 'name="username"')
        self.assertNotContains(response, 'action="/login/"')
        self.assertNotContains(response, 'Forgot password?')

    def test_service_modal_close_returns_to_category_view(self):
        response = self.client.get(reverse('home'), {'category': self.category.pk, 'service': self.service.pk})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-close-url="?category=')
        self.assertContains(response, 'service-auth-modal')
        self.assertContains(response, 'guest-service-request-details')
        self.assertContains(response, 'Submit request')
        self.assertContains(response, reverse('register'))
        self.assertContains(response, 'data-auth-required hidden')

    def test_guest_cannot_submit_a_project_proposal(self):
        response = self.client.post(reverse('submit_project_proposal'), {
            'title': self.service.title,
            'service': str(self.service.pk),
            'details': 'A guest request should not be saved.',
        })

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response.url)
        self.assertFalse(ProjectProposal.objects.exists())

    def test_authenticated_service_request_requires_and_saves_message(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse('submit_project_proposal'), {
            'title': self.service.title,
            'summary': self.service.subtitle,
            'service': str(self.service.pk),
            'require_message': '1',
        })

        self.assertRedirects(response, f"{reverse('home')}?service={self.service.pk}")
        self.assertFalse(ProjectProposal.objects.filter(user=self.user, title=self.service.title).exists())

        response = self.client.post(reverse('submit_project_proposal'), {
            'title': self.service.title,
            'summary': self.service.subtitle,
            'service': str(self.service.pk),
            'require_message': '1',
            'details': 'Please contact me about this service.',
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('dashboard'))
        proposal = ProjectProposal.objects.get(user=self.user, title=self.service.title)
        self.assertEqual(proposal.details, 'Please contact me about this service.')
        self.assertEqual(proposal.preferred_contact_channel, 'email')

    def test_preferred_contact_choices_follow_saved_account_details(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse('home'), {'service': self.service.pk})

        self.assertEqual(
            response.context['communication_channel_choices'],
            [('email', 'Gmail / Email')],
        )
        self.user.profile.phone_number = '+254700000001'
        self.user.profile.save(update_fields=['phone_number'])

        response = self.client.get(reverse('home'), {'service': self.service.pk})

        self.assertEqual(
            response.context['communication_channel_choices'],
            [
                ('phone', 'SMS'),
                ('whatsapp', 'WhatsApp'),
                ('email', 'Gmail / Email'),
            ],
        )
        self.assertContains(response, 'preference for admin follow-up')

    def test_service_request_rejects_contact_channel_missing_from_account(self):
        self.client.force_login(self.user)

        response = self.client.post(reverse('submit_project_proposal'), {
            'title': self.service.title,
            'service': str(self.service.pk),
            'require_message': '1',
            'details': 'Please contact me about this service.',
            'preferred_contact_channel': 'whatsapp',
        })

        self.assertEqual(response.status_code, 302)
        self.assertFalse(ProjectProposal.objects.filter(user=self.user).exists())

    def test_workspace_request_rejects_contact_channel_missing_from_account(self):
        student = get_user_model().objects.create_user(
            username='channel_student',
            email='channel@example.com',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=student, role='student')
        self.client.force_login(student)

        response = self.client.post(reverse('user_dashboard'), {
            'action': 'submit_request',
            'title': 'Contact method test',
            'details': 'Please respond using WhatsApp.',
            'preferred_contact_channel': 'whatsapp',
        })

        self.assertEqual(response.status_code, 302)
        self.assertFalse(ProjectProposal.objects.filter(user=student).exists())

    def test_admin_notices_are_separate_from_advancements_and_footer_omits_contact_and_navigation(self):
        notice = Announcement.objects.create(
            title='Office update',
            body='Please use your portal account to submit requests.',
            kind='Notice',
        )
        response = self.client.get(reverse('home'))

        self.assertEqual(response.status_code, 200)
        self.assertIn(notice, response.context['portal_admin_communications'])
        self.assertContains(response, 'Admin communications')
        self.assertContains(response, notice.title)
        self.assertContains(response, notice.body)
        self.assertNotContains(response, 'footer-contact')
        self.assertNotContains(response, 'footer-nav-links')
        self.assertNotContains(response, 'Open Kenya map')

    def test_admin_can_customize_service_message_copy(self):
        setting, _ = SystemSetting.objects.get_or_create(
            key='service_request_guest_copy',
            defaults={'value': 'Your default request copy.'},
        )
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('admin_module_edit', args=['settings', setting.pk]),
            {
                'key': setting.key,
                'value': 'Please sign in before submitting a request.',
                'is_secret': '',
            },
        )

        self.assertEqual(response.status_code, 302)
        setting.refresh_from_db()
        self.assertEqual(setting.value, 'Please sign in before submitting a request.')

        self.client.logout()
        response = self.client.get(reverse('home'), {'service': self.service.pk})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Please sign in before submitting a request.')

    def test_dashboard_message_button_opens_admin_visible_support_flow(self):
        student = get_user_model().objects.create_user(username='message_student', password='strong-password-123')
        UserProfile.objects.create(user=student, role='student')
        self.client.force_login(student)

        response = self.client.get(reverse('student_dashboard'))

        self.assertContains(response, 'data-user-support-open')
        self.assertContains(response, 'Send complaint or support message')

        response = self.client.post(reverse('user_dashboard'), {
            'action': 'submit_support',
            'category': 'general',
            'subject': 'Account question',
            'description': 'Please help me update my account details.',
        })

        self.assertRedirects(response, f"{reverse('user_dashboard')}#user-support")
        ticket = SupportTicket.objects.get(user=student, subject='Account question')
        self.assertEqual(ticket.description, 'Please help me update my account details.')

    def test_dashboard_shows_account_notifications_without_other_users_messages(self):
        student = get_user_model().objects.create_user(username='notification_student', password='strong-password-123')
        other = get_user_model().objects.create_user(username='notification_other', password='strong-password-123')
        UserProfile.objects.create(user=student, role='student')
        UserProfile.objects.create(user=other, role='student')
        Notification.objects.create(user=student, title='Your request was reviewed', body='View access was approved.')
        Notification.objects.create(audience=student.username, title='Download ready', body='Your access code is ready.')
        Notification.objects.create(user=other, title='Private to another user', body='This must not appear here.')
        self.client.force_login(student)

        response = self.client.get(reverse('student_dashboard'))

        self.assertContains(response, 'Your request was reviewed')
        self.assertContains(response, 'Download ready')
        self.assertNotContains(response, 'Private to another user')
        self.assertNotContains(response, 'No notifications yet.')

    def test_guest_cannot_send_dashboard_message(self):
        response = self.client.post(reverse('submit_dashboard_message'), {
            'subject': 'Guest question',
            'description': 'This should not be stored for an unauthenticated user.',
        })

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response.url)
        self.assertFalse(SupportTicket.objects.exists())

    def test_student_can_select_service_and_submit_request_without_message_block(self):
        student = get_user_model().objects.create_user(username='service_student', password='strong-password-123')
        UserProfile.objects.create(user=student, role='student')
        self.client.force_login(student)

        response = self.client.get(reverse('home'), {'service': self.service.pk})

        self.assertContains(response, 'Development')
        self.assertContains(response, self.service.title)
        self.assertNotContains(response, 'Selected service')
        self.assertNotContains(response, 'Write a short message for the admin')
        self.assertContains(response, 'name="details"')
        self.assertContains(response, 'Submit request')
        self.assertContains(response, 'service-card-button')

        response = self.client.post(reverse('submit_project_proposal'), {
            'title': self.service.title,
            'summary': self.service.subtitle,
            'service': str(self.service.pk),
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('dashboard'))
        self.assertTrue(ProjectProposal.objects.filter(user=student, title=self.service.title).exists())

    def test_footer_renders_nine_social_links_with_icons(self):
        response = self.client.get(reverse('home'))

        self.assertEqual(SocialLink.objects.count(), 9)
        self.assertEqual(response.content.decode().count('class="footer-social-link"'), 9)
        self.assertContains(response, 'data-platform="x"')
        self.assertContains(response, 'Follow YouTube')
        self.assertContains(response, 'Follow WhatsApp')
        self.assertNotContains(response, 'Digital work, clearly delivered.')
        self.assertContains(response, 'bi-facebook')
        self.assertContains(response, 'bi-twitter-x')
        self.assertContains(response, 'bi-github')
        self.assertContains(response, 'class="btn-176 header-title"')
        self.assertNotContains(response, 'https://facebook.com" target="_blank" rel="noreferrer">Facebook</a>')

    def test_admin_can_change_one_part_theme_without_changing_other_parts(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)

        response = self.client.post(reverse('admin_dashboard'), {'part': 'footer', 'theme': 'theme-12'})

        self.assertRedirects(response, reverse('admin_dashboard'))
        self.assertEqual(StylePreference.objects.get(part='footer').theme, 'theme-12')
        self.assertEqual(StylePreference.objects.get(part='header').theme, 'theme-1')
        home_response = self.client.get(reverse('home'))
        self.assertContains(home_response, 'theme-footer-theme-12')
        self.assertContains(home_response, 'theme-header-theme-1')

    def test_payment_submission_stays_pending_until_verified(self):
        UserProfile.objects.filter(user=self.user).update(role='student')
        self.client.force_login(self.user)

        response = self.client.post(reverse('pay_for_project', args=[self.project.pk]))

        self.assertRedirects(response, reverse('project_detail', args=[self.project.pk]))
        payment = Payment.objects.get(user=self.user, project=self.project)
        self.assertEqual(payment.status, 'pending')

    def test_regular_user_can_submit_project_payment(self):
        student = get_user_model().objects.create_user(
            username='payment_student',
            email='payment_student@example.com',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=student, role='student')
        self.client.force_login(student)

        response = self.client.post(reverse('pay_for_project', args=[self.project.pk]))

        self.assertRedirects(response, reverse('project_detail', args=[self.project.pk]))
        payment = Payment.objects.get(user=student, project=self.project)
        self.assertEqual(payment.status, 'pending')
        self.assertEqual(payment.access_code, '')

    def test_code_delivery_preference_and_contact_are_saved_without_claiming_delivery(self):
        UserProfile.objects.filter(user=self.user).update(role='student')
        UserProfile.objects.filter(user=self.user).update(phone_number='+254700123456')
        self.client.force_login(self.user)

        response = self.client.post(
            reverse('pay_for_project', args=[self.project.pk]),
            {'code_delivery_channel': 'whatsapp'},
        )

        self.assertRedirects(response, reverse('project_detail', args=[self.project.pk]))
        payment = Payment.objects.get(user=self.user, project=self.project)
        self.assertEqual(payment.code_delivery_channel, 'whatsapp')
        self.assertEqual(payment.code_delivery_target, '+254700123456')

    def test_admin_confirmation_generates_user_access_code(self):
        buyer = get_user_model().objects.create_user(
            username='project_buyer',
            email='project_buyer@example.com',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=buyer, role='student')
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        payment = Payment.objects.create(
            user=buyer,
            project=self.project,
            reference='LSDT-PENDING-001',
            amount=self.project.price,
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse('admin_module_edit', args=['payments', payment.pk]),
            {
                'user': buyer.pk,
                'project': self.project.pk,
                'reference': payment.reference,
                'amount': payment.amount,
                'status': 'paid',
                'access_code': '',
                'code_delivery_channel': 'email',
                'code_delivery_target': buyer.email,
            },
        )

        self.assertRedirects(response, reverse('admin_module', args=['payments']))
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'paid')
        self.assertTrue(payment.access_code.startswith('LSDT-'))
        admin_payments_response = self.client.get(reverse('admin_module', args=['payments']))
        self.assertContains(admin_payments_response, 'Send code to user dashboard')
        self.assertContains(admin_payments_response, payment.access_code)
        self.assertNotContains(admin_payments_response, '<details class="admin-payment-code" open>')
        self.client.post(
            reverse('admin_module', args=['payments']),
            {'payment_id': payment.pk},
        )
        self.assertTrue(Notification.objects.filter(
            user=buyer,
            title='Access code sent',
            body__contains=payment.access_code,
        ).exists())
        self.client.force_login(buyer)
        buyer_dashboard = self.client.get(reverse('user_dashboard'))
        self.assertContains(buyer_dashboard, payment.access_code)
        self.assertContains(buyer_dashboard, 'Your download code for Private project')
        download_response = self.client.get(reverse('download_project', args=[self.project.pk]))
        self.assertRedirects(download_response, reverse('project_detail', args=[self.project.pk]))
        redeem_response = self.client.post(
            reverse('redeem_project_code', args=[self.project.pk]),
            {'access_code': payment.access_code},
        )
        self.assertRedirects(redeem_response, reverse('download_project', args=[self.project.pk]))
        self.assertEqual(self.client.get(reverse('download_project', args=[self.project.pk])).status_code, 200)
        payment.refresh_from_db()
        self.assertIsNotNone(payment.code_verified_at)

        self.client.force_login(self.user)
        self.client.post(
            reverse('admin_module_edit', args=['payments', payment.pk]),
            {
                'user': buyer.pk,
                'project': self.project.pk,
                'reference': payment.reference,
                'amount': payment.amount,
                'status': 'failed',
                'access_code': payment.access_code,
                'code_delivery_channel': payment.code_delivery_channel,
                'code_delivery_target': payment.code_delivery_target,
            },
        )
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'failed')
        self.assertEqual(payment.access_code, '')
        self.assertIsNone(payment.code_verified_at)

    def test_role_dashboard_uses_the_shared_member_dashboard(self):
        UserProfile.objects.filter(user=self.user).update(role='designer')
        Payment.objects.create(
            user=self.user,
            project=self.project,
            reference='LSDT-DASH-001',
            amount=self.project.price,
            status='paid',
            access_code='LSDT-DASH-CODE',
        )
        self.client.force_login(self.user)

        response = self.client.get(reverse('designer_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'css/user-workspace.css')
        self.assertContains(response, 'user-role-designer')
        self.assertContains(response, 'id="user-overview"')
        self.assertContains(response, 'id="user-commissions"')
        self.assertContains(response, 'id="campaigns"')
        self.assertContains(response, 'Your dashboard')
        self.assertContains(response, 'Payments &amp; downloads')
        self.assertNotContains(response, 'admin-right-sidebar')

    def test_work_dashboard_route_returns_to_shared_dashboard_sections(self):
        UserProfile.objects.filter(user=self.user).update(role='freelancer')
        Payment.objects.create(
            user=self.user,
            project=self.project,
            reference='LSDT-WORK-DASH-001',
            amount=self.project.price,
            status='paid',
            access_code='LSDT-WORK-DASH-CODE',
        )
        self.client.force_login(self.user)

        response = self.client.get(reverse('work_dashboard'))

        self.assertRedirects(response, f"{reverse('user_dashboard')}#work-profile")
        response = self.client.get(reverse('user_dashboard'))
        self.assertContains(response, 'My work profile')
        self.assertContains(response, 'Portfolio')
        self.assertContains(response, 'Applications')
        self.assertContains(response, 'Payments &amp; downloads')
        self.assertContains(response, 'id="job-board"')
        self.assertContains(response, 'Your private work samples')
        self.assertNotContains(response, 'admin-right-sidebar')
        self.assertNotContains(response, 'LSDT-WORK-DASH-CODE')
        self.assertNotContains(response, 'Available projects')

    def test_paid_project_cannot_download_before_verification(self):
        UserProfile.objects.filter(user=self.user).update(role='student')
        self.client.force_login(self.user)

        response = self.client.get(reverse('download_project', args=[self.project.pk]))

        self.assertRedirects(response, reverse('pay_for_project', args=[self.project.pk]))

    def test_project_download_is_blocked_until_admin_marks_it_ready(self):
        project = Project.objects.create(
            title='Unfinished project deliverable',
            summary='Work is still in progress.',
            is_paid=False,
            download_file=SimpleUploadedFile('unfinished.txt', b'Incomplete work'),
        )
        self.addCleanup(project.download_file.storage.delete, project.download_file.name)
        student = get_user_model().objects.create_user(username='incomplete_project_user', password='strong-password-123')
        UserProfile.objects.create(user=student, role='student')
        self.client.force_login(student)

        self.assertNotContains(self.client.get(reverse('dashboard'), follow=True), project.title)
        self.assertRedirects(
            self.client.get(reverse('project_detail', args=[project.pk])),
            reverse('dashboard'),
            fetch_redirect_response=False,
        )
        self.assertRedirects(
            self.client.get(reverse('download_project', args=[project.pk])),
            reverse('dashboard'),
            fetch_redirect_response=False,
        )
        self.assertRedirects(
            self.client.post(reverse('pay_for_project', args=[project.pk])),
            reverse('dashboard'),
            fetch_redirect_response=False,
        )
        self.assertFalse(Payment.objects.filter(user=student, project=project).exists())
        self.client.force_login(self.user)
        edit_url = reverse('admin_module_edit', args=['projects', project.pk])
        project_list = self.client.get(reverse('admin_module', args=['projects']))
        self.assertContains(project_list, 'User downloads blocked until complete and enabled')
        self.assertContains(project_list, 'Edit / enable download')
        self.assertContains(self.client.get(edit_url), 'id_download_ready')
        response = self.client.post(edit_url, {
            'title': project.title,
            'client': '',
            'summary': project.summary,
            'image_url': project.image_url,
            'price': '0.00',
            'download_ready': 'on',
        })
        self.assertRedirects(response, reverse('admin_module', args=['projects']))
        project.refresh_from_db()
        self.assertTrue(project.download_ready)

        self.client.force_login(student)
        response = self.client.get(reverse('download_project', args=[project.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b''.join(response.streaming_content), b'Incomplete work')
        response.close()

    def test_paid_project_without_issued_code_does_not_loop_to_payment(self):
        UserProfile.objects.filter(user=self.user).update(role='student')
        Payment.objects.create(
            user=self.user,
            project=self.project,
            reference='LSDT-NOCODE-001',
            amount=self.project.price,
            status='paid',
        )
        self.client.force_login(self.user)

        detail_response = self.client.get(reverse('project_detail', args=[self.project.pk]))
        self.assertContains(detail_response, 'Payment confirmed — access code pending')
        self.assertNotContains(detail_response, reverse('pay_for_project', args=[self.project.pk]))
        download_response = self.client.get(
            reverse('download_project', args=[self.project.pk]),
            follow=True,
        )
        self.assertContains(download_response, 'administrator still needs to issue your access code')

    def test_regular_user_is_not_shown_projects_without_real_files(self):
        student = get_user_model().objects.create_user(
            username='hidden_project_student',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=student, role='student')
        self.project.download_file = ''
        self.project.save(update_fields=['download_file'])
        self.client.force_login(student)

        response = self.client.get(reverse('project_detail', args=[self.project.pk]), follow=True)

        self.assertNotContains(response, 'No project/work downloads are published right now.')
        self.assertNotContains(response, 'Project/work downloads')
        self.assertNotContains(response, self.project.title)
        self.assertNotContains(response, 'Deliverable not available yet')

    def test_project_without_deliverable_disables_payment_and_download_links(self):
        self.project.download_file = ''
        self.project.save(update_fields=['download_file'])
        self.client.force_login(self.user)

        detail_response = self.client.get(reverse('project_detail', args=[self.project.pk]))
        self.assertContains(detail_response, 'Upload project file')
        self.assertContains(detail_response, reverse('admin_module_edit', args=['projects', self.project.pk]))
        self.assertNotContains(detail_response, 'project-hero')
        self.assertNotContains(detail_response, reverse('download_project', args=[self.project.pk]))
        self.assertNotContains(detail_response, reverse('pay_for_project', args=[self.project.pk]))

        download_response = self.client.get(
            reverse('download_project', args=[self.project.pk]),
            follow=True,
        )
        self.assertContains(download_response, 'Upload project file')

        payment_response = self.client.post(
            reverse('pay_for_project', args=[self.project.pk]),
            follow=True,
        )
        self.assertContains(payment_response, 'Upload project file')
        self.assertFalse(Payment.objects.filter(user=self.user, project=self.project).exists())

    def test_signed_in_detail_pages_keep_dashboard_navigation(self):
        student = get_user_model().objects.create_user(username='detail_student', password='strong-password-123')
        UserProfile.objects.create(user=student, role='student')
        self.client.force_login(student)

        project_response = self.client.get(reverse('project_detail', args=[self.project.pk]))
        service_response = self.client.get(reverse('service_detail', args=[self.service.pk]))
        payment_response = self.client.get(reverse('pay_for_project', args=[self.project.pk]))

        for response in (project_response, service_response, payment_response):
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, 'aria-label="Dashboard navigation"')
            self.assertContains(response, 'class="dashboard-main"')
        self.assertNotContains(payment_response, f'href="{reverse("dashboard")}#project-payments"')
        self.assertNotContains(project_response, 'class="dashboard-help"')

    def test_admin_detail_pages_keep_admin_navigation(self):
        self.client.force_login(self.user)

        responses = (
            self.client.get(reverse('project_detail', args=[self.project.pk])),
            self.client.get(reverse('service_detail', args=[self.service.pk])),
            self.client.get(reverse('pay_for_project', args=[self.project.pk])),
        )

        for response in responses:
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, 'aria-label="Administration navigation"')
            self.assertContains(response, 'class="custom-admin-content"')
            self.assertContains(response, 'admin-shell')

    def test_full_admin_can_download_project_file_without_payment(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse('download_project', args=[self.project.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Disposition'].startswith('attachment;'))

    def test_paid_project_requires_correct_code_before_download(self):
        UserProfile.objects.filter(user=self.user).update(role='student')
        self.client.force_login(self.user)
        Payment.objects.create(
            user=self.user,
            project=self.project,
            reference='LSDT-TEST-001',
            amount=self.project.price,
            status='paid',
            access_code='LSDT-ACCESS-001',
        )

        denied_response = self.client.post(
            reverse('redeem_project_code', args=[self.project.pk]),
            {'access_code': 'wrong-code'},
        )
        self.assertRedirects(denied_response, reverse('project_detail', args=[self.project.pk]))
        payment = Payment.objects.get(user=self.user, project=self.project)
        self.assertIsNone(payment.code_verified_at)

        pending_download = self.client.get(reverse('download_project', args=[self.project.pk]))
        self.assertRedirects(pending_download, reverse('project_detail', args=[self.project.pk]))

        verified_response = self.client.post(
            reverse('redeem_project_code', args=[self.project.pk]),
            {'access_code': 'LSDT-ACCESS-001'},
        )
        self.assertRedirects(verified_response, reverse('download_project', args=[self.project.pk]))
        response = self.client.get(reverse('download_project', args=[self.project.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Disposition'].startswith('attachment; filename="deliverable'))
        self.assertTrue(response['Content-Disposition'].endswith('.txt"'))

    def test_non_owner_cannot_preview_document_without_access_code(self):
        owner = get_user_model().objects.create_user(username='owner_user', password='strong-password-123')
        viewer = get_user_model().objects.create_user(username='viewer_user', password='strong-password-123')
        UserProfile.objects.create(user=owner, role='client')
        UserProfile.objects.create(user=viewer, role='student')
        document = WorkDocument.objects.create(
            owner=owner,
            title='Private design brief',
            description='Confidential content',
            file=SimpleUploadedFile('brief.pdf', b'%PDF-1.4 test', content_type='application/pdf'),
            access_level='view_only',
        )
        self.client.force_login(viewer)

        response = self.client.get(reverse('preview_work_document', args=[document.pk]))

        self.assertEqual(response.status_code, 404)

    def test_user_with_redeemed_access_code_can_preview_document_in_read_only_mode(self):
        owner = get_user_model().objects.create_user(username='owner_doc_user', password='strong-password-123')
        viewer = get_user_model().objects.create_user(username='preview_user', password='strong-password-123')
        UserProfile.objects.create(user=owner, role='client')
        UserProfile.objects.create(user=viewer, role='student')
        document = WorkDocument.objects.create(
            owner=viewer,
            title='Protected work sample',
            description='Sensitive material',
            file=SimpleUploadedFile('sample.pdf', b'%PDF-1.4 sample', content_type='application/pdf'),
            access_level='view_only',
        )
        AccessCode.objects.create(
            document=document,
            user=viewer,
            code='LSDT-VIEW-ONLY-1',
            print_allowed=False,
            share_allowed=False,
            is_active=True,
        )
        self.client.force_login(viewer)

        self.client.post(reverse('redeem_document_code', args=[document.pk]), {'code': 'LSDT-VIEW-ONLY-1'})
        response = self.client.get(reverse('preview_work_document', args=[document.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertIn('inline; filename="sample', response['Content-Disposition'])
        self.assertIn('.pdf', response['Content-Disposition'])

    def test_only_assigned_user_or_admin_can_open_or_request_document_access(self):
        owner = get_user_model().objects.create_user(username='assigned_owner', password='strong-password-123')
        other_user = get_user_model().objects.create_user(username='unassigned_user', password='strong-password-123')
        UserProfile.objects.create(user=owner, role='client')
        UserProfile.objects.create(user=other_user, role='student')
        document = WorkDocument.objects.create(
            owner=owner,
            title='Private assigned file',
            file=SimpleUploadedFile('private.txt', b'Private work'),
        )
        self.client.force_login(other_user)

        self.assertEqual(self.client.get(reverse('work_document_view', args=[document.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('request_document_view', args=[document.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('download_work_document', args=[document.pk])).status_code, 404)
        self.assertFalse(DocumentViewRequest.objects.filter(document=document, user=other_user).exists())

    def test_assigned_user_can_direct_download_free_work_without_access_code(self):
        assigned_user = get_user_model().objects.create_user(username='direct_download_user', password='strong-password-123')
        UserProfile.objects.create(user=assigned_user, role='student')
        document = WorkDocument.objects.create(
            owner=assigned_user,
            title='Ready-to-download assignment',
            file=SimpleUploadedFile('ready.txt', b'assigned file contents'),
            progress_status='in_progress',
        )
        self.addCleanup(document.file.storage.delete, document.file.name)
        self.client.force_login(assigned_user)

        response = self.client.get(reverse('download_work_document', args=[document.pk]))

        self.assertRedirects(response, reverse('work_document_view', args=[document.pk]))
        self.client.post(reverse('request_document_download', args=[document.pk]))
        self.assertFalse(DownloadRequest.objects.filter(document=document, user=assigned_user).exists())
        dashboard_response = self.client.get(reverse('student_dashboard'))
        self.assertContains(dashboard_response, reverse('work_document_view', args=[document.pk]))
        work_dashboard_response = self.client.get(reverse('work_dashboard'), follow=True)
        self.assertContains(work_dashboard_response, reverse('work_document_view', args=[document.pk]))
        self.assertNotContains(work_dashboard_response, reverse('download_work_document', args=[document.pk]))
        self.assertNotContains(work_dashboard_response, 'Download enabled when work is complete')

        document.progress_status = 'completed'
        document.save()
        response = self.client.get(reverse('download_work_document', args=[document.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(b''.join(response.streaming_content), b'assigned file contents')
        response.close()
        self.assertTrue(AuditLog.objects.filter(actor=assigned_user, action='Downloaded assigned document').exists())
        completed_dashboard_response = self.client.get(reverse('student_dashboard'))
        self.assertContains(completed_dashboard_response, reverse('download_work_document', args=[document.pk]))

    def test_download_request_requires_redeemed_view_access(self):
        viewer = get_user_model().objects.create_user(username='download_viewer', password='strong-password-123')
        UserProfile.objects.create(user=viewer, role='student')
        document = WorkDocument.objects.create(
            owner=viewer,
            title='Download request brief',
            file=SimpleUploadedFile('download-brief.txt', b'Private work'),
            download_price=25,
            progress_status='completed',
        )
        view_code = AccessCode.objects.create(
            document=document,
            user=viewer,
            code='LSDT-READ-ONLY-1',
            max_downloads=0,
            print_allowed=False,
            share_allowed=False,
        )
        self.client.force_login(viewer)

        self.client.post(reverse('request_document_download', args=[document.pk]))
        self.assertFalse(DownloadRequest.objects.filter(document=document, user=viewer).exists())

        self.client.post(reverse('redeem_document_code', args=[document.pk]), {'code': view_code.code})
        response = self.client.post(reverse('request_document_download', args=[document.pk]))
        self.assertRedirects(response, reverse('work_document_view', args=[document.pk]))
        download_request = DownloadRequest.objects.get(document=document, user=viewer)
        self.assertEqual(download_request.amount, document.download_price)

    def test_user_view_request_requires_admin_approval_then_grants_read_only_access(self):
        owner = get_user_model().objects.create_user(username='view_doc_owner', password='strong-password-123')
        viewer = get_user_model().objects.create_user(username='auto_viewer', password='strong-password-123')
        UserProfile.objects.create(user=owner, role='client')
        UserProfile.objects.create(user=viewer, role='student')
        document = WorkDocument.objects.create(
            owner=viewer,
            title='View-only brief',
            file=SimpleUploadedFile('view-only.txt', b'Private work'),
            progress_status='completed',
        )
        self.client.force_login(viewer)

        response = self.client.get(reverse('work_document_view', args=[document.pk]))
        self.assertContains(response, 'document-dashboard')
        self.assertContains(response, 'aria-label="Dashboard navigation"')
        self.assertNotContains(response, 'aria-current="location"')
        self.assertContains(response, 'Submit view request')

        response = self.client.post(
            reverse('request_document_view', args=[document.pk]),
            {'reason': 'Please let me review the draft.'},
        )
        self.assertRedirects(response, reverse('work_document_view', args=[document.pk]))
        view_request = DocumentViewRequest.objects.get(document=document, user=viewer)
        self.assertEqual(view_request.status, 'pending')
        self.assertEqual(view_request.reason, 'Please let me review the draft.')
        self.assertFalse(AccessCode.objects.filter(document=document, user=viewer).exists())
        self.assertEqual(Notification.objects.filter(audience='admin', title='New document view request').count(), 1)

        self.client.post(reverse('request_document_view', args=[document.pk]), {'reason': 'Duplicate request'})
        self.assertEqual(DocumentViewRequest.objects.filter(document=document, user=viewer, status='pending').count(), 1)
        self.assertEqual(Notification.objects.filter(audience='admin', title='New document view request').count(), 1)
        response = self.client.get(reverse('work_document_view', args=[document.pk]))
        self.assertContains(response, 'waiting for administrator review')
        self.assertNotContains(response, 'Submit view request')
        response = self.client.get(reverse('preview_work_document', args=[document.pk]))
        self.assertRedirects(response, reverse('dashboard'), fetch_redirect_response=False)

        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)
        dashboard_response = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(dashboard_response.context['approval_counts']['view_requests'], 1)
        self.assertContains(dashboard_response, 'View access requests')
        response = self.client.get(reverse('admin_module', args=['view-requests']))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Administration navigation')
        self.assertContains(response, 'Please let me review the draft.')
        admin_document_response = self.client.get(reverse('work_document_view', args=[document.pk]))
        self.assertContains(admin_document_response, 'class="custom-admin-page document-admin-page"')
        self.assertContains(admin_document_response, 'Administration navigation')
        response = self.client.post(
            reverse('admin_module', args=['view-requests']),
            {
                'request_id': view_request.pk,
                'decision': 'approved',
                'review_note': 'Approved for review.',
            },
        )
        self.assertRedirects(
            response,
            f"{reverse('admin_module', args=['view-requests'])}?status=approved",
        )
        view_request.refresh_from_db()
        self.assertEqual(view_request.status, 'approved')
        self.assertEqual(view_request.reviewed_by, self.user)
        self.assertEqual(view_request.review_note, 'Approved for review.')
        code = AccessCode.objects.get(document=document, user=viewer)
        self.assertEqual(view_request.access_code, code)
        self.assertEqual(code.max_downloads, 0)
        self.assertFalse(code.print_allowed)
        self.assertFalse(code.share_allowed)
        self.assertIsNotNone(code.expires_at)
        self.assertTrue(Notification.objects.filter(user=viewer, title='View-only access approved').exists())
        admin_requests = self.client.get(f"{reverse('admin_module', args=['view-requests'])}?status=approved")
        self.assertContains(admin_requests, code.code)
        self.assertContains(admin_requests, 'Send code to user dashboard')
        response = self.client.post(
            reverse('admin_module', args=['view-requests']),
            {
                'action': 'send_code',
                'request_id': view_request.pk,
            },
        )
        self.assertRedirects(
            response,
            f"{reverse('admin_module', args=['view-requests'])}?status=approved",
        )
        self.assertTrue(Notification.objects.filter(
            user=viewer,
            title='Access code sent',
            body__contains=code.code,
        ).exists())
        admin_reply = self.client.post(
            reverse('work_document_view', args=[document.pk]),
            {'message': 'You may now review the approved draft.'},
        )
        self.assertRedirects(admin_reply, reverse('work_document_view', args=[document.pk]))
        self.assertTrue(document.comments.filter(user=self.user, message='You may now review the approved draft.').exists())
        self.client.post(
            reverse('admin_module', args=['view-requests']),
            {'request_id': view_request.pk, 'decision': 'rejected'},
        )
        view_request.refresh_from_db()
        self.assertEqual(view_request.status, 'approved')
        self.assertEqual(AccessCode.objects.filter(document=document, user=viewer).count(), 1)

        self.client.force_login(viewer)
        viewer_dashboard = self.client.get(reverse('user_dashboard'))
        self.assertContains(viewer_dashboard, code.code)
        self.assertContains(viewer_dashboard, 'Your view-only code for View-only brief')
        response = self.client.get(reverse('work_document_view', args=[document.pk]))
        self.assertContains(response, 'document-dashboard')
        self.assertContains(response, 'aria-label="Dashboard navigation"')
        self.assertContains(response, 'Code required')
        self.assertNotContains(response, code.code)
        self.client.post(reverse('redeem_document_code', args=[document.pk]), {'code': code.code})
        response = self.client.get(reverse('work_document_view', args=[document.pk]))
        self.assertContains(response, 'Comment for administrator')
        self.assertContains(response, 'Protected file previews and comments are recorded')
        self.assertContains(response, 'Download assigned file')
        self.assertNotContains(response, 'Download after approval')
        preview = self.client.get(reverse('preview_work_document', args=[document.pk]))
        self.assertEqual(preview.status_code, 200)
        self.assertTrue(AuditLog.objects.filter(actor=viewer, action='Previewed protected document').exists())

        comment_response = self.client.post(reverse('work_document_view', args=[document.pk]), {'message': 'Please review this page.'})
        self.assertRedirects(comment_response, reverse('work_document_view', args=[document.pk]))
        comment = document.comments.get(user=viewer)
        self.assertEqual(comment.message, 'Please review this page.')
        reaction_url = reverse('react_to_document_comment', args=[document.pk, comment.pk])
        self.client.post(reaction_url, {'reaction': 'like'})
        self.assertEqual(DocumentCommentReaction.objects.get(comment=comment, user=viewer).reaction, 'like')
        self.client.post(reaction_url, {'reaction': 'dislike'})
        self.assertEqual(DocumentCommentReaction.objects.get(comment=comment, user=viewer).reaction, 'dislike')
        self.client.post(reaction_url, {'reaction': 'dislike'})
        self.assertFalse(DocumentCommentReaction.objects.filter(comment=comment, user=viewer).exists())
        self.assertContains(self.client.get(reverse('work_document_view', args=[document.pk])), 'You may now review the approved draft.')

        response = self.client.get(reverse('download_work_document', args=[document.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b''.join(response.streaming_content), b'Private work')
        response.close()

    def test_student_dashboard_lists_only_assigned_work(self):
        student = get_user_model().objects.create_user(username='assigned_student', password='strong-password-123')
        other_user = get_user_model().objects.create_user(username='another_student', password='strong-password-123')
        UserProfile.objects.create(user=student, role='student')
        UserProfile.objects.create(user=other_user, role='student')
        assigned_document = WorkDocument.objects.create(
            owner=student,
            title='My assigned project brief',
            file=SimpleUploadedFile('student-brief.txt', b'Assigned content'),
            progress_status='completed',
        )
        self.addCleanup(assigned_document.file.storage.delete, assigned_document.file.name)
        WorkDocument.objects.create(owner=other_user, title='Another account private brief')
        self.client.force_login(student)

        response = self.client.get(reverse('student_dashboard'))

        self.assertContains(response, 'My assigned project brief')
        self.assertContains(response, reverse('work_document_view', args=[assigned_document.pk]))
        self.assertContains(response, reverse('download_work_document', args=[assigned_document.pk]))
        self.assertNotContains(response, 'Another account private brief')
        work_response = self.client.get(reverse('work_dashboard'), follow=True)
        self.assertContains(work_response, 'My assigned project brief')
        self.assertContains(work_response, reverse('work_document_view', args=[assigned_document.pk]))
        self.assertContains(work_response, reverse('download_work_document', args=[assigned_document.pk]))
        self.assertNotContains(work_response, 'Another account private brief')

    def test_project_request_ticket_is_visible_to_user_and_searchable_by_admin(self):
        student = get_user_model().objects.create_user(username='ticketed_student', password='strong-password-123')
        UserProfile.objects.create(user=student, role='student')
        self.client.force_login(student)

        response = self.client.post(reverse('submit_project_proposal'), {
            'title': 'Ticketed website request',
            'summary': 'A project request with a reference.',
            'details': 'Build a small website.',
        })

        self.assertEqual(response.status_code, 302)
        proposal = ProjectProposal.objects.get(user=student, title='Ticketed website request')
        self.assertRegex(proposal.ticket_reference, r'^LSDT-JOB-\d{4}-[A-F0-9]{16}$')
        self.assertContains(self.client.get(reverse('student_dashboard')), proposal.ticket_reference)

        self.client.force_login(self.user)
        admin_response = self.client.get(reverse('admin_module', args=['proposals']), {'q': proposal.ticket_reference})
        self.assertContains(admin_response, proposal.ticket_reference)

    def test_booking_creates_one_request_with_private_attachments_and_admin_activity(self):
        second_service = Service.objects.create(category=self.category, title='Secure Hosting')
        student = get_user_model().objects.create_user(
            username='booking_student',
            email='booking-student@example.com',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=student, role='student')
        self.client.force_login(student)
        attachment = SimpleUploadedFile('reference.txt', b'Private project reference')

        response = self.client.post(reverse('submit_project_proposal'), {
            'title': 'Connected booking',
            'summary': 'A single request for multiple services.',
            'details': 'Please quote this work.',
            'services': [str(self.service.pk), str(second_service.pk)],
            'preferred_contact_channel': 'email',
            'attachments': attachment,
        })

        self.assertEqual(response.status_code, 302)
        proposals = ProjectProposal.objects.filter(user=student)
        self.assertEqual(proposals.count(), 1)
        proposal = proposals.get()
        self.assertEqual(set(proposal.services.values_list('pk', flat=True)), {self.service.pk, second_service.pk})
        self.assertEqual(proposal.preferred_contact_channel, 'email')
        self.assertEqual(proposal.status, 'submitted')
        stored_attachment = proposal.attachments.get()
        self.addCleanup(stored_attachment.file.storage.delete, stored_attachment.file.name)
        with stored_attachment.file.open('rb') as uploaded_file:
            self.assertEqual(uploaded_file.read(), b'Private project reference')
        self.assertEqual(Notification.objects.filter(audience='admin', title='New project request').count(), 1)
        self.assertTrue(AuditLog.objects.filter(
            actor=student,
            action='Submitted project request',
            object_id=str(proposal.pk),
        ).exists())

    def test_project_request_attachments_are_only_downloadable_by_admins(self):
        student = get_user_model().objects.create_user(username='private_booking_user', password='strong-password-123')
        proposal = ProjectProposal.objects.create(user=student, title='Private booking')
        attachment = ProjectProposalAttachment.objects.create(
            proposal=proposal,
            file=SimpleUploadedFile('requirements.txt', b'Private requirements'),
        )
        self.addCleanup(attachment.file.storage.delete, attachment.file.name)

        self.client.force_login(student)
        response = self.client.get(reverse('admin_proposal_attachment', args=[proposal.pk, attachment.pk]))
        self.assertEqual(response.status_code, 302)

        self.client.force_login(self.user)
        response = self.client.get(reverse('admin_proposal_attachment', args=[proposal.pk, attachment.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Disposition'].startswith('attachment;'))
        self.assertEqual(b''.join(response.streaming_content), b'Private requirements')
        response.close()

    def test_document_access_code_rejects_attempts_after_five_failures(self):
        user = get_user_model().objects.create_user(
            username='code_limited_user',
            password='strong-password-123',
        )
        document = WorkDocument.objects.create(
            owner=user,
            title='Rate-limited document',
            file=SimpleUploadedFile('rate-limited.txt', b'Private'),
            progress_status='completed',
        )
        self.addCleanup(document.file.storage.delete, document.file.name)
        code = AccessCode.objects.create(
            document=document,
            user=user,
            code='LSDT-RATE-LIMIT-VALID',
            max_downloads=1,
        )
        attempt_key = f'protected-code-attempts:document:{user.pk}:{document.pk}'
        cache.delete(attempt_key)
        self.addCleanup(cache.delete, attempt_key)
        self.client.force_login(user)

        for _ in range(5):
            response = self.client.post(
                reverse('redeem_document_code', args=[document.pk]),
                {'code': 'incorrect'},
            )
            self.assertEqual(response.status_code, 302)
        response = self.client.post(
            reverse('redeem_document_code', args=[document.pk]),
            {'code': code.code},
        )
        self.assertEqual(response.status_code, 302)
        self.assertNotIn(f'document_access_{document.pk}', self.client.session)

    def test_project_request_workflow_rejects_skips_and_requires_a_private_deliverable(self):
        staff_user = get_user_model().objects.create_user(
            username='assigned_staff',
            password='strong-password-123',
            is_staff=True,
        )
        proposal = ProjectProposal.objects.create(user=self.user, title='Workflow request')

        with self.assertRaises(ValidationError):
            update_proposal(proposal.pk, actor=self.user, values={'status': 'in_progress'})
        self.assertEqual(proposal.status, 'submitted')

        update_proposal(proposal.pk, actor=self.user, values={'status': 'under_review'})
        update_proposal(proposal.pk, actor=self.user, values={'status': 'approved'})
        with self.assertRaises(ValidationError):
            update_proposal(proposal.pk, actor=self.user, values={'status': 'assigned'})
        update_proposal(
            proposal.pk,
            actor=self.user,
            values={'status': 'assigned', 'assigned_to': staff_user},
        )
        update_proposal(proposal.pk, actor=self.user, values={'status': 'in_progress'})
        update_proposal(proposal.pk, actor=self.user, values={'status': 'under_review'})
        with self.assertRaises(ValidationError):
            update_proposal(proposal.pk, actor=self.user, values={'status': 'completed'})
        proposal.refresh_from_db()
        self.assertEqual(proposal.status, 'under_review')

        deliverable = WorkDocument.objects.create(
            owner=self.user,
            proposal=proposal,
            title='Private completed work',
            file=SimpleUploadedFile('completed.txt', b'Final work'),
            progress_status='completed',
        )
        self.addCleanup(deliverable.file.storage.delete, deliverable.file.name)
        update_proposal(proposal.pk, actor=self.user, values={'status': 'completed'})
        proposal.refresh_from_db()
        self.assertEqual(proposal.status, 'completed')
        self.assertTrue(AuditLog.objects.filter(
            object_type='ProjectProposal',
            object_id=str(proposal.pk),
            action='Changed project request status from under_review to completed',
        ).exists())
        with self.assertRaises(ValidationError):
            update_proposal(proposal.pk, actor=self.user, values={'status': 'paid'})

    def test_booking_payment_unlocks_download_only_after_admin_confirmation_and_code_redemption(self):
        client = get_user_model().objects.create_user(
            username='paying_client',
            email='paying-client@example.com',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=client, role='client', phone_number='+254700123456')
        staff_user = get_user_model().objects.create_user(
            username='delivery_staff',
            password='strong-password-123',
            is_staff=True,
        )
        proposal = ProjectProposal.objects.create(user=client, title='Paid booking')
        update_proposal(proposal.pk, actor=self.user, values={'status': 'under_review'})
        update_proposal(proposal.pk, actor=self.user, values={'status': 'approved'})
        update_proposal(
            proposal.pk,
            actor=self.user,
            values={'status': 'assigned', 'assigned_to': staff_user},
        )
        update_proposal(proposal.pk, actor=self.user, values={'status': 'in_progress'})
        update_proposal(proposal.pk, actor=self.user, values={'status': 'under_review'})
        deliverable = WorkDocument.objects.create(
            owner=client,
            proposal=proposal,
            title='Paid booking deliverable',
            file=SimpleUploadedFile('paid-work.txt', b'Private paid work'),
            progress_status='completed',
        )
        self.addCleanup(deliverable.file.storage.delete, deliverable.file.name)
        update_proposal(proposal.pk, actor=self.user, values={'status': 'completed'})
        update_proposal(
            proposal.pk,
            actor=self.user,
            values={'status': 'awaiting_payment', 'price': 125},
        )

        self.client.force_login(client)
        response = self.client.get(reverse('download_work_document', args=[deliverable.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(DocumentDownload.objects.filter(document=deliverable, user=client).exists())
        response = self.client.get(reverse('pay_for_proposal', args=[proposal.pk]))
        self.assertEqual(response.status_code, 200)
        self.client.post(reverse('pay_for_proposal', args=[proposal.pk]), {'code_delivery_channel': 'email'})
        payment = Payment.objects.get(user=client, proposal=proposal)
        self.assertEqual(payment.status, 'pending')

        self.client.force_login(self.user)
        response = self.client.post(
            reverse('admin_module_edit', args=['payments', payment.pk]),
            {
                'user': str(client.pk),
                'project': '',
                'proposal': str(proposal.pk),
                'download_request': '',
                'reference': payment.reference,
                'amount': '125.00',
                'status': 'paid',
                'access_code': '',
                'checkout_request_id': '',
                'mpesa_receipt_number': '',
                'result_code': '',
                'result_description': '',
                'code_delivery_channel': 'email',
                'code_delivery_target': client.email,
                'code_verified_at': '',
            },
        )
        payment.refresh_from_db()
        proposal.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(payment.status, 'paid')
        self.assertTrue(payment.document_access_codes.filter(document=deliverable, is_active=True).exists())
        self.assertEqual(proposal.status, 'access_authorized')

        access_code = payment.document_access_codes.get(document=deliverable, is_active=True)
        self.client.force_login(client)
        response = self.client.post(
            reverse('redeem_document_code', args=[deliverable.pk]),
            {'code': access_code.code},
        )
        self.assertEqual(response.status_code, 302)
        response = self.client.get(reverse('download_work_document', args=[deliverable.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b''.join(response.streaming_content), b'Private paid work')
        response.close()
        proposal.refresh_from_db()
        self.assertEqual(proposal.status, 'delivered')
        self.assertTrue(DocumentDownload.objects.filter(
            document=deliverable,
            user=client,
            payment=payment,
        ).exists())

    def test_admin_can_reject_view_request_and_user_can_resubmit(self):
        owner = get_user_model().objects.create_user(username='reject_view_owner', password='strong-password-123')
        viewer = get_user_model().objects.create_user(username='reject_view_user', password='strong-password-123')
        UserProfile.objects.create(user=owner, role='client')
        UserProfile.objects.create(user=viewer, role='student')
        document = WorkDocument.objects.create(
            owner=viewer,
            title='View-only review brief',
            file=SimpleUploadedFile('review.txt', b'Private work'),
        )
        self.client.force_login(viewer)
        self.client.post(reverse('request_document_view', args=[document.pk]), {'reason': 'Need to review'})
        view_request = DocumentViewRequest.objects.get(document=document, user=viewer)

        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)
        self.client.post(
            reverse('admin_module', args=['view-requests']),
            {
                'request_id': view_request.pk,
                'decision': 'rejected',
                'review_note': 'Please contact the project owner first.',
            },
        )
        view_request.refresh_from_db()
        self.assertEqual(view_request.status, 'rejected')
        self.assertEqual(view_request.review_note, 'Please contact the project owner first.')
        self.assertIsNone(view_request.access_code)
        self.assertFalse(AccessCode.objects.filter(document=document, user=viewer).exists())
        self.assertTrue(Notification.objects.filter(user=viewer, title='View-only access request declined').exists())

        self.client.force_login(viewer)
        response = self.client.get(reverse('work_document_view', args=[document.pk]))
        self.assertContains(response, 'Please contact the project owner first.')
        self.assertContains(response, 'Submit view request')
        self.client.post(reverse('request_document_view', args=[document.pk]), {'reason': 'Updated request'})
        self.assertEqual(DocumentViewRequest.objects.filter(document=document, user=viewer, status='pending').count(), 1)

    def test_admin_approval_of_document_download_request_issues_code(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        document = WorkDocument.objects.create(
            owner=self.user,
            title='Downloadable work',
            file=SimpleUploadedFile('downloadable.txt', b'Private work'),
        )
        download_request = DownloadRequest.objects.create(
            document=document,
            user=self.user,
            amount=25,
            status='pending',
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse('admin_module_edit', args=['download-requests', download_request.pk]),
            {
                'document': document.pk,
                'user': self.user.pk,
                'amount': download_request.amount,
                'status': 'approved',
                'reference': download_request.reference,
            },
        )

        self.assertRedirects(response, reverse('admin_module', args=['download-requests']))
        code = AccessCode.objects.get(download_request=download_request)
        self.assertEqual(code.document, document)
        self.assertEqual(code.user, self.user)
        self.assertEqual(code.max_downloads, 1)

    def test_admin_upload_and_approved_user_document_download(self):
        recipient = get_user_model().objects.create_user(username='document_recipient', password='strong-password-123')
        UserProfile.objects.create(user=recipient, role='student')
        proposal = ProjectProposal.objects.create(user=recipient, title='Assigned document request')
        self.client.force_login(self.user)

        upload_response = self.client.post(
            reverse('admin_module_add', args=['documents']),
            {
                'title': 'Assigned uploaded file',
                'owner': recipient.pk,
                'proposal': proposal.pk,
                'file': SimpleUploadedFile('assigned.txt', b'approved private content'),
                'description': 'A real file assigned to this account.',
                'access_level': 'download',
                'download_price': '25.00',
                'print_allowed': 'on',
                'share_allowed': 'on',
                'access_code_expiry_days': '7',
                'access_code_max_downloads': '1',
                'progress_percent': '0',
                'progress_status': 'completed',
                'watermark_enabled': 'on',
                'status': 'active',
            },
        )

        self.assertRedirects(upload_response, reverse('admin_module', args=['documents']))
        document = WorkDocument.objects.get(title='Assigned uploaded file')
        self.addCleanup(document.file.storage.delete, document.file.name)
        self.assertTrue(document.file.storage.exists(document.file.name))
        admin_documents = self.client.get(reverse('admin_module', args=['documents']))
        self.assertContains(admin_documents, proposal.ticket_reference)
        self.assertContains(admin_documents, reverse('work_document_view', args=[document.pk]))

        self.client.force_login(recipient)
        recipient_dashboard = self.client.get(reverse('work_dashboard'), follow=True)
        self.assertContains(recipient_dashboard, proposal.ticket_reference)
        self.assertContains(recipient_dashboard, 'View / request access')
        self.assertNotContains(recipient_dashboard, 'Paid download options')
        self.assertNotContains(recipient_dashboard, reverse('download_work_document', args=[document.pk]))

        self.client.force_login(self.user)
        download_request = DownloadRequest.objects.create(
            document=document,
            user=recipient,
            amount=document.download_price,
            status='pending',
        )
        approval_response = self.client.post(
            reverse('admin_module_edit', args=['download-requests', download_request.pk]),
            {
                'document': document.pk,
                'user': recipient.pk,
                'amount': download_request.amount,
                'status': 'approved',
                'reference': download_request.reference,
            },
        )
        self.assertRedirects(approval_response, reverse('admin_module', args=['download-requests']))
        code = AccessCode.objects.get(download_request=download_request)
        self.assertTrue(Notification.objects.filter(audience=recipient.username, title='Download access approved').exists())
        self.assertContains(
            self.client.get(reverse('admin_module', args=['access-codes'])),
            'Send code to user dashboard',
        )
        send_response = self.client.post(
            reverse('admin_module', args=['access-codes']),
            {'access_code_id': code.pk},
        )
        self.assertRedirects(send_response, reverse('admin_module', args=['access-codes']))

        self.client.force_login(recipient)
        self.assertContains(self.client.get(reverse('user_dashboard')), code.code)
        self.assertContains(self.client.get(reverse('work_document_view', args=[document.pk])), 'Code required')
        self.assertNotContains(self.client.get(reverse('work_document_view', args=[document.pk])), code.code)
        self.client.post(reverse('redeem_document_code', args=[document.pk]), {'code': code.code})
        preview_response = self.client.get(reverse('preview_work_document', args=[document.pk]))
        self.assertEqual(b''.join(preview_response.streaming_content), b'approved private content')
        preview_response.close()
        download_response = self.client.get(reverse('download_work_document', args=[document.pk]))
        self.assertEqual(download_response.status_code, 200)
        self.assertEqual(b''.join(download_response.streaming_content), b'approved private content')
        download_response.close()
        code.refresh_from_db()
        self.assertFalse(code.is_active)

    def test_admin_cannot_link_document_to_another_users_request(self):
        recipient = get_user_model().objects.create_user(username='request_owner', password='strong-password-123')
        different_user = get_user_model().objects.create_user(username='different_owner', password='strong-password-123')
        proposal = ProjectProposal.objects.create(user=recipient, title='Private request')
        self.client.force_login(self.user)

        response = self.client.post(
            reverse('admin_module_add', args=['documents']),
            {
                'title': 'Mismatched document',
                'owner': different_user.pk,
                'proposal': proposal.pk,
                'file': SimpleUploadedFile('mismatch.txt', b'private work'),
                'description': '',
                'access_level': 'view_only',
                'download_price': '0.00',
                'progress_percent': '0',
                'progress_status': 'assigned',
                'access_code_expiry_days': '7',
                'access_code_max_downloads': '1',
                'status': 'active',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'The assigned user must own the selected project request.')
        self.assertFalse(WorkDocument.objects.filter(proposal=proposal).exists())

    def test_registration_creates_selected_student_role(self):
        with override_settings(
            TWILIO_ACCOUNT_SID='ACtest',
            TWILIO_AUTH_TOKEN='test-token',
            TWILIO_MESSAGING_SERVICE_SID='MGtest',
            TWILIO_FROM_NUMBER='',
        ):
            with patch('portal.registration_otp._send_twilio_sms') as send_sms:
                with patch('portal.registration_otp.secrets.randbelow', return_value=427):
                    response = self.client.post(reverse('register'), {
                        'first_name': 'New',
                        'last_name': 'Student',
                        'username': 'newstudent',
                        'email': 'newstudent@example.com',
                        'country_code': 'KE',
                        'phone_number': '0700000001',
                        'password1': 'strong-password-123',
                        'password2': 'strong-password-123',
                        'role': 'student',
                        'next': f'/?service={self.service.pk}',
                    }, REMOTE_ADDR='192.0.2.10')

        self.assertRedirects(response, reverse('registration_phone_verification'))
        send_sms.assert_called_once()
        self.assertEqual(send_sms.call_args.args[0], '+254700000001')
        self.assertIn('0427', send_sms.call_args.args[1])
        profile = UserProfile.objects.get(user__username='newstudent')
        self.assertEqual(profile.role, 'student')
        self.assertEqual(profile.country_code, 'KE')
        self.assertEqual(profile.phone_number, '+254700000001')
        self.assertFalse(profile.is_approved)
        self.assertFalse(profile.is_phone_verified)
        self.assertTrue(profile.phone_verification_required)

        verification_page = self.client.get(reverse('registration_phone_verification'))
        self.assertContains(verification_page, 'data-bs-otp')
        response = self.client.post(
            reverse('registration_phone_verification'),
            {'code': '0427'},
            REMOTE_ADDR='192.0.2.10',
        )
        self.assertContains(response, 'Waiting for approval')
        self.assertContains(response, 'data-registration-copy')
        self.assertEqual(response.context['next_url'], f'/?service={self.service.pk}')
        self.assertContains(response, f'/login/?next=/%3Fservice%3D{self.service.pk}')
        profile.refresh_from_db()
        self.assertTrue(profile.is_phone_verified)
        self.assertFalse(profile.is_approved)

    def test_registration_creates_cybersecurity_role(self):
        registration_page = self.client.get(reverse('register'))
        self.assertContains(registration_page, 'value="cybersecurity">Cyber Online')
        self.assertNotContains(registration_page, 'value="cybersecurity">Cybersecurity')

        with override_settings(
            TWILIO_ACCOUNT_SID='ACtest',
            TWILIO_AUTH_TOKEN='test-token',
            TWILIO_MESSAGING_SERVICE_SID='MGtest',
            TWILIO_FROM_NUMBER='',
        ):
            with patch('portal.registration_otp._send_twilio_sms'):
                with patch('portal.registration_otp.secrets.randbelow', return_value=0):
                    response = self.client.post(reverse('register'), {
                        'first_name': 'Cyber',
                        'last_name': 'Learner',
                        'username': 'cyberlearner',
                        'email': 'cyberlearner@example.com',
                        'country_code': 'KE',
                        'phone_number': '0700000003',
                        'password1': 'strong-password-123',
                        'password2': 'strong-password-123',
                        'role': 'cybersecurity',
                    }, REMOTE_ADDR='192.0.2.11')

        self.assertRedirects(response, reverse('registration_phone_verification'))
        profile = UserProfile.objects.get(user__username='cyberlearner')
        self.assertEqual(profile.role, 'cybersecurity')
        self.assertFalse(profile.is_approved)
        response = self.client.post(
            reverse('registration_phone_verification'),
            {'code': '0000'},
            REMOTE_ADDR='192.0.2.11',
        )
        self.assertContains(response, 'Waiting for approval')
        profile.refresh_from_db()
        self.assertTrue(profile.is_phone_verified)

    def test_registration_requires_twilio_configuration_before_creating_account(self):
        registration_data = {
            'first_name': 'Missing',
            'last_name': 'Provider',
            'username': 'missingprovider',
            'email': 'missing-provider@example.com',
            'country_code': 'KE',
            'phone_number': '0700000008',
            'password1': 'strong-password-123',
            'password2': 'strong-password-123',
            'role': 'student',
        }
        with override_settings(
            TWILIO_ACCOUNT_SID='',
            TWILIO_AUTH_TOKEN='',
            TWILIO_MESSAGING_SERVICE_SID='',
            TWILIO_FROM_NUMBER='',
        ):
            response = self.client.post(reverse('register'), registration_data)

        self.assertContains(response, 'Phone verification is temporarily unavailable')
        self.assertFalse(get_user_model().objects.filter(username='missingprovider').exists())

    def test_registration_sms_rejection_is_visible_and_does_not_verify_account(self):
        from .registration_otp import RegistrationOTPError

        registration_data = {
            'first_name': 'SMS',
            'last_name': 'Rejected',
            'username': 'smsrejected',
            'email': 'sms-rejected@example.com',
            'country_code': 'KE',
            'phone_number': '0700000012',
            'password1': 'strong-password-123',
            'password2': 'strong-password-123',
            'role': 'student',
        }
        with override_settings(
            TWILIO_ACCOUNT_SID='ACtest',
            TWILIO_AUTH_TOKEN='test-token',
            TWILIO_MESSAGING_SERVICE_SID='MGtest',
            TWILIO_FROM_NUMBER='',
        ):
            with patch(
                'portal.registration_otp._send_twilio_sms',
                side_effect=RegistrationOTPError('The SMS provider could not accept your verification message.'),
            ):
                response = self.client.post(
                    reverse('register'),
                    registration_data,
                    REMOTE_ADDR='192.0.2.21',
                    follow=True,
                )

        self.assertContains(response, 'The SMS provider could not accept your verification message.')
        profile = UserProfile.objects.get(user__username='smsrejected')
        self.assertFalse(profile.is_phone_verified)
        self.assertFalse(profile.is_approved)

    def test_phone_verification_is_required_for_sign_in_and_admin_approval(self):
        unverified = get_user_model().objects.create_user(
            username='unverifiedsignup',
            email='unverified@example.com',
            password='strong-password-123',
        )
        UserProfile.objects.create(
            user=unverified,
            role='student',
            phone_number='+254700000009',
            is_approved=False,
            phone_verification_required=True,
        )

        login_response = self.client.post(reverse('login'), {
            'username': unverified.username,
            'password': 'strong-password-123',
        })
        self.assertContains(login_response, 'Verify your registration phone number')
        self.assertNotIn('_auth_user_id', self.client.session)

        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)
        approval_response = self.client.post(
            reverse('admin_module_edit', args=['users', unverified.pk]),
            {
                'username': unverified.username,
                'email': unverified.email,
                'first_name': '',
                'last_name': '',
                'is_active': 'on',
                'role': 'student',
                'phone_number': '+254700000009',
                'is_approved': 'on',
                'password': '',
            },
        )
        self.assertContains(
            approval_response,
            'Verify the registration phone number before approving this account.',
        )
        unverified.profile.refresh_from_db()
        self.assertFalse(unverified.profile.is_approved)

    def test_email_sign_in_code_cannot_bypass_registration_phone_verification(self):
        unverified = get_user_model().objects.create_user(
            username='emailotp_unverified',
            email='emailotp-unverified@example.com',
            password='strong-password-123',
        )
        UserProfile.objects.create(
            user=unverified,
            role='student',
            is_approved=True,
            phone_verification_required=True,
        )
        session = self.client.session
        session['verification_user_id'] = unverified.pk
        session.save()
        cache.set(f'verification-login:{unverified.pk}', '123456', 600)

        response = self.client.post(reverse('verification_code'), {'code': '123456'})

        self.assertContains(response, 'Verify your registration phone number')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_registration_code_locks_after_five_attempts_and_can_be_resent(self):
        registration_data = {
            'first_name': 'Code',
            'last_name': 'Retry',
            'username': 'coderetry',
            'email': 'code-retry@example.com',
            'country_code': 'KE',
            'phone_number': '0700000010',
            'password1': 'strong-password-123',
            'password2': 'strong-password-123',
            'role': 'student',
        }
        with override_settings(
            TWILIO_ACCOUNT_SID='ACtest',
            TWILIO_AUTH_TOKEN='test-token',
            TWILIO_MESSAGING_SERVICE_SID='MGtest',
            TWILIO_FROM_NUMBER='',
        ):
            with patch('portal.registration_otp._send_twilio_sms') as send_sms:
                with patch('portal.registration_otp.secrets.randbelow', return_value=9876):
                    start_response = self.client.post(
                        reverse('register'),
                        registration_data,
                        REMOTE_ADDR='198.51.100.20',
                    )
                    self.assertRedirects(start_response, reverse('registration_phone_verification'))
                    user = get_user_model().objects.get(username='coderetry')

                    for _ in range(5):
                        response = self.client.post(
                            reverse('registration_phone_verification'),
                            {'code': '0000'},
                            REMOTE_ADDR='198.51.100.20',
                        )
                    self.assertContains(response, 'Too many incorrect codes')

                    cooldown_response = self.client.post(
                        reverse('registration_phone_verification'),
                        {'action': 'resend'},
                        REMOTE_ADDR='198.51.100.20',
                        follow=True,
                    )
                    self.assertContains(cooldown_response, 'Please wait before requesting another verification code.')
                    self.assertEqual(send_sms.call_count, 1)
                    cache.delete(f'registration-otp:resend:{user.pk}')
                    resend_response = self.client.post(
                        reverse('registration_phone_verification'),
                        {'action': 'resend'},
                        REMOTE_ADDR='198.51.100.20',
                    )
                    self.assertRedirects(resend_response, reverse('registration_phone_verification'))
                    verify_response = self.client.post(
                        reverse('registration_phone_verification'),
                        {'code': '9876'},
                        REMOTE_ADDR='198.51.100.20',
                    )

        self.assertContains(verify_response, 'Waiting for approval')
        self.assertEqual(send_sms.call_count, 2)
        user.profile.refresh_from_db()
        self.assertTrue(user.profile.is_phone_verified)
        self.assertFalse(user.profile.is_approved)

    def test_registration_sms_is_rate_limited_by_ip(self):
        from .registration_otp import RegistrationOTPError, issue_registration_code

        with override_settings(
            TWILIO_ACCOUNT_SID='ACtest',
            TWILIO_AUTH_TOKEN='test-token',
            TWILIO_MESSAGING_SERVICE_SID='MGtest',
            TWILIO_FROM_NUMBER='',
        ):
            with patch('portal.registration_otp._send_twilio_sms') as send_sms:
                for user_id in range(5):
                    issue_registration_code(
                        f'quota-user-{user_id}',
                        f'+2547000000{user_id:02d}',
                        '203.0.113.56',
                    )
                with self.assertRaises(RegistrationOTPError):
                    issue_registration_code('quota-user-over-limit', '+254700000099', '203.0.113.56')

        self.assertEqual(send_sms.call_count, 5)

    def test_twilio_sender_posts_to_messaging_service_and_surfaces_rejection(self):
        from urllib.error import HTTPError
        from urllib.parse import parse_qs

        from .registration_otp import RegistrationOTPError, _send_twilio_sms

        class AcceptedResponse:
            status = 201

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_value, traceback):
                return False

        with override_settings(
            TWILIO_ACCOUNT_SID='ACtest',
            TWILIO_AUTH_TOKEN='test-token',
            TWILIO_MESSAGING_SERVICE_SID='MGtest',
            TWILIO_FROM_NUMBER='',
            TWILIO_TIMEOUT_SECONDS=7,
        ):
            with patch('portal.registration_otp.urlopen', return_value=AcceptedResponse()) as urlopen_mock:
                _send_twilio_sms('+254700000011', 'Your code is 1234.')

            request = urlopen_mock.call_args.args[0]
            fields = parse_qs(request.data.decode())
            self.assertEqual(fields['To'], ['+254700000011'])
            self.assertEqual(fields['Body'], ['Your code is 1234.'])
            self.assertEqual(fields['MessagingServiceSid'], ['MGtest'])
            self.assertTrue(request.get_header('Authorization').startswith('Basic '))
            self.assertEqual(urlopen_mock.call_args.kwargs['timeout'], 7)

            with patch(
                'portal.registration_otp.urlopen',
                side_effect=HTTPError('https://api.twilio.com/', 400, 'rejected', {}, None),
            ):
                with self.assertRaises(RegistrationOTPError):
                    _send_twilio_sms('+254700000011', 'Your code is 1234.')

    def test_registration_rejects_external_next_url(self):
        response = self.client.get(reverse('register'), {'next': 'https://example.com/'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['next_url'], '')
        self.assertNotContains(response, 'https://example.com/')

    def test_registration_form_accepts_typed_identity_and_phone_fields(self):
        form = RegistrationForm(data={
            'first_name': 'Ada',
            'last_name': 'Lovelace',
            'username': 'AdaUser',
            'email': 'ada@example.com',
            'country_code': 'KE',
            'phone_number': '0700000001',
            'password1': 'N0rth!42',
            'password2': 'N0rth!42',
            'role': 'student',
        })

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['phone_number'], '+254700000001')

    def test_registration_requires_first_and_last_name(self):
        form = RegistrationForm(data={
            'username': 'RequiredName',
            'email': 'required@example.com',
            'country_code': 'KE',
            'phone_number': '0700000002',
            'password1': 'N0rth!42',
            'password2': 'N0rth!42',
            'role': 'student',
        })

        self.assertFalse(form.is_valid())
        self.assertIn('first_name', form.errors)
        self.assertIn('last_name', form.errors)

    def test_registration_rejects_phone_number_for_a_different_country(self):
        form = RegistrationForm(data={
            'username': 'AdaUser',
            'email': 'ada@example.com',
            'country_code': 'KE',
            'phone_number': '+12025550123',
            'password1': 'secure-passphrase-2026',
            'password2': 'secure-passphrase-2026',
            'role': 'student',
        })

        self.assertFalse(form.is_valid())
        self.assertIn('Enter a valid phone number for the selected country.', form.errors['phone_number'])

    def test_admin_can_verify_registered_user_phone(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        user = get_user_model().objects.create_user(username='phoneuser', password='strong-password-123')
        UserProfile.objects.create(user=user, role='student', phone_number='+254700000002')
        self.client.force_login(self.user)

        response = self.client.post(reverse('admin_verify_user_phone', args=[user.pk]))

        self.assertRedirects(response, reverse('admin_module', args=['users']))
        self.assertTrue(UserProfile.objects.get(user=user).is_phone_verified)

    def test_registration_rejects_password_that_is_too_short(self):
        response = self.client.post(reverse('register'), {
            'username': 'user4',
            'email': 'user4@example.com',
            'country_code': 'KE',
            'phone_number': '0700000004',
            'password1': 'a1b2',
            'password2': 'a1b2',
            'role': 'student',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'at least 8 characters')

    def test_common_registration_passwords_remain_rejected(self):
        form = RegistrationForm(data={
            'username': 'freshuser',
            'email': 'freshuser@example.com',
            'country_code': 'KE',
            'phone_number': '0700000004',
            'password1': 'password',
            'password2': 'password',
            'role': 'student',
        })

        self.assertFalse(form.is_valid())
        self.assertIn('This password is too common.', str(form.errors))

    def test_administrator_passwords_keep_the_twelve_character_minimum(self):
        validator = RoleBasedMinimumLengthValidator()
        student = get_user_model().objects.create_user(username='password_student', email='pstudent@example.com')
        UserProfile.objects.create(user=student, role='student')

        validator.validate('N0rth!42', student)
        with self.assertRaises(ValidationError) as error:
            validator.validate('N0rth!42', self.user)

        self.assertIn('at least 12 characters', str(error.exception))

    def test_student_dashboard_accepts_complaint_and_creates_support_ticket(self):
        student = get_user_model().objects.create_user(username='complaint_student', password='strong-password-123')
        UserProfile.objects.create(user=student, role='student')
        self.client.force_login(student)

        response = self.client.post(reverse('student_dashboard'), {
            'action': 'submit_support',
            'category': 'complaint',
            'subject': 'Payment access issue',
            'description': 'I paid but did not receive the access code.',
        })

        self.assertRedirects(response, f"{reverse('user_dashboard')}#user-support")
        ticket = SupportTicket.objects.get(user=student, subject='Payment access issue')
        self.assertEqual(ticket.category, 'complaint')
        self.assertRegex(ticket.reference, r'^LSDT-CMP-\d{4}-[A-F0-9]{16}$')
        dashboard_response = self.client.get(reverse('student_dashboard'))
        self.assertContains(dashboard_response, ticket.reference)
        self.assertContains(dashboard_response, 'Complaints &amp; support')

        self.client.force_login(self.user)
        admin_response = self.client.get(reverse('admin_module', args=['support']), {'q': ticket.reference})
        self.assertContains(admin_response, ticket.reference)

    def test_registration_cannot_create_admin_role(self):
        response = self.client.post(reverse('register'), {
            'username': 'publicadmin',
            'email': 'publicadmin@example.com',
            'country_code': 'KE',
            'phone_number': '0700000006',
            'password1': 'strong-password-123',
            'password2': 'strong-password-123',
            'role': 'super_admin',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Select a valid choice')
        self.assertFalse(get_user_model().objects.filter(username='publicadmin').exists())

    def test_registration_requires_a_phone_number(self):
        response = self.client.post(reverse('register'), {
            'username': 'user5',
            'email': 'user5@example.com',
            'country_code': 'KE',
            'password1': 'strong-password-123',
            'password2': 'strong-password-123',
            'role': 'student',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'This field is required.')

    def test_duplicate_username_is_rejected_with_clear_error(self):
        response = self.client.post(reverse('register'), {
            'username': self.user.username,
            'email': 'duplicate@example.com',
            'country_code': 'KE',
            'phone_number': '0700000007',
            'password1': 'secure-passphrase-2026',
            'password2': 'secure-passphrase-2026',
            'role': 'student',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'already in use')

    def test_duplicate_valid_registration_returns_form_instead_of_integrity_error(self):
        response = self.client.post(reverse('register'), {
            'first_name': 'Leina',
            'last_name': 'Tikani',
            'username': self.user.username,
            'email': 'different@example.com',
            'country_code': 'KE',
            'phone_number': '+254700000099',
            'password1': 'secure-passphrase-2026',
            'password2': 'secure-passphrase-2026',
            'role': 'student',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'This username is already in use.')
        self.assertContains(response, 'Create account')

    def test_password_reset_page_has_accessible_form_and_generic_completion(self):
        response = self.client.get(reverse('password_reset'))

        self.assertContains(response, 'password-reset-title')
        self.assertContains(response, 'name="email"')
        self.assertContains(response, 'Private by design.')
        self.assertContains(response, 'Recover your username instead')

        response = self.client.post(reverse('password_reset'), {'email': 'not-registered@example.com'})
        self.assertRedirects(response, reverse('password_reset_done'))
        completion_response = self.client.get(reverse('password_reset_done'))
        self.assertContains(completion_response, 'If an account uses that email')

    def test_login_accepts_valid_credentials_and_rejects_invalid_credentials(self):
        self.user.set_password('a1b2')
        self.user.save(update_fields=['password'])

        invalid_response = self.client.post(reverse('login'), {'username': self.user.username, 'password': 'wrong1'})
        self.assertEqual(invalid_response.status_code, 200)
        self.assertContains(invalid_response, 'Please enter a correct username and password')

        valid_response = self.client.post(reverse('login'), {'username': self.user.username, 'password': 'a1b2'})
        self.assertEqual(valid_response.status_code, 302)
        self.assertEqual(valid_response.url, reverse('admin_dashboard'))

    def test_login_accepts_registered_phone_number(self):
        self.user.set_password('strong-password-123')
        self.user.save(update_fields=['password'])
        self.user.profile.country_code = 'KE'
        self.user.profile.phone_number = '+254700000010'
        self.user.profile.save(update_fields=['country_code', 'phone_number'])

        response = self.client.post(reverse('login'), {
            'username': '+254700000010',
            'password': 'strong-password-123',
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('admin_dashboard'))

    def test_login_directly_opens_the_signed_in_users_role_dashboard(self):
        student = get_user_model().objects.create_user(
            username='direct_student',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=student, role='student')

        response = self.client.post(reverse('login'), {
            'username': student.username,
            'password': 'strong-password-123',
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('student_dashboard'))

    def test_login_from_home_opens_the_signed_in_users_role_dashboard(self):
        student = get_user_model().objects.create_user(
            username='home_return_student',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=student, role='student')

        response = self.client.post(reverse('login'), {
            'username': student.username,
            'password': 'strong-password-123',
            'next': reverse('home'),
        })

        self.assertRedirects(response, reverse('student_dashboard'))

    def test_normal_user_login_opens_streamlined_dashboard(self):
        normal_user = get_user_model().objects.create_user(
            username='direct_normal_user',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=normal_user, role='normal_user')

        login_response = self.client.post(reverse('login'), {
            'username': normal_user.username,
            'password': 'strong-password-123',
        })

        self.assertRedirects(login_response, reverse('normal_user_dashboard'))
        dashboard_response = self.client.get(login_response.url)
        self.assertNotContains(dashboard_response, 'id="documents"')
        self.assertNotContains(dashboard_response, 'My work files')
        self.assertNotContains(dashboard_response, 'Your assigned work and deliverables will appear here.')
        self.assertNotContains(dashboard_response, 'Payment history')
        self.assertContains(dashboard_response, 'css/user-dashboard.css')
        self.assertContains(dashboard_response, 'js/portal.js')
        self.assertNotContains(dashboard_response, 'href="/dashboard/#support"')
        self.assertNotContains(dashboard_response, 'class="topbar"')
        self.assertContains(dashboard_response, 'Sign out')

    def test_password_login_blocks_attempts_after_five_failures(self):
        rate_key = 'login-failures:127.0.0.1'
        cache.delete(rate_key)
        self.addCleanup(cache.delete, rate_key)

        for _ in range(5):
            response = self.client.post(reverse('login'), {
                'username': self.user.username,
                'password': 'incorrect-password',
            })

        self.assertContains(response, 'Too many failed attempts')
        blocked_response = self.client.post(reverse('login'), {
            'username': self.user.username,
            'password': 'strong-password-123',
        })

        self.assertEqual(blocked_response.status_code, 200)
        self.assertContains(blocked_response, 'Too many failed attempts')
        self.assertNotContains(blocked_response, 'Try again in 15 minutes.')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_email_verification_cannot_bypass_pending_account_approval(self):
        pending_user = get_user_model().objects.create_user(
            username='otp_pending',
            email='otp_pending@example.com',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=pending_user, role='student', is_approved=False)
        session = self.client.session
        session['verification_user_id'] = pending_user.pk
        session.save()
        cache.set(f'verification-login:{pending_user.pk}', '123456', 600)

        response = self.client.post(reverse('verification_code'), {'code': '123456'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'waiting for administrator approval')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_email_verification_from_home_opens_the_role_dashboard(self):
        student = get_user_model().objects.create_user(
            username='otp_direct_student',
            email='otp_direct_student@example.com',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=student, role='student', is_approved=True)
        session = self.client.session
        session['verification_user_id'] = student.pk
        session['verification_next'] = reverse('home')
        session.save()
        cache.set(f'verification-login:{student.pk}', '123456', 600)
        self.addCleanup(cache.delete, f'verification-login:{student.pk}')

        response = self.client.post(reverse('verification_code'), {'code': '123456'})

        self.assertRedirects(response, reverse('student_dashboard'))

    def test_email_verification_requests_are_rate_limited(self):
        user = get_user_model().objects.create_user(
            username='otp_request_limit',
            email='otp_request_limit@example.com',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=user, role='student', is_approved=True)
        request_key = f'verification-login-request:{user.pk}'
        attempt_key = f'verification-login-attempts:{user.pk}'
        cache.delete(request_key)
        cache.delete(attempt_key)
        self.addCleanup(cache.delete, request_key)
        self.addCleanup(cache.delete, attempt_key)

        with patch('portal.views.send_mail') as send_mail:
            response = self.client.post(reverse('verification_sign_in'), {'identifier': user.username})
            self.assertRedirects(response, reverse('verification_code'))

            rate_limited_response = self.client.post(
                reverse('verification_sign_in'),
                {'identifier': user.username},
            )

        self.assertContains(rate_limited_response, 'wait one minute')
        send_mail.assert_called_once()

    def test_email_verification_locks_after_five_invalid_codes(self):
        user = get_user_model().objects.create_user(
            username='otp_attempts',
            email='otp_attempts@example.com',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=user, role='student', is_approved=True)
        session = self.client.session
        session['verification_user_id'] = user.pk
        session.save()
        cache.set(f'verification-login:{user.pk}', '123456', 600)

        for _ in range(5):
            response = self.client.post(reverse('verification_code'), {'code': '999999'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Too many attempts')
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertIsNone(cache.get(f'verification-login:{user.pk}'))

    def test_each_role_renders_the_shared_user_dashboard(self):
        role_urls = {
            'normal_user': 'normal_user_dashboard',
            'assistant_admin': 'assistant_admin_dashboard',
            'manager': 'manager_dashboard',
            'staff': 'staff_dashboard',
            'instructor': 'instructor_dashboard',
            'developer': 'developer_dashboard',
            'designer': 'designer_dashboard',
            'client': 'client_dashboard',
            'student': 'student_dashboard',
            'cybersecurity': 'cybersecurity_dashboard',
            'employment': 'employment_dashboard',
            'advertiser': 'advertiser_dashboard',
            'freelancer': 'freelancer_dashboard',
            'creator': 'creator_dashboard',
            'custom': 'custom_dashboard',
            'support': 'support_dashboard',
        }
        for role, url_name in role_urls.items():
            user = get_user_model().objects.create_user(username=f'{role}_user', password='strong-password-123')
            UserProfile.objects.create(user=user, role=role)
            self.client.force_login(user)
            response = self.client.get(reverse('dashboard'))
            self.assertRedirects(response, reverse(url_name), msg_prefix=f'{role}: ')
            dashboard_response = self.client.get(reverse(url_name))
            self.assertEqual(dashboard_response.status_code, 200, f'{role}: dashboard did not render')
            self.assertTemplateUsed(dashboard_response, 'user/users/dashboard.html')
            self.assertContains(dashboard_response, 'id="overview"', msg_prefix=f'{role}: ')
            self.assertContains(dashboard_response, 'aria-label="Dashboard navigation"', msg_prefix=f'{role}: ')
            self.assertContains(dashboard_response, 'aria-label="Workspace sections"', msg_prefix=f'{role}: ')
            self.assertContains(dashboard_response, 'dashboard-nav-group-title', msg_prefix=f'{role}: ')
            self.assertContains(dashboard_response, 'data-user-request-open', msg_prefix=f'{role}: ')
            self.assertContains(dashboard_response, 'aria-label="View notifications"', msg_prefix=f'{role}: ')
            self.assertContains(dashboard_response, 'id="user-notifications"', msg_prefix=f'{role}: ')
            self.assertContains(
                dashboard_response,
                'No notifications yet. Account updates and messages from the administrator will appear here.',
                msg_prefix=f'{role}: ',
            )
            role_label = dashboard_response.context['role_details']['label']
            self.assertContains(
                dashboard_response,
                f'aria-label="Recommended actions for {role_label} account"',
                msg_prefix=f'{role}: ',
            )
            self.assertContains(dashboard_response, 'Message support', msg_prefix=f'{role}: ')
            if role == 'cybersecurity':
                self.assertContains(dashboard_response, 'Open Cyber Online', msg_prefix=f'{role}: ')
                self.assertContains(dashboard_response, 'id="cybersecurity"', msg_prefix=f'{role}: ')
                self.assertContains(dashboard_response, 'Defensive security workspace', msg_prefix=f'{role}: ')
                self.assertTrue(dashboard_response.context['can_apply_for_work'])
            elif role in {'student', 'freelancer'}:
                self.assertContains(dashboard_response, 'Browse opportunities', msg_prefix=f'{role}: ')
                self.assertContains(dashboard_response, 'Update work profile', msg_prefix=f'{role}: ')
            elif role in {'client', 'advertiser'}:
                self.assertContains(dashboard_response, 'href="#post-opportunity"', msg_prefix=f'{role}: ')
                self.assertContains(dashboard_response, 'href="#applicants"', msg_prefix=f'{role}: ')
            else:
                self.assertNotContains(dashboard_response, 'id="cybersecurity"', msg_prefix=f'{role}: ')
            if role == 'employment':
                self.assertContains(dashboard_response, 'Book a New Service', msg_prefix=f'{role}: ')
                self.assertContains(dashboard_response, 'Message Admin', msg_prefix=f'{role}: ')
            else:
                self.assertNotContains(dashboard_response, 'Book a New Service', msg_prefix=f'{role}: ')
                self.assertNotContains(dashboard_response, 'Message Admin', msg_prefix=f'{role}: ')
            self.assertNotContains(dashboard_response, 'id="documents"', msg_prefix=f'{role}: ')
            self.assertNotContains(dashboard_response, 'id="project-payments"', msg_prefix=f'{role}: ')
            if role == 'employment':
                self.assertContains(dashboard_response, 'Payment history', msg_prefix=f'{role}: ')
                self.assertContains(dashboard_response, 'My work files', msg_prefix=f'{role}: ')
                self.assertContains(dashboard_response, 'Project downloads', msg_prefix=f'{role}: ')
            else:
                self.assertNotContains(dashboard_response, 'Payment history', msg_prefix=f'{role}: ')
                self.assertNotContains(dashboard_response, 'My work files', msg_prefix=f'{role}: ')
            self.assertNotContains(dashboard_response, 'Project/work downloads', msg_prefix=f'{role}: ')
            self.assertNotContains(dashboard_response, 'Related services', msg_prefix=f'{role}: ')
            self.assertNotContains(dashboard_response, 'Submit complaint', msg_prefix=f'{role}: ')
            self.assertNotContains(dashboard_response, 'class="dashboard-help"', msg_prefix=f'{role}: ')
            self.assertNotContains(dashboard_response, 'Quick start', msg_prefix=f'{role}: ')
            self.assertNotContains(dashboard_response, 'How to use this section', msg_prefix=f'{role}: ')

    def test_single_super_admin_can_open_admin_control_center(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)

        response = self.client.get(reverse('admin_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'ADMIN')
        self.assertContains(response, 'Administration dashboard')
        self.assertContains(response, 'People')
        self.assertContains(response, 'All admin modules')
        self.assertContains(response, 'Quick actions')
        self.assertContains(response, 'Create or update')
        self.assertContains(response, 'Daily activity')
        self.assertContains(response, 'Review queue')
        self.assertContains(response, 'Platform status')
        self.assertNotContains(response, 'Admin shortcuts')
        self.assertContains(response, 'System')
        self.assertContains(response, 'Assigned documents')
        self.assertContains(response, 'class="app-shell admin-shell"')
        self.assertContains(response, 'css/boundaries.css')
        self.assertNotContains(response, 'class="topbar"')
        self.assertNotContains(response, 'class="main-nav"')
        self.assertNotContains(response, 'class="footer"')

    def test_status_filter_on_non_status_admin_module_does_not_error(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse('admin_module', args=['security']), {'status': 'open'})

        self.assertEqual(response.status_code, 200)

    def test_super_admin_login_lands_on_admin_center_without_redirect_loop(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])

        response = self.client.post(reverse('login'), {
            'username': self.user.username,
            'password': 'strong-password-123',
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.redirect_chain, [
            (reverse('admin_dashboard'), 302),
        ])

    def test_super_admin_legacy_owner_dashboard_redirects_to_admin_center(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse('owner_dashboard'))

        self.assertRedirects(response, reverse('admin_dashboard'), fetch_redirect_response=False)

    def test_roles_module_lists_full_role_responsibilities(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)

        response = self.client.get(reverse('admin_module', args=['roles']))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Super Admin')
        self.assertContains(response, 'Manage all users and roles')
        self.assertContains(response, 'Manage all portal content')
        self.assertContains(response, 'Student')
        self.assertContains(response, 'Explore services')
        self.assertContains(response, 'Cyber Online')
        self.assertContains(response, 'Browse and apply for approved security roles')
        self.assertContains(response, 'Manage users')
        self.assertContains(response, 'Assign user')
        self.assertContains(response, '1 assigned user')

    def test_admin_dashboard_groups_every_control_once_and_links_to_all_modules(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)

        response = self.client.get(reverse('admin_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Administrator quick start')
        self.assertNotContains(response, 'Platform summary')
        self.assertNotContains(response, 'How to use this section')
        self.assertContains(response, 'Administration navigation')
        self.assertContains(response, 'class="lsdt-admin-welcome"')
        self.assertContains(response, 'admin-media/leina_system.jpeg')
        self.assertContains(response, 'All admin modules')
        self.assertContains(response, 'Administration status and actions')
        self.assertContains(response, 'Create user')
        self.assertContains(response, 'Post a job')
        self.assertNotContains(response, 'Admin shortcuts')
        self.assertNotContains(response, 'Quick navigation')
        right_sidebar = response.content.decode().partition(
            '<aside class="admin-right-sidebar admin-module-right"',
        )[2].partition('</aside>')[0]
        for module_key in ['users', 'jobs', 'services', 'events', 'branding', 'support', 'payments', 'notifications']:
            self.assertNotIn(
                'href="{}"'.format(reverse('admin_module', args=[module_key])),
                right_sidebar,
            )
        for section in ['Operations &amp; delivery', 'People &amp; approvals', 'Catalog &amp; payments', 'Website &amp; publishing', 'System &amp; oversight']:
            self.assertContains(response, section)
        section_modules = [
            module['slug']
            for section in response.context['app_part_sections']
            for module in section['modules']
        ]
        self.assertEqual(len(section_modules), len(set(section_modules)))
        self.assertCountEqual(
            section_modules,
            [module[0] for module in ADMIN_MODULES] + ['storefront-add'],
        )
        self.assertContains(response, reverse('admin_storefront_add'))
        self.assertContains(response, 'Manage records')
        self.assertContains(response, 'View only')
        for module_key, _, _, _ in ADMIN_MODULES:
            self.assertContains(response, reverse('admin_module', args=[module_key]))

    def test_admin_dashboard_shows_live_operations_metrics_and_recorded_activity(self):
        approval_user = get_user_model().objects.create_user(
            username='awaiting_approval',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=approval_user, role='student', is_approved=False)
        cyber_user = get_user_model().objects.create_user(
            username='cybersecurity_metric_user',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=cyber_user, role='cybersecurity')
        ProjectProposal.objects.create(user=self.user, title='Proposal awaiting review', status='submitted')
        document = WorkDocument.objects.create(
            owner=self.user,
            title='Work in progress',
            file=SimpleUploadedFile('work.txt', b'work file'),
            progress_status='in_progress',
        )
        AccessCode.objects.create(document=document, user=self.user, download_count=3)
        AuditLog.objects.create(
            actor=approval_user,
            action='Requested document download',
            object_type='WorkDocument',
            object_id=str(document.pk),
        )
        self.client.force_login(self.user)

        response = self.client.get(reverse('admin_dashboard'))

        self.assertEqual(response.status_code, 200)
        metrics = {metric['title']: metric['value'] for metric in response.context['operations_metrics']}
        self.assertEqual(metrics['Accounts awaiting approval'], 1)
        self.assertEqual(metrics['Project requests to review'], 1)
        self.assertEqual(metrics['Work in progress'], 1)
        self.assertEqual(metrics['Access-code download uses recorded'], 3)
        self.assertContains(response, 'Recent recorded actions')
        self.assertContains(response, 'Requested document download')
        self.assertNotContains(response, 'visitor page-by-page browsing is not tracked')
        self.assertContains(response, '<details class="admin-recorded-activity">')
        self.assertNotContains(response, '<details class="admin-recorded-activity" open>')
        user_metrics = dict(dict(response.context['metric_groups'])['Users'])
        self.assertEqual(user_metrics['Job seekers'], 2)

    def test_analytics_module_shows_grouped_platform_totals(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)

        response = self.client.get(reverse('admin_module', args=['analytics']))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'People &amp; accounts')
        self.assertContains(response, 'Work &amp; marketplace')
        self.assertContains(response, 'Registered users')
        self.assertContains(response, 'Public website')

    def test_other_roles_cannot_open_admin_control_center(self):
        staff_user = get_user_model().objects.create_user(username='ordinary_staff', password='strong-password-123')
        UserProfile.objects.create(user=staff_user, role='staff')
        self.client.force_login(staff_user)

        protected_admin_urls = [
            reverse('admin_dashboard'),
            reverse('admin_module', args=['users']),
            reverse('admin_module', args=['view-requests']),
            reverse('admin_module_add', args=['users']),
            reverse('admin_module_edit', args=['users', self.user.pk]),
            reverse('admin_module_delete', args=['users', self.user.pk]),
        ]
        for url in protected_admin_urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse('login'), response.url)

    def test_legacy_owner_cannot_access_admin_or_bypass_download_readiness(self):
        legacy_owner = get_user_model().objects.create_user(
            username='legacy_owner',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=legacy_owner, role='owner')
        project = Project.objects.create(
            title='Unfinished protected project',
            summary='The file is not ready for download.',
            price=100,
            download_file=SimpleUploadedFile('unfinished.txt', b'not ready'),
            download_ready=False,
        )
        self.client.force_login(legacy_owner)

        admin_response = self.client.get(reverse('admin_dashboard'))
        download_response = self.client.get(reverse('download_project', args=[project.pk]))

        self.assertEqual(admin_response.status_code, 302)
        self.assertIn(reverse('login'), admin_response.url)
        self.assertRedirects(download_response, reverse('dashboard'), fetch_redirect_response=False)

    def test_only_the_super_admin_profile_can_access_global_admin_dashboard(self):
        global_admin = get_user_model().objects.create_user(username='global_admin', password='strong-password-123')
        global_admin.is_staff = True
        global_admin.is_superuser = True
        global_admin.save(update_fields=['is_staff', 'is_superuser'])
        self.client.force_login(global_admin)

        response = self.client.get(reverse('admin_dashboard'))

        self.assertEqual(response.status_code, 302)

    def test_custom_admin_module_is_available_and_builtin_route_is_gone(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)

        module_response = self.client.get(reverse('admin_module', args=['users']))
        builtin_response = self.client.get('/django-admin/')

        self.assertEqual(module_response.status_code, 200)
        self.assertContains(module_response, 'User Management')
        self.assertContains(module_response, 'Administration status and actions')
        self.assertContains(module_response, 'Create or update')
        self.assertContains(module_response, 'Daily activity')
        self.assertContains(module_response, 'Review queue')
        self.assertContains(module_response, 'Platform status')
        self.assertNotContains(module_response, 'Quick navigation')

        additional_user = get_user_model().objects.create_user(
            username='sidebar_form_target',
            password='strong-password-123',
        )
        add_response = self.client.get(reverse('admin_module_add', args=['users']))
        delete_response = self.client.get(
            reverse('admin_module_delete', args=['users', additional_user.pk]),
        )
        for response in [add_response, delete_response]:
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, 'Daily activity')
            self.assertContains(response, 'Platform status')

        self.assertEqual(builtin_response.status_code, 404)

    def test_admin_user_list_shows_registration_and_last_sign_in_without_password(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        registered_user = get_user_model().objects.create_user(
            username='account_details_user',
            email='account-details@example.com',
            first_name='Account',
            last_name='Details',
            password='SensitivePassword123!',
        )
        UserProfile.objects.create(
            user=registered_user,
            role='student',
            country_code='KE',
            phone_number='+254700000004',
            is_approved=False,
        )
        self.client.force_login(self.user)

        response = self.client.get(reverse('admin_module', args=['users']))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'account_details_user')
        self.assertContains(response, 'account-details@example.com')
        self.assertContains(response, 'Country: KE')
        self.assertContains(response, 'Registered:')
        self.assertContains(response, 'Last sign-in:')
        self.assertContains(response, 'Never signed in')
        self.assertContains(response, 'Awaiting approval')
        self.assertContains(response, 'securely hashed; cannot be viewed')
        self.assertNotContains(response, 'SensitivePassword123!')

    def test_admin_can_send_a_private_portal_message_from_user_management(self):
        recipient = get_user_model().objects.create_user(
            username='portal_message_recipient',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=recipient, role='student')
        other_user = get_user_model().objects.create_user(
            username='portal_message_other',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=other_user, role='student')
        self.client.force_login(self.user)

        users_response = self.client.get(reverse('admin_module', args=['users']))
        notification_url = reverse('admin_module_add', args=['notifications'])
        self.assertContains(
            users_response,
            f'{notification_url}?user={recipient.pk}',
        )

        form_response = self.client.get(notification_url, {'user': recipient.pk})
        self.assertEqual(form_response.status_code, 200)
        self.assertEqual(form_response.context['form'].initial['user'], recipient.pk)
        self.assertContains(form_response, 'Email, SMS, and push delivery are not configured')

        response = self.client.post(
            f'{notification_url}?user={recipient.pk}',
            {
                'title': 'Your account update',
                'body': 'Your request has been reviewed.',
                'user': recipient.pk,
            },
        )

        self.assertEqual(response.status_code, 302)
        notification = Notification.objects.get(title='Your account update')
        self.assertEqual(notification.user, recipient)
        self.assertEqual(notification.audience, recipient.username)
        self.assertEqual(notification.channel, 'web')
        self.assertIsNotNone(notification.sent_at)

        self.client.force_login(recipient)
        recipient_response = self.client.get(reverse('student_dashboard'))
        self.assertContains(recipient_response, 'Your account update')
        self.assertContains(recipient_response, 'Your request has been reviewed.')

        self.client.force_login(other_user)
        other_response = self.client.get(reverse('student_dashboard'))
        self.assertNotContains(other_response, 'Your account update')

    def test_full_admin_can_manage_user_account_and_role(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)

        create_response = self.client.post(reverse('admin_module_add', args=['users']), {
            'username': 'managed_user',
            'email': 'managed@example.com',
            'first_name': 'Managed',
            'last_name': 'User',
            'is_active': 'on',
            'role': 'developer',
            'phone_number': '0700000000',
            'password': 'new-strong-password-123',
        })
        self.assertRedirects(create_response, reverse('admin_module', args=['users']))
        managed = get_user_model().objects.get(username='managed_user')
        self.assertEqual(managed.profile.role, 'developer')

        edit_response = self.client.post(reverse('admin_module_edit', args=['users', managed.pk]), {
            'username': 'managed_user',
            'email': 'updated@example.com',
            'first_name': 'Updated',
            'last_name': 'User',
            'is_active': 'on',
            'role': 'designer',
            'phone_number': '0711111111',
            'password': '',
        })
        self.assertRedirects(edit_response, reverse('admin_module', args=['users']))
        managed.refresh_from_db()
        self.assertEqual(managed.email, 'updated@example.com')
        self.assertEqual(managed.profile.role, 'designer')

        delete_response = self.client.post(reverse('admin_module_delete', args=['users', managed.pk]))
        self.assertRedirects(delete_response, reverse('admin_module', args=['users']))
        self.assertFalse(get_user_model().objects.filter(pk=managed.pk).exists())

    def test_user_role_filter_and_role_prefill_work_in_admin(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        designer = get_user_model().objects.create_user(username='designer_account', password='strong-password-123')
        UserProfile.objects.create(user=designer, role='designer')
        student = get_user_model().objects.create_user(username='student_account', password='strong-password-123')
        UserProfile.objects.create(user=student, role='student')
        self.client.force_login(self.user)

        response = self.client.get(reverse('admin_module', args=['users']), {'role': 'designer'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'designer_account')
        self.assertNotContains(response, 'student_account')
        form_response = self.client.get(reverse('admin_module_add', args=['users']), {'role': 'designer'})
        self.assertEqual(form_response.context['form']['role'].value(), 'designer')

    def test_admin_cannot_assign_a_second_super_admin_role(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)

        response = self.client.post(reverse('admin_module_add', args=['users']), {
            'username': 'duplicate_admin',
            'email': 'duplicate@example.com',
            'first_name': 'Duplicate',
            'last_name': 'Admin',
            'is_active': 'on',
            'role': 'super_admin',
            'phone_number': '',
            'password': 'new-strong-password-123',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Super Admin role is already assigned')
        self.assertFalse(get_user_model().objects.filter(username='duplicate_admin').exists())

    def test_admin_can_update_logo_and_banner_without_editing_html(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)
        header = SiteSection.objects.get(section_type='header')
        banner = SiteSection.objects.get(section_type='banner')

        with TemporaryDirectory() as media_root:
            with self.settings(MEDIA_ROOT=media_root):
                header_response = self.client.post(
                    reverse('admin_module_edit', args=['branding', header.pk]),
                    {
                        'section_type': 'header',
                        'title': 'LSDT Creative Studio',
                        'description': '',
                        'image': image_upload('logo.png', 'PNG'),
                        'is_active': 'on',
                        'sort_order': '0',
                        'content': '',
                    },
                )
                self.assertRedirects(header_response, reverse('admin_module', args=['branding']))

                banner_response = self.client.post(
                    reverse('admin_module_edit', args=['branding', banner.pk]),
                    {
                        'section_type': 'banner',
                        'title': 'Work made simple',
                        'description': 'Technology support for every team.',
                        'image': image_upload('banner.jpg', 'JPEG'),
                        'is_active': 'on',
                        'sort_order': '0',
                        'content': '',
                    },
                )
                self.assertRedirects(banner_response, reverse('admin_module', args=['branding']))

                home_response = self.client.get(reverse('home'))
                self.client.logout()
                detail_response = self.client.get(reverse('service_detail', args=[self.service.pk]))

        self.assertContains(home_response, 'LSDT Creative Studio')
        self.assertContains(home_response, 'Work made simple')
        self.assertContains(home_response, 'Technology support for every team.')
        self.assertContains(home_response, 'site-branding/logo.png')
        self.assertContains(home_response, 'site-branding/banner.jpg')
        self.assertContains(detail_response, 'site-branding/logo.png')
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse('admin_module', args=['branding'])), 'Edit header')
        self.assertContains(self.client.get(reverse('admin_module', args=['branding'])), 'Edit banner')

    def test_admin_module_supports_search_and_status_filtering(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        Service.objects.create(category=self.category, title='Unrelated Service')
        self.client.force_login(self.user)

        response = self.client.get(reverse('admin_module', args=['categories']), {'q': 'Development'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Development')
        self.assertNotContains(response, 'Unrelated Service')

    def test_admin_can_manage_projects_and_focus_layout_parts(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)

        projects_response = self.client.get(reverse('admin_module', args=['projects']))
        self.assertContains(projects_response, 'How to use Project Management')
        project_form_response = self.client.get(reverse('admin_module_add', args=['projects']))
        self.assertContains(project_form_response, 'Before you save')
        self.assertContains(project_form_response, 'Attach the actual project deliverable')

        project_response = self.client.post(reverse('admin_module_add', args=['projects']), {
            'title': 'LSDT client portal',
            'client': 'Example client',
            'summary': 'A practical portal project.',
            'image_url': 'https://example.com/project.jpg',
            'is_paid': 'on',
            'price': '2500',
            'services': [self.service.pk],
        })
        self.assertRedirects(project_response, reverse('admin_module', args=['projects']))
        self.assertTrue(Project.objects.filter(title='LSDT client portal').exists())

        SiteSection.objects.create(slug='header-copy', section_type='header', title='Header copy', content='Header')
        SiteSection.objects.create(slug='footer-copy', section_type='footer', title='Footer copy', content='Footer')
        layout_response = self.client.get(reverse('admin_module', args=['layout']), {'part': 'header'})
        self.assertEqual(layout_response.status_code, 200)
        self.assertContains(layout_response, 'Header copy')
        self.assertNotContains(layout_response, 'Footer copy')

    def test_custom_admin_can_create_category(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)

        response = self.client.post(reverse('admin_module_add', args=['categories']), {
            'name': 'Cybersecurity',
            'icon': 'C',
            'order': 10,
        })

        self.assertRedirects(response, reverse('admin_module', args=['categories']))
        self.assertTrue(Category.objects.filter(name='Cybersecurity').exists())

    def test_job_area_edit_delete_and_job_forms_use_admin_categories(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)
        category = Category.objects.create(name='Computer Science', icon='CS', order=10)

        self.assertContains(self.client.get(reverse('home')), 'Computer Science')
        job_form = self.client.get(reverse('admin_module_add', args=['jobs']))
        self.assertContains(job_form, f'<option value="{category.pk}">Computer Science</option>')

        edit_response = self.client.post(
            reverse('admin_module_edit', args=['categories', category.pk]),
            {
                'name': 'Data Science',
                'icon': 'DS',
                'logo_url': '',
                'order': '5',
            },
        )
        self.assertRedirects(edit_response, reverse('admin_module', args=['categories']))
        self.assertContains(self.client.get(reverse('home')), 'Data Science')
        self.assertContains(
            self.client.get(reverse('admin_module_add', args=['jobs'])),
            'Data Science',
        )

        delete_response = self.client.post(
            reverse('admin_module_delete', args=['categories', category.pk]),
        )
        self.assertRedirects(delete_response, reverse('admin_module', args=['categories']))
        self.assertFalse(Category.objects.filter(pk=category.pk).exists())
        self.assertNotContains(self.client.get(reverse('home')), 'Data Science')

    def test_admin_cannot_silently_delete_job_area_assigned_to_jobs(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)
        employer = EmployerProfile.objects.create(
            user=self.user,
            company_name='Test employer',
        )
        job = Job.objects.create(
            title='Category-protected job',
            employer=employer,
            category=self.category,
            description='Job using an existing job area.',
        )

        response = self.client.post(
            reverse('admin_module_delete', args=['categories', self.category.pk]),
            follow=True,
        )

        self.assertContains(response, 'Move those jobs to another area before deleting it.')
        self.assertTrue(Category.objects.filter(pk=self.category.pk).exists())
        self.assertEqual(job.category_id, self.category.pk)

    def test_storefront_add_selector_offers_only_the_three_catalogs(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)

        dashboard_response = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(dashboard_response.status_code, 200)
        self.assertContains(dashboard_response, reverse('admin_storefront_add'))

        response = self.client.get(reverse('admin_storefront_add'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.decode().count('type="radio"'), 3)
        for label in ('Laptops &amp; devices', 'Repairs', 'Products &amp; support'):
            self.assertContains(response, label)

        invalid_response = self.client.post(
            reverse('admin_storefront_add'),
            {'catalog': 'jobs'},
        )
        self.assertEqual(invalid_response.status_code, 200)
        self.assertContains(invalid_response, 'Select a valid choice')

        for catalog in ('devices', 'repairs', 'digital-listings'):
            selection_response = self.client.post(
                reverse('admin_storefront_add'),
                {'catalog': catalog},
            )
            self.assertRedirects(
                selection_response,
                reverse('admin_module_add', args=[catalog]),
            )

    def test_custom_admin_can_create_service(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)

        response = self.client.post(reverse('admin_module_add', args=['services']), {
            'category': self.category.pk,
            'title': 'API Integration',
            'subtitle': 'Connect your systems',
            'description': 'We build integrations and automation.',
            'is_featured': 'on',
            'order': 1,
        })

        self.assertRedirects(response, reverse('admin_module', args=['services']))
        self.assertTrue(Service.objects.filter(title='API Integration', category=self.category).exists())

    def test_admin_catalog_changes_appear_on_public_sidebar_and_center(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)

        category_response = self.client.post(reverse('admin_module_add', args=['categories']), {
            'name': 'Machine Learning',
            'icon': 'ML',
            'order': 20,
        })
        self.assertRedirects(category_response, reverse('admin_module', args=['categories']))
        category = Category.objects.get(name='Machine Learning')

        service_response = self.client.post(reverse('admin_module_add', args=['services']), {
            'category': category.pk,
            'title': 'Predictive Analytics',
            'subtitle': 'Practical machine learning systems',
            'description': 'Build and deploy useful prediction tools.',
            'image_url': 'https://example.com/ml.jpg',
            'order': 1,
        })
        self.assertRedirects(service_response, reverse('admin_module', args=['services']))

        home_response = self.client.get(reverse('home'), {'category': category.pk})
        self.assertContains(home_response, 'Machine Learning')
        self.assertContains(home_response, 'Predictive Analytics')

        service = Service.objects.get(title='Predictive Analytics')
        edit_response = self.client.post(reverse('admin_module_edit', args=['services', service.pk]), {
            'category': category.pk,
            'title': 'ML Consulting',
            'subtitle': 'Updated service',
            'description': 'Updated description.',
            'image_url': 'https://example.com/ml-updated.jpg',
            'order': 2,
        })
        self.assertRedirects(edit_response, reverse('admin_module', args=['services']))
        self.assertContains(self.client.get(reverse('home'), {'category': category.pk}), 'ML Consulting')

    def test_site_sections_can_be_managed_from_admin_and_rendered_on_home(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)

        response = self.client.post(reverse('admin_module_add', args=['layout']), {
            'slug': 'custom-banner',
            'section_type': 'banner',
            'title': 'Custom launch banner',
            'content': '<section class="custom-banner"><h1>Dynamic Banner</h1></section>',
            'is_active': 'on',
            'sort_order': 1,
        })

        self.assertRedirects(response, reverse('admin_module', args=['layout']))
        self.assertTrue(SiteSection.objects.filter(slug='custom-banner').exists())

        home_response = self.client.get(reverse('home'))
        self.assertContains(home_response, 'Dynamic Banner')
        self.assertContains(home_response, 'custom-banner')

    def test_approved_media_renders_in_home_and_detail_sidebars(self):
        video = MediaAsset.objects.create(
            title='Approved training video',
            media_type='video',
            status='approved',
            file=SimpleUploadedFile('training.mp4', b'video bytes', content_type='video/mp4'),
        )
        MediaAsset.objects.create(
            title='Hidden video',
            media_type='video',
            status='rejected',
            file=SimpleUploadedFile('hidden.mp4', b'video bytes', content_type='video/mp4'),
        )
        MediaAsset.objects.create(
            title='Live session',
            media_type='livestream',
            status='approved',
            external_url='https://example.com/live',
        )
        MediaAsset.objects.create(
            title='Linked video',
            media_type='video',
            status='approved',
            external_url='https://example.com/video',
        )

        home_response = self.client.get(reverse('home'))
        service_response = self.client.get(reverse('service_detail', args=[self.service.pk]))

        for response in (home_response, service_response):
            self.assertContains(response, video.title)
            self.assertContains(response, '/media/admin-media/training_')
            self.assertContains(response, '.mp4')
            self.assertContains(response, 'Live session')
            self.assertContains(response, 'https://example.com/live')
            self.assertContains(response, 'Linked video')
            self.assertContains(response, 'https://example.com/video')
            self.assertNotContains(response, 'Hidden video')

    def test_youtube_url_is_converted_to_sidebar_embed_url(self):
        video = MediaAsset.objects.create(
            title='YouTube training video',
            media_type='video',
            status='approved',
            external_url='https://www.youtube.com/watch?v=dQw4w9WgXcQ',
        )

        response = self.client.get(reverse('home'))

        self.assertEqual(video.embed_url, 'https://www.youtube.com/embed/dQw4w9WgXcQ')
        self.assertContains(response, 'https://www.youtube.com/embed/dQw4w9WgXcQ')

    def test_anonymous_users_can_see_approved_uploaded_and_livestream_media(self):
        MediaAsset.objects.create(
            title='Public uploaded video',
            media_type='video',
            status='approved',
            file=SimpleUploadedFile('public.mp4', b'video bytes', content_type='video/mp4'),
        )
        MediaAsset.objects.create(
            title='Public livestream URL',
            media_type='livestream',
            status='approved',
            external_url='https://www.youtube.com/watch?v=dQw4w9WgXcQ',
        )

        response = self.client.get(reverse('home'))

        self.assertContains(response, 'Public uploaded video')
        self.assertContains(response, 'Public livestream URL')
        self.assertContains(response, 'https://www.youtube.com/embed/dQw4w9WgXcQ')

    def test_right_sidebar_keeps_video_space_when_no_media_is_published(self):
        response = self.client.get(reverse('home'))

        self.assertContains(response, 'Video space')
        self.assertContains(response, 'No livestream is active')
        self.assertNotContains(response, reverse('admin_module', args=['media']))
        self.assertNotContains(response, 'Message admin')

    def test_admin_media_upload_is_published_automatically(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)

        response = self.client.post(reverse('admin_module_add', args=['media']), {
            'title': 'Admin uploaded video',
            'media_type': 'video',
            'status': 'pending',
            'file': SimpleUploadedFile('admin-video.mp4', b'video bytes', content_type='video/mp4'),
        })

        self.assertRedirects(response, reverse('admin_module', args=['media']))
        asset = MediaAsset.objects.get(title='Admin uploaded video')
        self.assertEqual(asset.status, 'approved')
        self.assertEqual(asset.uploaded_by, self.user)
        self.assertContains(self.client.get(reverse('home')), 'Admin uploaded video')

    def test_student_can_submit_dashboard_request_and_open_payment_page(self):
        UserProfile.objects.filter(user=self.user).update(role='student')
        self.client.force_login(self.user)

        response = self.client.post(reverse('student_dashboard'), {
            'action': 'submit_request',
            'title': 'Website redesign',
            'summary': 'Need a modern platform.',
            'details': 'I need a full website redesign and admin dashboard.',
        })

        self.assertRedirects(response, f"{reverse('user_dashboard')}#user-requests")
        self.assertTrue(ProjectProposal.objects.filter(user=self.user, title='Website redesign').exists())

        response = self.client.get(reverse('pay_for_project', args=[self.project.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Continue with selected payment method')

        response = self.client.post(reverse('pay_for_project', args=[self.project.pk]))
        self.assertRedirects(response, reverse('project_detail', args=[self.project.pk]))
        payment = Payment.objects.get(user=self.user, project=self.project)
        self.assertEqual(payment.status, 'pending')

    def test_upload_validation_rejects_unsafe_extension(self):
        with self.assertRaises(ValidationError):
            validate_portal_upload(SimpleUploadedFile('payload.exe', b'not allowed'))

    def test_upload_validation_rejects_spoofed_image_extensions(self):
        with self.assertRaises(ValidationError):
            validate_portal_upload(SimpleUploadedFile('payload.png', b'<html>not an image</html>'))

        png = BytesIO()
        Image.new('RGB', (2, 2)).save(png, format='PNG')
        with self.assertRaises(ValidationError):
            validate_portal_upload(SimpleUploadedFile('wrong-format.jpg', png.getvalue()))


@override_settings(
    MPESA_ENVIRONMENT='sandbox',
    MPESA_CONSUMER_KEY='test-consumer-key',
    MPESA_CONSUMER_SECRET='test-consumer-secret',
    MPESA_SHORTCODE='174379',
    MPESA_PASSKEY='test-passkey',
    MPESA_CALLBACK_BASE_URL='https://payments.example.test',
    MPESA_CALLBACK_TOKEN='a' * 40,
)
class DarajaPaymentTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='daraja_user',
            email='daraja@example.test',
            password='strong-password-123',
        )
        UserProfile.objects.create(
            user=self.user,
            role='client',
            phone_number='+254700123456',
        )
        self.project = Project.objects.create(
            title='Daraja deliverable',
            summary='A protected project.',
            price=100,
            download_file=SimpleUploadedFile('daraja.txt', b'private deliverable'),
            download_ready=True,
        )
        self.addCleanup(self.project.download_file.storage.delete, self.project.download_file.name)

    def _callback(self, *, amount=100, receipt='QAB123456', phone=254700123456):
        return {
            'Body': {
                'stkCallback': {
                    'MerchantRequestID': 'merchant-request-1',
                    'CheckoutRequestID': 'checkout-request-1',
                    'ResultCode': 0,
                    'ResultDesc': 'The service request is processed successfully',
                    'CallbackMetadata': {
                        'Item': [
                            {'Name': 'Amount', 'Value': amount},
                            {'Name': 'MpesaReceiptNumber', 'Value': receipt},
                            {'Name': 'PhoneNumber', 'Value': phone},
                        ],
                    },
                },
            },
        }

    def _pending_payment(self):
        return Payment.objects.create(
            user=self.user,
            project=self.project,
            amount=self.project.price,
            status='pending',
            checkout_request_id='checkout-request-1',
            merchant_request_id='merchant-request-1',
            mpesa_phone_number='254700123456',
            mpesa_request_started_at=timezone.now(),
        )

    def test_customer_can_start_stk_checkout_without_marking_payment_paid(self):
        self.client.force_login(self.user)
        with (
            patch('portal.payment.daraja._access_token', return_value='access-token'),
            patch(
                'portal.payment.daraja._request_json',
                return_value={
                    'ResponseCode': '0',
                    'CheckoutRequestID': 'checkout-request-1',
                    'MerchantRequestID': 'merchant-request-1',
                    'CustomerMessage': 'Enter your PIN.',
                },
            ) as request_json,
        ):
            response = self.client.post(
                reverse('pay_for_project', args=[self.project.pk]),
                {
                    'payment_method': 'mpesa',
                    'mpesa_phone_number': '0700123456',
                    'code_delivery_channel': 'email',
                },
            )

        self.assertRedirects(response, reverse('pay_for_project', args=[self.project.pk]))
        payment = Payment.objects.get(user=self.user, project=self.project)
        self.assertEqual(payment.status, 'pending')
        self.assertEqual(payment.mpesa_phone_number, '254700123456')
        self.assertEqual(payment.checkout_request_id, 'checkout-request-1')
        self.assertEqual(payment.access_code, '')
        self.assertFalse(AccessCode.objects.filter(payment=payment).exists())
        self.assertEqual(
            request_json.call_args.args[0],
            '/mpesa/stkpush/v1/processrequest',
        )
        self.assertEqual(request_json.call_args.kwargs['payload']['Amount'], 100)
        self.assertEqual(
            request_json.call_args.kwargs['payload']['CallBackURL'],
            f'https://payments.example.test{reverse("mpesa_callback", kwargs={"token": "a" * 40})}',
        )

    def test_callback_is_reconciled_and_duplicate_receipt_is_idempotent(self):
        payment = self._pending_payment()
        callback_url = reverse('mpesa_callback', kwargs={'token': 'a' * 40})
        with patch('portal.payment.backend.views.query_stk_push', return_value={'ResultCode': '0'}) as query:
            response = self.client.post(
                callback_url,
                data=json.dumps(self._callback()),
                content_type='application/json',
            )
            duplicate_response = self.client.post(
                callback_url,
                data=json.dumps(self._callback()),
                content_type='application/json',
            )

        payment.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(duplicate_response.status_code, 200)
        self.assertEqual(payment.status, 'paid')
        self.assertEqual(payment.mpesa_receipt_number, 'QAB123456')
        self.assertTrue(payment.access_code)
        self.assertEqual(query.call_count, 1)
        self.assertEqual(
            Notification.objects.filter(user=self.user, title='M-Pesa payment verified').count(),
            1,
        )
        self.assertFalse(
            Notification.objects.filter(
                user=self.user,
                body__contains=payment.access_code,
            ).exists(),
        )

    def test_callback_amount_mismatch_does_not_unlock_downloads(self):
        payment = self._pending_payment()
        with patch('portal.payment.backend.views.query_stk_push', return_value={'ResultCode': '0'}):
            response = self.client.post(
                reverse('mpesa_callback', kwargs={'token': 'a' * 40}),
                data=json.dumps(self._callback(amount=99)),
                content_type='application/json',
            )

        payment.refresh_from_db()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(payment.status, 'pending')
        self.assertEqual(payment.access_code, '')
        self.assertFalse(AccessCode.objects.filter(payment=payment).exists())

    def test_provider_confirmed_failed_checkout_does_not_issue_access(self):
        payment = self._pending_payment()
        callback = self._callback()
        callback['Body']['stkCallback']['ResultCode'] = 1032
        callback['Body']['stkCallback']['ResultDesc'] = 'Request cancelled by user.'
        callback['Body']['stkCallback'].pop('CallbackMetadata')
        with patch(
            'portal.payment.backend.views.query_stk_push',
            return_value={'ResultCode': '1032'},
        ):
            response = self.client.post(
                reverse('mpesa_callback', kwargs={'token': 'a' * 40}),
                data=json.dumps(callback),
                content_type='application/json',
            )

        payment.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payment.status, 'failed')
        self.assertEqual(payment.result_code, 1032)
        self.assertEqual(payment.access_code, '')
        self.assertFalse(AccessCode.objects.filter(payment=payment).exists())

    def test_callback_requires_the_configured_secret_path(self):
        self._pending_payment()
        response = self.client.post(
            reverse('mpesa_callback', kwargs={'token': 'wrong-token'}),
            data=json.dumps(self._callback()),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 404)


class CampaignWorkflowTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user(
            username='campaign_owner',
            email='campaign-owner@example.test',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=self.owner, role='advertiser')
        self.campaign = AdvertisementCampaign.objects.create(
            owner=self.owner,
            name='Public launch campaign',
            platforms=['facebook', 'whatsapp'],
            commission_rate=Decimal('10.00'),
            minimum_purchase=Decimal('100.00'),
            status='active',
        )

    def test_campaign_link_counts_unique_visits_and_attributes_registration(self):
        campaign_url = reverse('campaign_redirect', args=[self.campaign.code])
        response = self.client.get(campaign_url)
        self.assertRedirects(response, reverse('home'))
        self.client.get(campaign_url)
        self.assertEqual(CampaignVisit.objects.filter(campaign=self.campaign).count(), 1)
        self.assertEqual(self.client.session['campaign_code'], self.campaign.code)

        with override_settings(
            TWILIO_ACCOUNT_SID='ACtest',
            TWILIO_AUTH_TOKEN='test-token',
            TWILIO_MESSAGING_SERVICE_SID='MGtest',
            TWILIO_FROM_NUMBER='',
        ):
            with patch('portal.registration_otp._send_twilio_sms'):
                response = self.client.post(reverse('register'), {
                    'first_name': 'Campaign',
                    'last_name': 'Member',
                    'username': 'campaignmember',
                    'email': 'campaign-member@example.com',
                    'country_code': 'KE',
                    'phone_number': '0700000003',
                    'password1': 'strong-password-123',
                    'password2': 'strong-password-123',
                    'role': 'student',
                }, REMOTE_ADDR='192.0.2.12')
        self.assertRedirects(response, reverse('registration_phone_verification'))
        registered_user = get_user_model().objects.get(username='campaignmember')
        attribution = CampaignAttribution.objects.get(user=registered_user)
        self.assertEqual(attribution.campaign, self.campaign)

    def test_owner_can_submit_public_post_evidence_and_admin_review_is_audited(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse('campaign_dashboard'))
        self.assertRedirects(response, f"{reverse('user_dashboard')}#campaigns")
        response = self.client.get(reverse('user_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.campaign.code)
        self.assertContains(response, 'Private messages are not treated as verifiable public posts')
        self.assertContains(
            response,
            'href="#user-commissions"',
        )

        response = self.client.post(reverse('campaign_dashboard'), {
            'action': 'submit_campaign_proof',
            'campaign_id': self.campaign.pk,
            'platform': 'facebook',
            'post_url': 'https://www.facebook.com/example/posts/12345',
            'evidence_notes': 'Public campaign link included.',
        })
        self.assertRedirects(response, f"{reverse('user_dashboard')}#campaigns")
        proof = CampaignProofSubmission.objects.get(campaign=self.campaign)
        self.assertEqual(proof.status, 'pending')

        admin = get_user_model().objects.create_user(
            username='campaign_admin',
            password='strong-password-123',
            is_staff=True,
        )
        UserProfile.objects.create(user=admin, role='super_admin')
        self.client.force_login(admin)
        response = self.client.post(
            reverse('admin_module_edit', args=['campaign-proofs', proof.pk]),
            {
                'campaign': self.campaign.pk,
                'platform': 'facebook',
                'post_url': proof.post_url,
                'evidence_notes': proof.evidence_notes,
                'status': 'verified',
                'review_note': 'Public post checked.',
            },
        )
        self.assertEqual(response.status_code, 302)
        proof.refresh_from_db()
        self.assertEqual(proof.status, 'verified')
        self.assertEqual(proof.reviewed_by, admin)
        self.assertIsNotNone(proof.reviewed_at)
        self.assertTrue(Notification.objects.filter(
            user=self.owner,
            title='Campaign post verification updated',
        ).exists())

    def test_only_verified_public_campaigns_earn_pending_commission(self):
        customer = get_user_model().objects.create_user(
            username='campaign_customer',
            password='strong-password-123',
        )
        CampaignAttribution.objects.create(campaign=self.campaign, user=customer)
        payment = Payment.objects.create(user=customer, amount=Decimal('200.00'), status='paid')

        self.assertIsNone(award_campaign_commission(payment, actor=customer))
        CampaignProofSubmission.objects.create(
            campaign=self.campaign,
            platform='facebook',
            post_url='https://www.facebook.com/example/posts/verified',
            status='verified',
        )
        commission = award_campaign_commission(payment, actor=customer)
        duplicate = award_campaign_commission(payment, actor=customer)

        self.assertEqual(commission, duplicate)
        self.assertEqual(commission.amount, Decimal('20.00'))
        self.assertEqual(commission.status, 'pending')
        self.assertEqual(CampaignCommission.objects.filter(payment=payment).count(), 1)
        self.assertEqual(CommissionWithdrawal.objects.filter(user=self.owner).count(), 0)

    def test_campaign_approval_balance_can_be_withdrawn_once(self):
        customer = get_user_model().objects.create_user(
            username='campaign_paying_customer',
            password='strong-password-123',
        )
        CampaignAttribution.objects.create(campaign=self.campaign, user=customer)
        CampaignProofSubmission.objects.create(
            campaign=self.campaign,
            platform='facebook',
            post_url='https://www.facebook.com/example/posts/approved',
            status='verified',
        )
        payment = Payment.objects.create(user=customer, amount=Decimal('200.00'), status='paid')
        commission = award_campaign_commission(payment, actor=customer)
        commission.status = 'approved'
        commission.save(update_fields=['status'])

        from .referrals import available_commission_balance, create_commission_withdrawal

        self.assertEqual(available_commission_balance(self.owner), Decimal('20.00'))
        withdrawal = create_commission_withdrawal(self.owner, '20.00')
        self.assertEqual(withdrawal.amount, Decimal('20.00'))
        with self.assertRaises(ValidationError):
            create_commission_withdrawal(self.owner, '0.01')


class ReferralCommissionTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.admin = user_model.objects.create_user(
            username='referral_admin',
            password='strong-password-123',
            is_staff=True,
        )
        UserProfile.objects.create(user=self.admin, role='super_admin')
        self.referrer = user_model.objects.create_user(
            username='referral_owner',
            email='referrer@example.com',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=self.referrer, role='student')
        self.referred = user_model.objects.create_user(
            username='referred_customer',
            email='referred@example.com',
            password='strong-password-123',
        )
        UserProfile.objects.create(user=self.referred, role='client')
        self.referral_link = ReferralLink.objects.create(owner=self.referrer)
        self.project = Project.objects.create(
            title='Referral commission project',
            summary='Project used to verify referral commission accounting.',
            price=200,
        )
        self.payment = Payment.objects.create(
            user=self.referred,
            project=self.project,
            reference='LSDT-REFERRAL-PAY-01',
            amount='200.00',
        )

    def test_referral_redirect_counts_one_unique_visit_and_attributes_registration(self):
        referral_url = reverse('referral_redirect', args=[self.referral_link.code])
        response = self.client.get(referral_url)
        self.assertRedirects(response, reverse('register'))
        self.client.get(referral_url)
        self.assertEqual(ReferralClick.objects.filter(referral_link=self.referral_link).count(), 1)
        self.assertEqual(self.client.session['referral_code'], self.referral_link.code)

        with override_settings(
            TWILIO_ACCOUNT_SID='ACtest',
            TWILIO_AUTH_TOKEN='test-token',
            TWILIO_MESSAGING_SERVICE_SID='MGtest',
            TWILIO_FROM_NUMBER='',
        ):
            with patch('portal.registration_otp._send_twilio_sms'):
                with patch('portal.registration_otp.secrets.randbelow', return_value=1234):
                    response = self.client.post(reverse('register'), {
                        'first_name': 'Referred',
                        'last_name': 'Member',
                        'username': 'referredmember',
                        'email': 'member@example.com',
                        'country_code': 'KE',
                        'phone_number': '0700000002',
                        'password1': 'strong-password-123',
                        'password2': 'strong-password-123',
                        'role': 'student',
                    }, REMOTE_ADDR='192.0.2.13')

        self.assertRedirects(response, reverse('registration_phone_verification'))
        response = self.client.post(
            reverse('registration_phone_verification'),
            {'code': '1234'},
            REMOTE_ADDR='192.0.2.13',
        )
        self.assertContains(response, 'Waiting for approval')
        registered_user = get_user_model().objects.get(username='referredmember')
        attribution = ReferralAttribution.objects.get(referred_user=registered_user)
        self.assertEqual(attribution.referral_link, self.referral_link)
        self.assertTrue(Notification.objects.filter(user=self.referrer, title='New referral registration').exists())

    def test_only_verified_payment_earns_commission_and_withdrawal_needs_manual_payout_reference(self):
        ReferralAttribution.objects.create(
            referral_link=self.referral_link,
            referred_user=self.referred,
        )
        self.client.force_login(self.admin)
        payment_form = {
            'user': self.referred.pk,
            'project': self.project.pk,
            'reference': self.payment.reference,
            'amount': '200.00',
            'status': 'pending',
            'access_code': '',
            'code_delivery_channel': 'email',
            'code_delivery_target': '',
        }
        response = self.client.post(
            reverse('admin_module_edit', args=['payments', self.payment.pk]),
            payment_form,
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(ReferralCommission.objects.filter(payment=self.payment).exists())

        payment_form['status'] = 'paid'
        self.client.post(
            reverse('admin_module_edit', args=['payments', self.payment.pk]),
            payment_form,
        )
        commission = ReferralCommission.objects.get(payment=self.payment)
        self.assertEqual(commission.amount, Decimal('10.00'))
        self.assertEqual(commission.status, 'earned')
        self.client.post(
            reverse('admin_module_edit', args=['payments', self.payment.pk]),
            payment_form,
        )
        self.assertEqual(ReferralCommission.objects.filter(payment=self.payment).count(), 1)

        self.client.force_login(self.referrer)
        dashboard_response = self.client.get(reverse('user_dashboard'))
        self.assertContains(dashboard_response, self.referral_link.code)
        self.assertContains(dashboard_response, 'id="user-commissions"')
        self.assertContains(dashboard_response, 'href="#user-commissions"')
        self.assertContains(dashboard_response, 'KES 10.00')
        self.assertRedirects(
            self.client.get(reverse('commission_dashboard')),
            f"{reverse('user_dashboard')}#user-commissions",
        )
        response = self.client.post(reverse('user_dashboard'), {
            'action': 'withdraw_commission',
            'amount': '11.00',
        })
        self.assertRedirects(
            response,
            f"{reverse('user_dashboard')}#user-commissions",
        )
        self.assertFalse(CommissionWithdrawal.objects.filter(user=self.referrer).exists())
        self.assertRedirects(
            self.client.post(reverse('commission_dashboard'), {'amount': '11.00'}),
            f"{reverse('user_dashboard')}#user-commissions",
        )
        response = self.client.post(reverse('user_dashboard'), {
            'action': 'withdraw_commission',
            'amount': '10.00',
        })
        self.assertRedirects(
            response,
            f"{reverse('user_dashboard')}#user-commissions",
        )
        withdrawal = CommissionWithdrawal.objects.get(user=self.referrer)

        self.client.force_login(self.admin)
        admin_url = reverse('admin_module', args=['withdrawals'])
        self.client.post(admin_url, {
            'withdrawal_id': withdrawal.pk,
            'decision': 'approved',
            'review_note': 'Approved for payout.',
        })
        withdrawal.refresh_from_db()
        self.assertEqual(withdrawal.status, 'approved')
        self.client.post(admin_url, {
            'withdrawal_id': withdrawal.pk,
            'decision': 'paid',
            'review_note': '',
            'payout_reference': '',
        })
        withdrawal.refresh_from_db()
        self.assertEqual(withdrawal.status, 'approved')
        self.client.post(admin_url, {
            'withdrawal_id': withdrawal.pk,
            'decision': 'paid',
            'review_note': '',
            'payout_reference': 'MANUAL-PAYOUT-001',
        })
        withdrawal.refresh_from_db()
        self.assertEqual(withdrawal.status, 'paid')
        self.assertEqual(withdrawal.payout_reference, 'MANUAL-PAYOUT-001')

        payment_form['status'] = 'failed'
        self.client.post(
            reverse('admin_module_edit', args=['payments', self.payment.pk]),
            payment_form,
        )
        commission.refresh_from_db()
        self.assertEqual(commission.status, 'reversed')


class WorkMarketplaceTests(TestCase):
    def create_account(self, username, role):
        user = get_user_model().objects.create_user(
            username=username,
            password='strong-password-123',
        )
        UserProfile.objects.create(user=user, role=role, is_approved=True)
        return user

    def test_user_workspace_renders_for_non_admin_roles(self):
        user = self.create_account('user_workspace_user', 'student')
        self.client.force_login(user)

        response = self.client.get(reverse('user_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Your dashboard')
        self.assertContains(response, 'Files &amp; document access')
        self.assertContains(response, 'Complaints &amp; support')
        self.assertContains(response, 'Workspace settings')
        self.assertTrue(UserWorkspace.objects.filter(user=user).exists())

    def test_cybersecurity_dashboard_includes_defensive_career_workspace(self):
        user = self.create_account('cyber_workspace_user', 'cybersecurity')
        self.client.force_login(user)

        response = self.client.get(reverse('user_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Cyber Online workspace')
        self.assertContains(response, 'Secure configuration')
        self.assertContains(response, 'authorized learning environments')
        self.assertContains(response, 'id="portfolio"')
        self.assertContains(response, 'id="job-board"')
        self.assertTrue(response.context['can_apply_for_work'])

    def test_cybersecurity_user_can_apply_to_approved_opportunities(self):
        user = self.create_account('cyber_applicant', 'cybersecurity')
        employer_user = self.create_account('cyber_employer', 'client')
        employer = EmployerProfile.objects.create(
            user=employer_user,
            company_name='Security employer',
        )
        category = Category.objects.create(name='Cybersecurity')
        job = Job.objects.create(
            title='Defensive security analyst',
            employer=employer,
            category=category,
            description='Support defensive security operations.',
            status='approved',
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse('apply_for_job', args=[job.pk]),
            {'cover_note': 'I am interested in this defensive security role.'},
        )

        self.assertRedirects(response, f"{reverse('user_dashboard')}#job-board")
        self.assertTrue(JobApplication.objects.filter(job=job, applicant=user).exists())

    def test_cybersecurity_user_portfolio_upload_is_private_and_account_scoped(self):
        user = self.create_account('cyber_portfolio_owner', 'cybersecurity')
        other_user = self.create_account('other_cyber_portfolio_user', 'cybersecurity')
        self.client.force_login(user)

        response = self.client.post(
            reverse('work_dashboard'),
            {
                'action': 'add_portfolio_item',
                'title': 'Defensive security sample',
                'description': 'A sanitized, authorized project summary.',
                'file': SimpleUploadedFile('security-sample.pdf', b'private example'),
            },
        )

        self.assertRedirects(response, f"{reverse('user_dashboard')}#portfolio")
        item = PortfolioItem.objects.get(profile__user=user, title='Defensive security sample')
        self.addCleanup(item.file.storage.delete, item.file.name)
        self.assertIn(f'workspaces/{user.pk}/portfolio/', item.file.name)

        self.client.force_login(other_user)
        response = self.client.get(reverse('portfolio_download', args=[item.pk]))
        self.assertEqual(response.status_code, 404)

    def test_user_workspace_shows_safe_progress_and_scoped_project_comments(self):
        user = self.create_account('progress_workspace_user', 'student')
        other_user = self.create_account('other_progress_user', 'student')
        proposal = ProjectProposal.objects.create(
            user=user,
            title='Scoped project request',
            status='in_progress',
        )
        ProjectProgress.objects.create(
            proposal=proposal,
            title='Work started',
            summary='Internal-only administrator note.',
            status='in_progress',
        )
        ProjectComment.objects.create(
            proposal=proposal,
            user=user,
            message='Existing customer message.',
        )
        self.client.force_login(user)

        response = self.client.get(reverse('user_dashboard'))
        self.assertContains(response, 'Work started')
        self.assertContains(response, 'Existing customer message.')
        self.assertNotContains(response, 'Internal-only administrator note.')

        response = self.client.post(
            reverse('submit_project_comment', args=[proposal.pk]),
            {
                'dashboard_source': 'user_workspace',
                'message': 'Please share the next update.',
            },
        )
        self.assertRedirects(response, f"{reverse('user_dashboard')}#user-requests")
        self.assertTrue(ProjectComment.objects.filter(
            proposal=proposal,
            user=user,
            message='Please share the next update.',
        ).exists())
        self.assertTrue(Notification.objects.filter(
            title='New project request message',
            audience='admin',
        ).exists())

        self.client.force_login(other_user)
        self.client.post(
            reverse('submit_project_comment', args=[proposal.pk]),
            {'message': 'Unauthorized comment.'},
        )
        self.assertFalse(ProjectComment.objects.filter(message='Unauthorized comment.').exists())

    def test_user_workspace_updates_and_support_ticket(self):
        user = self.create_account('user_action_user', 'freelancer')
        self.client.force_login(user)

        response = self.client.post(reverse('user_dashboard'), {
            'action': 'update_workspace',
            'headline': 'Freelance systems developer',
            'summary': 'Building practical tools.',
            'website': 'https://example.com',
            'availability': 'limited',
            'notification_preference': 'email',
        })
        self.assertRedirects(response, f"{reverse('user_dashboard')}#user-settings")

        workspace = UserWorkspace.objects.get(user=user)
        self.assertEqual(workspace.headline, 'Freelance systems developer')
        self.assertEqual(workspace.availability, 'limited')

        response = self.client.post(reverse('user_dashboard'), {
            'action': 'submit_support',
            'category': 'complaint',
            'subject': 'Payment access issue',
            'description': 'Please review my payment status.',
            'priority': 'high',
        })
        self.assertRedirects(response, f"{reverse('user_dashboard')}#user-support")
        ticket = SupportTicket.objects.get(user=user, subject='Payment access issue')
        self.assertEqual(ticket.category, 'complaint')
        self.assertEqual(ticket.priority, 'high')

    def test_user_workspace_rejects_admin_role(self):
        admin = self.create_account('user_admin_rejected', 'super_admin')
        self.client.force_login(admin)

        response = self.client.get(reverse('user_dashboard'))

        self.assertRedirects(response, reverse('dashboard'), fetch_redirect_response=False)

    def test_worker_can_save_areas_and_only_sees_own_profile(self):
        first = self.create_account('worker_one', 'freelancer')
        second = self.create_account('worker_two', 'employment')
        category = Category.objects.create(name='Web Development')
        WorkProfile.objects.create(user=first, headline='Private first profile')

        self.client.force_login(second)
        response = self.client.post(reverse('work_dashboard'), {
            'action': 'save_work_profile',
            'headline': 'Junior web developer',
            'bio': 'Building small business websites.',
            'categories': [str(category.pk)],
        })

        self.assertRedirects(response, f"{reverse('user_dashboard')}#work-profile")
        profile = WorkProfile.objects.get(user=second)
        self.assertEqual(profile.headline, 'Junior web developer')
        self.assertEqual(list(profile.categories.all()), [category])

        response = self.client.get(reverse('user_dashboard'))
        self.assertEqual(response.context['selected_area_count'], 1)
        self.assertEqual(response.context['portfolio_count'], 0)
        self.assertEqual(response.context['profile_setup_count'], 3)
        self.assertNotContains(response, 'Private first profile')

    def test_worker_dashboard_connects_profile_portfolio_and_applications(self):
        worker = self.create_account('worker_dashboard_links', 'freelancer')
        self.client.force_login(worker)

        response = self.client.get(reverse('user_dashboard'))

        self.assertEqual(response.context['profile_setup_count'], 0)
        self.assertContains(response, 'My work profile')
        self.assertContains(response, f'href="#work-profile"')
        self.assertContains(response, f'href="#portfolio"')
        self.assertContains(response, f'href="#applications"')
        self.assertNotContains(response, 'id="project-payments"')
        self.assertContains(response, 'Payments &amp; downloads')
        self.assertContains(response, 'name="description"')
        self.assertNotContains(response, 'Quick start')
        self.assertNotContains(response, 'How to use this section')

    def test_employment_dashboard_scopes_private_files_and_payment_history(self):
        employment = self.create_account('employment_private_records', 'employment')
        other_user = self.create_account('employment_other_records', 'employment')
        own_document = WorkDocument.objects.create(
            owner=employment,
            title='My private deliverable',
            file=SimpleUploadedFile('my-deliverable.txt', b'private contents'),
            progress_status='completed',
        )
        other_document = WorkDocument.objects.create(
            owner=other_user,
            title='Another account deliverable',
            file=SimpleUploadedFile('other-deliverable.txt', b'other contents'),
        )
        self.addCleanup(own_document.file.storage.delete, own_document.file.name)
        self.addCleanup(other_document.file.storage.delete, other_document.file.name)
        own_project = Project.objects.create(title='My payment project', summary='My project.')
        other_project = Project.objects.create(title='Other payment project', summary='Another project.')
        own_payment = Payment.objects.create(user=employment, project=own_project, amount='25.00')
        Payment.objects.create(user=other_user, project=other_project, amount='50.00')
        self.client.force_login(employment)

        response = self.client.get(reverse('employment_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['work_documents']), [own_document])
        self.assertEqual(response.context['payments'], [own_payment])
        self.assertContains(response, 'My private deliverable')
        self.assertNotContains(response, 'Another account deliverable')
        self.assertContains(response, reverse('work_document_view', args=[own_document.pk]))
        self.assertContains(response, reverse('download_work_document', args=[own_document.pk]))
        self.assertContains(response, 'Payment history')
        self.assertNotContains(response, 'Other payment project')

    def test_employment_project_actions_wait_until_deliverable_is_ready(self):
        employment = self.create_account('employment_project_not_ready', 'employment')
        project = Project.objects.create(
            title='Not-ready paid project',
            summary='The administrator has not marked this deliverable ready.',
            download_file=SimpleUploadedFile('not-ready.txt', b'not ready'),
            download_ready=False,
        )
        self.addCleanup(project.download_file.storage.delete, project.download_file.name)
        Payment.objects.create(user=employment, project=project, amount='25.00')
        self.client.force_login(employment)

        response = self.client.get(reverse('employment_dashboard'))

        self.assertContains(response, 'Project access and payment actions unlock when an administrator marks the deliverable ready.')
        self.assertNotContains(response, reverse('pay_for_project', args=[project.pk]))
        self.assertNotContains(response, reverse('download_project', args=[project.pk]))

    def test_employment_service_request_returns_to_dashboard(self):
        employment = self.create_account('employment_service_request', 'employment')
        category = Category.objects.create(name='Dashboard Service Area')
        service = Service.objects.create(category=category, title='Dashboard-only service')
        self.client.force_login(employment)

        dashboard_response = self.client.get(reverse('employment_dashboard'))
        self.assertContains(dashboard_response, 'Browse services without leaving your dashboard')
        self.assertContains(dashboard_response, 'data-work-services-open')

        response = self.client.post(reverse('submit_project_proposal'), {
            'dashboard_source': 'employment',
            'require_message': '1',
            'services': [str(service.pk)],
            'details': 'Please help with a dashboard service request.',
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, f"{reverse('user_dashboard')}#user-requests")
        proposal = ProjectProposal.objects.get(user=employment)
        self.assertEqual(proposal.title, service.title)
        self.assertEqual(list(proposal.services.all()), [service])
        self.assertEqual(proposal.details, 'Please help with a dashboard service request.')

    def test_dashboard_advertisements_are_role_targeted_and_dismissible(self):
        employment = self.create_account('employment_ad_target', 'employment')
        student = self.create_account('student_ad_target', 'student')
        employment_ad = DashboardAdvertisement.objects.create(
            title='Employment-only dashboard notice',
            body='This notice is for employment users.',
            audience_roles=['employment'],
            is_published=True,
        )
        DashboardAdvertisement.objects.create(
            title='Student-only dashboard notice',
            body='This notice is for students.',
            audience_roles=['student'],
            is_published=True,
        )
        self.client.force_login(employment)

        response = self.client.get(reverse('employment_dashboard'))
        self.assertContains(response, 'Employment-only dashboard notice')
        self.assertNotContains(response, 'Student-only dashboard notice')

        dismiss_response = self.client.post(
            reverse('dismiss_dashboard_advertisement', args=[employment_ad.pk]),
        )
        self.assertRedirects(dismiss_response, f"{reverse('user_dashboard')}#user-overview")
        self.assertTrue(DashboardAdvertisementDismissal.objects.filter(
            advertisement=employment_ad,
            user=employment,
        ).exists())
        self.assertNotContains(self.client.get(reverse('employment_dashboard')), 'Employment-only dashboard notice')

        self.client.force_login(student)
        self.assertNotContains(
            self.client.get(reverse('work_dashboard'), follow=True),
            'Employment-only dashboard notice',
        )
        self.assertEqual(
            self.client.post(
                reverse('dismiss_dashboard_advertisement', args=[employment_ad.pk]),
            ).status_code,
            404,
        )

    def test_admin_can_create_role_targeted_dashboard_advertisement(self):
        admin = get_user_model().objects.create_user(
            username='dashboard_ad_admin',
            password='strong-password-123',
            is_staff=True,
        )
        UserProfile.objects.create(user=admin, role='super_admin')
        self.client.force_login(admin)

        form_response = self.client.get(reverse('admin_module_add', args=['dashboard-ads']))
        self.assertEqual(
            list(form_response.context['form'].fields['audience_roles'].choices),
            [('employment', 'Job / Employment')],
        )

        response = self.client.post(reverse('admin_module_add', args=['dashboard-ads']), {
            'title': 'Targeted dashboard notice',
            'body': 'A message for employment accounts.',
            'audience_roles': ['employment'],
            'button_label': '',
            'button_url': '',
            'starts_at': '',
            'ends_at': '',
            'is_published': 'on',
        })

        self.assertRedirects(response, reverse('admin_module', args=['dashboard-ads']))
        advertisement = DashboardAdvertisement.objects.get(title='Targeted dashboard notice')
        self.assertEqual(advertisement.audience_roles, ['employment'])
        self.assertTrue(advertisement.is_published)

    def test_client_job_dashboard_sections_render_without_guidance_panels(self):
        client = self.create_account('client_dashboard_guide', 'client')
        self.client.force_login(client)

        response = self.client.get(reverse('client_job_dashboard'))

        self.assertRedirects(response, f"{reverse('user_dashboard')}#hiring")
        response = self.client.get(reverse('user_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="hiring"')
        for section in ('organization-profile', 'post-opportunity', 'my-opportunities', 'applicants'):
            self.assertContains(response, f'id="{section}"')

    def test_work_board_renders_without_guidance_panel(self):
        worker = self.create_account('worker_board_guide', 'freelancer')
        self.client.force_login(worker)

        response = self.client.get(reverse('work_board'))

        self.assertRedirects(response, f"{reverse('user_dashboard')}#job-board")
        response = self.client.get(reverse('user_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'aria-label="Dashboard navigation"')
        self.assertContains(response, 'Browse opportunities')
        self.assertContains(response, 'id="job-board"')
        self.assertNotContains(response, 'Quick start')

    def test_worker_portfolio_files_are_private_and_account_scoped(self):
        owner = self.create_account('portfolio_owner', 'freelancer')
        other = self.create_account('portfolio_other', 'freelancer')
        profile = WorkProfile.objects.create(user=owner)
        item = PortfolioItem.objects.create(
            profile=profile,
            title='Private sample',
            file=SimpleUploadedFile('sample.pdf', b'private example'),
        )
        self.addCleanup(item.file.storage.delete, item.file.name)

        self.client.force_login(owner)
        owner_response = self.client.get(reverse('portfolio_download', args=[item.pk]))
        self.assertEqual(owner_response.status_code, 200)
        owner_response.close()

        self.client.force_login(other)
        other_response = self.client.get(reverse('portfolio_download', args=[item.pk]))
        self.assertEqual(other_response.status_code, 404)
        self.assertIn(f'workspaces/{owner.pk}/portfolio/', item.file.name)

    def test_worker_can_upload_portfolio_file_through_dashboard(self):
        worker = self.create_account('portfolio_uploader', 'freelancer')
        self.client.force_login(worker)

        response = self.client.post(
            reverse('work_dashboard'),
            {
                'action': 'add_portfolio_item',
                'title': 'Uploaded portfolio item',
                'description': 'My own work sample.',
                'file': SimpleUploadedFile('portfolio.pdf', b'portfolio bytes'),
            },
        )

        self.assertRedirects(response, f"{reverse('user_dashboard')}#portfolio")
        item = PortfolioItem.objects.get(profile__user=worker, title='Uploaded portfolio item')
        self.addCleanup(item.file.storage.delete, item.file.name)
        self.assertTrue(item.file.storage.exists(item.file.name))
        download_response = self.client.get(reverse('portfolio_download', args=[item.pk]))
        self.assertEqual(b''.join(download_response.streaming_content), b'portfolio bytes')
        download_response.close()


    def test_work_board_filters_by_field_and_prevents_duplicate_applications(self):
        worker = self.create_account('job_applicant', 'freelancer')
        employer_user = self.create_account('job_employer', 'client')
        employer = EmployerProfile.objects.create(
            user=employer_user,
            company_name='Example Studio',
            is_approved=True,
        )
        matching_category = Category.objects.create(name='Web Development')
        other_category = Category.objects.create(name='Networking')
        WorkProfile.objects.create(user=worker).categories.add(matching_category)
        matching_job = Job.objects.create(
            title='Junior web project',
            employer=employer,
            category=matching_category,
            description='Build a small website.',
            status='approved',
        )
        Job.objects.create(
            title='Network support project',
            employer=employer,
            category=other_category,
            description='Support a local network.',
            status='approved',
        )

        self.client.force_login(worker)
        board_response = self.client.get(reverse('work_board'), follow=True)
        self.assertContains(board_response, 'Junior web project')
        self.assertNotContains(board_response, 'Network support project')

        apply_url = reverse('apply_for_job', args=[matching_job.pk])
        first_response = self.client.post(apply_url, {'cover_note': 'I have a relevant portfolio.'})
        self.assertRedirects(first_response, f"{reverse('user_dashboard')}#job-board")
        self.client.post(apply_url, {'cover_note': 'Duplicate application.'})
        self.assertEqual(JobApplication.objects.filter(job=matching_job, applicant=worker).count(), 1)

    def test_client_job_posts_are_account_owned_and_wait_for_review(self):
        client_user = self.create_account('job_client', 'client')
        category = Category.objects.create(name='Data Analysis')
        self.client.force_login(client_user)

        response = self.client.post(reverse('client_job_dashboard'), {
            'action': 'post_job',
            'title': 'Build a reporting dashboard',
            'category': str(category.pk),
            'description': 'Create a simple reporting dashboard.',
            'skills': 'Python, SQL',
            'location': 'Remote',
            'workplace': 'remote',
            'deadline': '',
        })

        self.assertRedirects(response, f"{reverse('user_dashboard')}#my-opportunities")
        job = Job.objects.get(title='Build a reporting dashboard')
        self.assertEqual(job.status, 'pending')
        self.assertEqual(job.employer.user, client_user)
        self.assertContains(
            self.client.get(reverse('client_job_dashboard'), follow=True),
            job.title,
        )


class SuperAdminCommandTests(TestCase):
    def test_super_admin_command_rejects_weak_password_before_creating_account(self):
        with patch('portal.management.commands.create_super_admin.getpass.getpass', side_effect=['short', 'short']):
            with self.assertRaises(CommandError):
                call_command(
                    'create_super_admin',
                    username='new_owner',
                    email='owner@example.com',
                )

        self.assertFalse(get_user_model().objects.filter(username='new_owner').exists())

    def test_super_admin_command_creates_account_with_hidden_validated_password(self):
        password = 'SuperAdminPassphrase-9321-Harbor'
        with patch('portal.management.commands.create_super_admin.getpass.getpass', side_effect=[password, password]):
            call_command(
                'create_super_admin',
                username='new_owner',
                email='owner@example.com',
            )

        user = get_user_model().objects.get(username='new_owner')
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.check_password(password))
        self.assertEqual(user.profile.role, 'super_admin')
        self.assertTrue(user.profile.is_approved)