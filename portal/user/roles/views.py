from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from ...models import (
    AuditLog,
    Notification,
    ProjectComment,
    ProjectProgress,
    ProjectProposal,
    ProjectProposalAttachment,
    Service,
    SupportTicket,
    UserProfile,
    available_contact_channel_choices,
    validate_portal_upload,
)
from ...permissions import is_full_admin


MAX_PROPOSAL_ATTACHMENTS = 5


def _project_proposal_return(request, destination='dashboard', service_id=None):
    if request.POST.get('dashboard_source') == 'user_workspace':
        return redirect(f"{reverse('user_dashboard')}#user-requests")
    if (
        request.POST.get('dashboard_source') == 'employment'
        and UserProfile.objects.filter(user=request.user, role='employment').exists()
    ):
        return redirect(f"{reverse('user_dashboard')}#user-requests")
    if destination == 'home':
        if service_id and service_id.isdigit():
            return redirect(f"{reverse('home')}?service={service_id}")
        return redirect('home')
    return redirect(destination)


@login_required
def super_admin_dashboard(request):
    return redirect('admin_dashboard')


@login_required
def submit_project_proposal(request):
    if request.method != 'POST':
        return redirect('dashboard')

    details = request.POST.get('details', '').strip()
    summary = request.POST.get('summary', '').strip()
    selected_service_ids = request.POST.getlist('services') or request.POST.getlist('service')
    if request.POST.get('require_message') == '1' and not details:
        messages.error(request, 'Please tell us what you need before submitting your request.')
        service_id = selected_service_ids[0] if selected_service_ids else None
        return _project_proposal_return(request, destination='home', service_id=service_id)

    unique_service_ids = list(dict.fromkeys(selected_service_ids))
    selected_services = list(Service.objects.filter(pk__in=unique_service_ids))
    if unique_service_ids and len(selected_services) != len(unique_service_ids):
        messages.error(request, 'One or more selected services are unavailable. Please refresh the service catalogue.')
        return _project_proposal_return(request)

    title = request.POST.get('title', '').strip()
    if not title and selected_services:
        title = selected_services[0].title if len(selected_services) == 1 else 'Multi-service request'
    if not title:
        messages.error(request, 'Select at least one service or enter a project title before sending your request.')
        return _project_proposal_return(request)
    if len(title) > 180 or len(summary) > 260 or len(details) > 20000:
        messages.error(request, 'Check the title, summary, and requirements lengths and try again.')
        return _project_proposal_return(request)

    available_channels = available_contact_channel_choices(request.user)
    preferred_channel = request.POST.get('preferred_contact_channel', '').strip()
    if not preferred_channel and available_channels:
        preferred_channel = available_channels[0][0]
    if preferred_channel not in dict(available_channels):
        messages.error(request, 'Choose a contact method available for your saved account details.')
        return _project_proposal_return(request)

    uploads = request.FILES.getlist('attachments') or request.FILES.getlist('attachment')
    if len(uploads) > MAX_PROPOSAL_ATTACHMENTS:
        messages.error(request, f'Attach no more than {MAX_PROPOSAL_ATTACHMENTS} files to one request.')
        return _project_proposal_return(request)
    try:
        for upload in uploads:
            validate_portal_upload(upload)
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return _project_proposal_return(request)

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
        for upload in uploads:
            ProjectProposalAttachment.objects.create(proposal=proposal, file=upload)
        ProjectProgress.objects.create(
            proposal=proposal,
            title='Proposal submitted',
            summary='Your request has been sent to the administrator for review.',
            status='received',
        )
        Notification.objects.create(
            title='New project request',
            body=f'{request.user.get_username()} submitted {proposal.ticket_reference}: {proposal.title}.',
            audience='admin',
        )
        AuditLog.objects.create(
            actor=request.user,
            action='Submitted project request',
            object_type='ProjectProposal',
            object_id=str(proposal.pk),
            ip_address=request.META.get('REMOTE_ADDR') or None,
        )

    messages.success(request, f'Your request was submitted. Ticket: {proposal.ticket_reference}.')
    return _project_proposal_return(request)


@login_required
def submit_dashboard_message(request):
    if request.method != 'POST':
        return redirect('dashboard')

    subject = request.POST.get('subject', '').strip()[:180] or 'Message from dashboard'
    description = request.POST.get('description', '').strip()
    if not description:
        messages.error(request, 'Please enter a message before sending it to the administrator.')
        return redirect('dashboard')
    if len(description) > 4000:
        messages.error(request, 'Keep your message to 4,000 characters or fewer.')
        return redirect('dashboard')

    SupportTicket.objects.create(
        user=request.user,
        subject=subject,
        description=description,
        category='general',
        priority='normal',
        status='open',
    )
    messages.success(request, 'Your message was saved for the administrator to review.')
    return redirect('dashboard')


@login_required
@require_POST
def submit_project_comment(request, pk):
    proposal = ProjectProposal.objects.filter(pk=pk, user=request.user).first()
    if proposal is None:
        messages.error(request, 'That proposal was not found.')
        return redirect('dashboard')

    message = request.POST.get('message', '').strip()
    if not message or len(message) > 4000:
        messages.error(request, 'Enter a message between 1 and 4000 characters.')
        return _project_proposal_return(request)

    with transaction.atomic():
        comment = ProjectComment.objects.create(
            proposal=proposal,
            user=request.user,
            message=message,
        )
        Notification.objects.create(
            title='New project request message',
            body=f'{request.user.get_username()} sent a message on ticket {proposal.ticket_reference}.',
            audience='admin',
        )
        AuditLog.objects.create(
            actor=request.user,
            action='Commented on project request',
            object_type='ProjectComment',
            object_id=str(comment.pk),
            ip_address=request.META.get('REMOTE_ADDR') or None,
        )
    messages.info(request, 'Your message has been sent to the admin.')
    return _project_proposal_return(request)


def role_dashboard(required_role):
    @login_required
    def view(request):
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        if profile.role != required_role and not is_full_admin(request.user):
            return redirect('dashboard')
        from ..users.views import user_dashboard
        return user_dashboard(request)
    return view
