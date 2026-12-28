from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone

from .models import (
    APIIntegration,
    Announcement,
    AuditLog,
    BackupRecord,
    DocumentViewRequest,
    Event,
    Job,
    MediaAsset,
    NavigationLink,
    Notification,
    Payment,
    ProjectProposal,
    ROLE_RESPONSIBILITIES,
    SiteSection,
    SocialLink,
    StylePreference,
    SupportTicket,
    SystemSetting,
)
from .permissions import is_full_admin


def portal_sidebar(_request):
    site_sections = SiteSection.objects.filter(is_active=True)
    style_preferences = dict(StylePreference.objects.values_list('part', 'theme'))
    def unique_media(media_type, limit=3):
        records = MediaAsset.objects.filter(media_type=media_type, status='approved').exclude(file='').order_by('-created_at')
        unique = []
        seen = set()
        for record in records:
            identity = (record.title.strip().lower(), record.file.name)
            if identity in seen:
                continue
            seen.add(identity)
            unique.append(record)
            if len(unique) == limit:
                break
        return unique

    now = timezone.now()
    announcements = Announcement.objects.order_by('display_order', '-created_at')
    message_settings = dict(
        SystemSetting.objects.filter(
            key__in=('service_request_guest_copy', 'dashboard_message_prompt')
        ).values_list('key', 'value')
    )
    user_notifications = []
    if _request.user.is_authenticated:
        user_notifications = Notification.objects.filter(
            Q(user=_request.user)
            | Q(user__isnull=True, audience__in=['all', _request.user.username])
        ).order_by('-created_at')[:5]
    context = {
        'portal_announcements': announcements.exclude(kind__iexact='notice').exclude(attachment='')[:4],
        'portal_admin_communications': Announcement.objects.filter(kind__iexact='notice').order_by('-created_at')[:4],
        'portal_user_notifications': user_notifications,
        'portal_service_request_guest_copy': message_settings.get(
            'service_request_guest_copy',
            'Your message stays in this browser tab while you sign in or create an account. It will only be submitted to the administrator after you submit it from your account.',
        ),
        'portal_dashboard_message_prompt': message_settings.get(
            'dashboard_message_prompt',
            'Send a message to the administrator about your account, a project, or a request.',
        ),
        'portal_videos': MediaAsset.objects.filter(media_type='video', status='approved').filter(Q(file__isnull=False) | Q(external_url__gt='')).exclude(file='', external_url='').order_by('-created_at')[:3],
        'portal_livestreams': MediaAsset.objects.filter(media_type='livestream', status='approved').filter(Q(live_ends_at__isnull=True) | Q(live_ends_at__gt=now)).filter(Q(file__isnull=False) | Q(external_url__gt='')).exclude(file='', external_url='').order_by('-created_at')[:3],
        'portal_events': Event.objects.filter(status='published', starts_at__gte=now).order_by('starts_at')[:3],
        'navigation_links': NavigationLink.objects.filter(is_active=True),
        'portal_images': unique_media('image'),
        'portal_audio': unique_media('audio'),
        'portal_flyers': unique_media('flyer'),
        'portal_header_section': site_sections.filter(section_type='header').order_by('sort_order', 'slug').first(),
        'portal_banner_section': site_sections.filter(section_type='banner').order_by('sort_order', 'slug').first(),
        'portal_right_sidebar_section': site_sections.filter(section_type='right_sidebar').order_by('sort_order', 'slug').first(),
        'social_links': SocialLink.objects.filter(is_active=True),
        'style_preferences': style_preferences,
        'portal_is_admin': is_full_admin(getattr(_request, 'user', None)),
        'role_responsibility_cards': [
            {
                'key': role,
                'label': details['label'],
                'access': details['access'],
                'responsibilities': details['responsibilities'],
            }
            for role, details in ROLE_RESPONSIBILITIES.items()
        ],
    }
    if (
        _request.path.startswith('/admin-dashboard/')
        and _request.path != '/admin-dashboard/'
        and is_full_admin(getattr(_request, 'user', None))
    ):
        now = timezone.now()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        user_model = get_user_model()
        context.update({
            'admin_overview_sidebar': True,
            'today_users': user_model.objects.filter(date_joined__gte=today_start).count(),
            'today_proposals': ProjectProposal.objects.filter(created_at__gte=today_start).count(),
            'today_payments': Payment.objects.filter(created_at__gte=today_start).count(),
            'approval_counts': {
                'payments': Payment.objects.filter(status='pending').count(),
                'jobs': Job.objects.filter(status='pending').count(),
                'view_requests': DocumentViewRequest.objects.filter(status='pending').count(),
            },
            'open_tickets': SupportTicket.objects.filter(status__in=['open', 'in_progress']).count(),
            'enabled_integrations': APIIntegration.objects.filter(is_enabled=True).count(),
            'latest_backup': BackupRecord.objects.order_by('-created_at').first(),
        })
    return context
