from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404
from django.utils import timezone
from django.shortcuts import redirect, render
from django.urls import reverse

from ...models import (
    Announcement,
    Category,
    DashboardAdvertisement,
    DashboardAdvertisementDismissal,
    AuditLog,
    DocumentDownload,
    DownloadRequest,
    EmployerProfile,
    Job,
    JobApplication,
    UserWorkspace,
    Notification,
    Payment,
    PortfolioItem,
    ProjectProgress,
    ProjectProposal,
    Service,
    SupportReply,
    SupportTicket,
    UserProfile,
    WorkDocument,
    WorkProfile,
    available_contact_channel_choices,
    available_project_deliverables,
)
from ...permissions import is_full_admin
from ...referrals import commission_section_context, create_commission_withdrawal
from ...campaigns import campaign_dashboard_context
from ...documents import direct_download_available
from ...work.forms import EmployerProfileForm, JobPostForm, PortfolioItemForm, WorkProfileForm
from ..cyber.workspace import CYBERSECURITY_FOCUS_AREAS


ADMIN_MEMBER_ROLES = {'super_admin'}
JOB_SEEKER_ROLES = {'freelancer', 'employment', 'student', 'cybersecurity'}
JOB_POSTER_ROLES = {'client', 'advertiser'}


def _profile(request):
    profile, _ = UserProfile.objects.get_or_create(
        user=request.user,
        defaults={'role': 'student'},
    )
    return profile


@login_required
def user_dashboard(request):
    profile = _profile(request)
    if profile.role in ADMIN_MEMBER_ROLES or is_full_admin(request.user):
        return redirect('dashboard')

    workspace, _ = UserWorkspace.objects.get_or_create(user=request.user)
    dashboard_advertisement = None
    now = timezone.now()
    for advertisement in DashboardAdvertisement.objects.filter(
        is_published=True,
    ).filter(
        Q(starts_at__isnull=True) | Q(starts_at__lte=now),
    ).filter(
        Q(ends_at__isnull=True) | Q(ends_at__gt=now),
    ).exclude(
        dismissals__user=request.user,
    ).order_by('-created_at'):
        if advertisement.targets_role(profile.role, now):
            dashboard_advertisement = advertisement
            break

    if request.method == 'POST':
        action = request.POST.get('action', '').strip()

        if action == 'update_workspace':
            headline = request.POST.get('headline', '').strip()[:160]
            summary = request.POST.get('summary', '').strip()
            website = request.POST.get('website', '').strip()
            availability = request.POST.get('availability', 'available').strip()
            notification_preference = request.POST.get(
                'notification_preference',
                'portal',
            ).strip()
            allowed_availability = dict(UserWorkspace.AVAILABILITY_CHOICES)
            allowed_notifications = dict(UserWorkspace.NOTIFICATION_CHOICES)
            if availability not in allowed_availability:
                messages.error(request, 'Choose a valid availability option.')
                return redirect('user_dashboard')
            if notification_preference not in allowed_notifications:
                messages.error(request, 'Choose a valid notification preference.')
                return redirect('user_dashboard')
            workspace.headline = headline
            workspace.summary = summary
            workspace.website = website
            workspace.availability = availability
            workspace.notification_preference = notification_preference
            workspace.save()
            messages.success(request, 'Your user workspace was updated.')
            return redirect(f"{reverse('user_dashboard')}#user-settings")

        if action == 'submit_support':
            subject = request.POST.get('subject', '').strip()
            description = request.POST.get('description', '').strip()
            category = request.POST.get('category', 'general').strip()
            if category not in dict(SupportTicket.CATEGORY_CHOICES):
                messages.error(request, 'Choose a valid support category.')
                return redirect(f"{reverse('user_dashboard')}#user-support")
            if not subject or not description:
                messages.error(request, 'Add both a subject and a description.')
                return redirect(f"{reverse('user_dashboard')}#user-support")
            if len(subject) > 180 or len(description) > 4000:
                messages.error(request, 'The support subject or description is too long.')
                return redirect(f"{reverse('user_dashboard')}#user-support")
            ticket = SupportTicket.objects.create(
                user=request.user,
                subject=subject,
                description=description,
                category=category,
                priority=request.POST.get('priority', 'normal').strip() or 'normal',
                status='open',
            )
            Notification.objects.create(
                title='New user support request',
                body=f'{request.user.username} submitted {ticket.reference}: {ticket.subject}.',
                audience='admin',
            )
            messages.success(request, f'Your support request was submitted as {ticket.reference}.')
            return redirect(f"{reverse('user_dashboard')}#user-support")

        if action == 'reply_support':
            ticket = SupportTicket.objects.filter(
                pk=request.POST.get('ticket_id'),
                user=request.user,
            ).first()
            message = request.POST.get('message', '').strip()
            if ticket is None:
                messages.error(request, 'The support conversation was not found.')
                return redirect(f"{reverse('user_dashboard')}#user-support")
            if ticket.status == 'closed':
                messages.error(request, 'This support ticket is closed.')
                return redirect(f"{reverse('user_dashboard')}#user-support")
            if not message or len(message) > 4000:
                messages.error(request, 'Add a message between 1 and 4000 characters.')
                return redirect(f"{reverse('user_dashboard')}#user-support")
            SupportReply.objects.create(
                ticket=ticket,
                author=request.user,
                message=message,
                is_staff_reply=False,
            )
            Notification.objects.create(
                title='New support reply',
                body=f'{request.user.username} replied to {ticket.reference}: {ticket.subject}.',
                audience='admin',
            )
            messages.success(request, 'Your reply was sent to the administrator.')
            return redirect(f"{reverse('user_dashboard')}#user-support")

        if action == 'submit_request':
            title = request.POST.get('title', '').strip()
            details = request.POST.get('details', '').strip()
            summary = request.POST.get('summary', '').strip()
            selected_ids = list(dict.fromkeys(request.POST.getlist('services')))
            selected_services = list(Service.objects.filter(pk__in=selected_ids))
            if selected_ids and len(selected_services) != len(selected_ids):
                messages.error(request, 'One or more selected services are unavailable.')
                return redirect(f"{reverse('user_dashboard')}#user-requests")
            if not title and len(selected_services) == 1:
                title = selected_services[0].title
            elif not title and len(selected_services) > 1:
                title = 'Multi-service request'
            if not title or not details:
                messages.error(request, 'Enter a request title and describe what you need.')
                return redirect(f"{reverse('user_dashboard')}#user-requests")
            if len(title) > 180 or len(summary) > 260 or len(details) > 20000:
                messages.error(request, 'Check the request field lengths and try again.')
                return redirect(f"{reverse('user_dashboard')}#user-requests")
            available_channels = available_contact_channel_choices(request.user)
            preferred_channel = request.POST.get('preferred_contact_channel', '').strip()
            if not preferred_channel and available_channels:
                preferred_channel = available_channels[0][0]
            if preferred_channel not in dict(available_channels):
                messages.error(request, 'Choose a contact method available for your saved account details.')
                return redirect(f"{reverse('user_dashboard')}#user-requests")
            with transaction.atomic():
                proposal = ProjectProposal.objects.create(
                    user=request.user,
                    title=title,
                    summary=summary,
                    details=details,
                    preferred_contact_channel=preferred_channel,
                    status='submitted',
                )
                proposal.services.set(selected_services)
                ProjectProgress.objects.create(
                    proposal=proposal,
                    title='User request submitted',
                    summary='The request was submitted through the rebuilt user workspace.',
                    status='received',
                )
                Notification.objects.create(
                    title='New user project request',
                    body=f'{request.user.username} submitted {proposal.ticket_reference}: {proposal.title}.',
                    audience='admin',
                )
                AuditLog.objects.create(
                    actor=request.user,
                    action='Submitted user workspace request',
                    object_type='ProjectProposal',
                    object_id=str(proposal.pk),
                    ip_address=request.META.get('REMOTE_ADDR') or None,
                )
            messages.success(request, f'Request submitted. Ticket: {proposal.ticket_reference}.')
            return redirect(f"{reverse('user_dashboard')}#user-requests")

        if action == 'withdraw_commission':
            try:
                create_commission_withdrawal(
                    request.user,
                    request.POST.get('amount', ''),
                    ip_address=request.META.get('REMOTE_ADDR') or None,
                )
            except ValidationError as error:
                messages.error(request, error.messages[0])
            else:
                messages.success(request, 'Your commission withdrawal request was submitted.')
            return redirect(f"{reverse('user_dashboard')}#user-commissions")

        messages.error(request, 'Unsupported workspace action.')
        return redirect('user_dashboard')

    work_profile, _ = WorkProfile.objects.get_or_create(user=request.user)
    profile_form = WorkProfileForm(instance=work_profile)
    portfolio_form = PortfolioItemForm()
    portfolio_items = PortfolioItem.objects.filter(profile=work_profile).order_by('-created_at')
    selected_area_count = work_profile.categories.count()
    profile_setup_count = sum((
        bool(work_profile.headline.strip()),
        bool(work_profile.bio.strip()),
        selected_area_count > 0,
    ))
    applications = JobApplication.objects.filter(applicant=request.user).select_related(
        'job',
        'job__category',
        'job__employer',
    ).order_by('-created_at')
    employer_profile = None
    employer_form = None
    job_form = None
    own_jobs = Job.objects.none()
    own_applications = JobApplication.objects.none()
    if profile.role in JOB_POSTER_ROLES:
        default_company_name = request.user.get_full_name().strip() or request.user.username
        employer_profile, _ = EmployerProfile.objects.get_or_create(
            user=request.user,
            defaults={'company_name': default_company_name},
        )
        employer_form = EmployerProfileForm(instance=employer_profile)
        job_form = JobPostForm()
        own_jobs = Job.objects.filter(employer=employer_profile).select_related(
            'category',
        ).order_by('-created_at')
        own_applications = JobApplication.objects.filter(
            job__employer=employer_profile,
        ).select_related('job', 'applicant').order_by('-created_at')

    selected_category = None
    category_id = request.GET.get('category', '').strip()
    if category_id:
        if not category_id.isdigit():
            raise Http404('Invalid work area.')
        selected_category = get_object_or_404(Category, pk=category_id)
    show_all_jobs = request.GET.get('all') == '1'
    approved_jobs = Job.objects.filter(status='approved').filter(
        Q(deadline__isnull=True) | Q(deadline__gte=timezone.localdate()),
    ).select_related('category', 'employer')
    if selected_category:
        approved_jobs = approved_jobs.filter(category=selected_category)
    elif not show_all_jobs and profile.role in JOB_SEEKER_ROLES and work_profile.categories.exists():
        approved_jobs = approved_jobs.filter(category__in=work_profile.categories.all())
    work_categories = Category.objects.filter(jobs__status='approved').annotate(
        approved_job_count=Count('jobs'),
    ).distinct().order_by('order', 'name')
    applied_job_ids = JobApplication.objects.filter(
        applicant=request.user,
    ).values_list('job_id', flat=True)

    proposals = ProjectProposal.objects.filter(user=request.user).prefetch_related(
        'services',
        'attachments',
        'payments',
        'work_documents',
        'progress_updates',
        'comments__user',
    ).order_by('-updated_at')
    payments = list(Payment.objects.filter(user=request.user).select_related(
        'project',
        'proposal',
        'download_request',
    ).order_by('-created_at'))
    work_documents = list(WorkDocument.objects.filter(
        owner=request.user,
        status='active',
    ).select_related('proposal').order_by('-updated_at'))
    for document in work_documents:
        document.direct_download_available = direct_download_available(document, request.user)
    download_requests = DownloadRequest.objects.filter(user=request.user).select_related(
        'document',
    ).order_by('-created_at')
    document_download_history = DocumentDownload.objects.filter(user=request.user).select_related(
        'document',
        'payment',
    ).order_by('-downloaded_at')[:20]
    support_tickets = SupportTicket.objects.filter(user=request.user).prefetch_related(
        'replies__author',
    ).order_by('-created_at')[:20]
    notifications = Notification.objects.filter(
        Q(user=request.user)
        | Q(user__isnull=True, audience__in=['all', request.user.username])
    ).order_by('-created_at')[:20]

    commission_context = commission_section_context(request.user)
    commission_context['referral_url'] = request.build_absolute_uri(
        reverse('referral_redirect', args=[commission_context['referral_link'].code]),
    )
    campaign_context = campaign_dashboard_context(request.user, request)

    projects = list(available_project_deliverables())
    seen_project_ids = {project.pk for project in projects}
    for payment in payments:
        if payment.project_id and payment.project_id not in seen_project_ids:
            projects.append(payment.project)
            seen_project_ids.add(payment.project_id)

    context = {
        'profile': profile,
        'role_details': profile.role_details,
        'cybersecurity_focus_areas': (
            CYBERSECURITY_FOCUS_AREAS if profile.role == 'cybersecurity' else ()
        ),
        'user_workspace': workspace,
        'work_profile': work_profile,
        'profile_form': profile_form,
        'portfolio_form': portfolio_form,
        'portfolio_items': portfolio_items,
        'portfolio_count': portfolio_items.count(),
        'selected_area_count': selected_area_count,
        'profile_setup_count': profile_setup_count,
        'applications': applications,
        'own_jobs': own_jobs,
        'own_applications': own_applications,
        'employer_profile': employer_profile,
        'employer_form': employer_form,
        'job_form': job_form,
        'work_categories': work_categories,
        'selected_work_category': selected_category,
        'show_all_jobs': show_all_jobs,
        'work_opportunities': approved_jobs,
        'applied_job_ids': applied_job_ids,
        'can_apply_for_work': profile.role in JOB_SEEKER_ROLES,
        'can_post_jobs': profile.role in JOB_POSTER_ROLES,
        'proposals': proposals,
        'payments': payments,
        'work_documents': work_documents,
        'download_requests': download_requests,
        'document_download_history': document_download_history,
        'support_tickets': support_tickets,
        'notifications': notifications,
        'dashboard_advertisement': dashboard_advertisement,
        'announcements': Announcement.objects.filter(
            display_order__gte=0,
        ).order_by('-display_order', '-created_at')[:5],
        'services': Service.objects.select_related('category').order_by(
            'category__order',
            'order',
            'title',
        ),
        'projects': projects,
        'ticket_category_choices': SupportTicket.CATEGORY_CHOICES,
        'communication_channel_choices': available_contact_channel_choices(request.user),
        'dashboard_active_section': 'user-workspace',
        **commission_context,
        **campaign_context,
    }
    return render(request, 'user/users/dashboard.html', context)
