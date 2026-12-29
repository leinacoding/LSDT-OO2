from django.db.models import Q, Sum

from .admin_area.backend.registry import ADMIN_NAV_SECTIONS
from .models import (
    DownloadRequest,
    Notification,
    Payment,
    ProjectProgress,
    ProjectProposal,
    SupportTicket,
    UserProfile,
    WorkDocument,
    available_project_deliverables,
)


OVERVIEW_STAGES = (
    ('submitted', 'Booked'),
    ('approved', 'Approved'),
    ('in_progress', 'In progress'),
    ('under_review', 'Under review'),
    ('completed', 'Completed'),
    ('awaiting_payment', 'Awaiting payment'),
)

_OVERVIEW_STAGE_INDEX = {
    status: index
    for index, (status, _label) in enumerate(OVERVIEW_STAGES)
}
_OVERVIEW_STAGE_INDEX.update({
    'assigned': _OVERVIEW_STAGE_INDEX['approved'],
    'paid': _OVERVIEW_STAGE_INDEX['awaiting_payment'],
    'access_authorized': _OVERVIEW_STAGE_INDEX['awaiting_payment'],
    'delivered': _OVERVIEW_STAGE_INDEX['awaiting_payment'],
    'on_hold': _OVERVIEW_STAGE_INDEX['in_progress'],
    'revision_requested': _OVERVIEW_STAGE_INDEX['under_review'],
    'disputed': _OVERVIEW_STAGE_INDEX['under_review'],
    'rejected': _OVERVIEW_STAGE_INDEX['under_review'],
    'cancelled': _OVERVIEW_STAGE_INDEX['under_review'],
    'refunded': _OVERVIEW_STAGE_INDEX['awaiting_payment'],
})


def dashboard_overview_context(user):
    proposals = ProjectProposal.objects.filter(user=user)
    latest_proposal = proposals.order_by('-updated_at').first()
    latest_progress = None
    if latest_proposal:
        latest_progress = ProjectProgress.objects.filter(
            proposal=latest_proposal,
        ).order_by('-created_at').first()
    stage_index = _OVERVIEW_STAGE_INDEX.get(
        latest_proposal.status if latest_proposal else '',
        -1,
    )
    if latest_proposal and latest_proposal.status == 'under_review':
        has_started_work = ProjectProgress.objects.filter(
            proposal=latest_proposal,
            status='in_progress',
        ).exists()
        stage_index = (
            _OVERVIEW_STAGE_INDEX['under_review']
            if has_started_work
            else _OVERVIEW_STAGE_INDEX['approved']
        )
    payment_total = Payment.objects.filter(
        user=user,
        status='paid',
    ).aggregate(total=Sum('amount'))['total'] or 0
    notification_count = Notification.objects.filter(
        Q(user=user)
        | Q(user__isnull=True, audience__in=['all', user.username])
    ).count()
    recent_proposals = list(proposals.order_by('-updated_at')[:4])
    pending_count = proposals.exclude(status__in=['completed', 'delivered', 'cancelled', 'rejected']).count()
    work_document_count = WorkDocument.objects.filter(owner=user, status='active').count()
    download_request_count = DownloadRequest.objects.filter(user=user).exclude(status='rejected').count()
    support_ticket_count = SupportTicket.objects.filter(user=user).exclude(status='closed').count()
    recent_progress = list(
        ProjectProgress.objects.filter(proposal__user=user)
        .select_related('proposal')
        .order_by('-created_at')[:6]
    )
    existing_project_ids = set(Payment.objects.filter(
        user=user,
        project__isnull=False,
    ).values_list('project_id', flat=True))
    return {
        'overview_booking_count': proposals.count(),
        'overview_completed_count': proposals.filter(status__in=['completed', 'delivered']).count(),
        'overview_pending_count': pending_count,
        'overview_work_document_count': work_document_count,
        'overview_download_request_count': download_request_count,
        'overview_support_ticket_count': support_ticket_count,
        'overview_recent_proposals': recent_proposals,
        'overview_recent_progress': recent_progress,
        'overview_payment_total': payment_total,
        'overview_notification_count': notification_count,
        'overview_latest_proposal': latest_proposal,
        'overview_latest_progress': latest_progress,
        'overview_stages': OVERVIEW_STAGES,
        'overview_stage_index': stage_index,
        'payable_projects': [
            project for project in available_project_deliverables()
            if project.is_paid and project.pk not in existing_project_ids
        ],
    }


def dashboard_template_context(user, active_section=None):
    if not user.is_authenticated:
        return {}

    profile, _ = UserProfile.objects.get_or_create(user=user, defaults={'role': 'student'})
    context = {
        'profile': profile,
        'role_details': profile.role_details,
        'admin_nav_sections': ADMIN_NAV_SECTIONS,
        **dashboard_overview_context(user),
    }
    if active_section:
        context['dashboard_active_section'] = active_section
    return context
