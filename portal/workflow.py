from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import AccessCode, AuditLog, DocumentDownload, Notification, Payment, ProjectProgress, ProjectProposal, WorkDocument


PROPOSAL_TRANSITIONS = {
    'submitted': {'under_review', 'rejected', 'cancelled'},
    'under_review': {'approved', 'rejected', 'on_hold', 'revision_requested', 'completed'},
    'approved': {'assigned', 'on_hold', 'cancelled'},
    'assigned': {'in_progress', 'on_hold', 'cancelled'},
    'in_progress': {'under_review', 'on_hold', 'revision_requested'},
    'on_hold': {'under_review', 'assigned', 'cancelled'},
    'revision_requested': {'under_review', 'cancelled'},
    'disputed': {'under_review'},
    'completed': {'awaiting_payment', 'delivered', 'disputed', 'revision_requested'},
    'awaiting_payment': {'paid', 'disputed'},
    'paid': {'access_authorized', 'disputed'},
    'access_authorized': {'delivered', 'disputed'},
    'delivered': {'disputed', 'revision_requested'},
    'rejected': set(),
    'cancelled': set(),
    'refunded': set(),
}

_PROGRESS_STATUS = {
    'submitted': 'received',
    'under_review': 'review',
    'approved': 'received',
    'assigned': 'received',
    'in_progress': 'in_progress',
    'on_hold': 'in_progress',
    'revision_requested': 'review',
    'disputed': 'review',
    'completed': 'completed',
    'awaiting_payment': 'completed',
    'paid': 'completed',
    'access_authorized': 'completed',
    'delivered': 'completed',
    'rejected': 'received',
    'cancelled': 'received',
    'refunded': 'completed',
}


def allowed_proposal_transitions(status):
    return PROPOSAL_TRANSITIONS.get(status, set())


def _validate_transition(proposal, new_status, assigned_to):
    if new_status == proposal.status:
        return
    if new_status not in allowed_proposal_transitions(proposal.status):
        raise ValidationError(
            f"A request cannot move from {proposal.get_status_display()} to "
            f"{dict(ProjectProposal.STATUS_CHOICES).get(new_status, new_status)}."
        )
    if new_status == 'assigned' and assigned_to is None:
        raise ValidationError('Assign the request to a staff member before moving it to Assigned.')
    if new_status == 'assigned' and (
        not assigned_to.is_active
        or not (
            assigned_to.is_staff
            or getattr(getattr(assigned_to, 'profile', None), 'role', '') in {
                'owner',
                'super_admin',
                'assistant_admin',
            }
        )
    ):
        raise ValidationError('Requests can only be assigned to an active staff administrator.')
    if new_status == 'completed':
        deliverable_exists = any(
            document.file
            and document.file.storage.exists(document.file.name)
            for document in WorkDocument.objects.filter(
                proposal=proposal,
                progress_status='completed',
                status='active',
            )
        )
        if not deliverable_exists:
            raise ValidationError(
                'Attach a completed private work document before completing this request.'
            )
    if new_status == 'awaiting_payment' and (proposal.price is None or proposal.price <= 0):
        raise ValidationError('Set a positive price before requesting payment for this work.')
    if new_status == 'paid' and not Payment.objects.filter(
        proposal=proposal,
        user=proposal.user,
        status='paid',
    ).exists():
        raise ValidationError('Only a confirmed payment for this request can advance it to Paid.')
    if new_status == 'access_authorized' and not AccessCode.objects.filter(
        payment__proposal=proposal,
        payment__status='paid',
        document__proposal=proposal,
        user=proposal.user,
        is_active=True,
        max_downloads__gt=0,
    ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())).exists():
        raise ValidationError('Issue a valid download code for the paid deliverable before authorizing access.')
    if new_status == 'delivered':
        if not DocumentDownload.objects.filter(
            document__proposal=proposal,
            user=proposal.user,
        ).exists():
            raise ValidationError('The completed deliverable must be downloaded before marking it Delivered.')
    if new_status == 'refunded' and not Payment.objects.filter(
        proposal=proposal,
        status='refunded',
    ).exists():
        raise ValidationError(
            'Record a verified refund before moving this request to Refunded.'
        )


@transaction.atomic
def update_proposal(proposal_id, *, actor, values):
    proposal = ProjectProposal.objects.select_for_update().get(pk=proposal_id)
    old_status = proposal.status
    new_status = values['status']
    assigned_to = values.get('assigned_to')
    for field in (
        'title',
        'summary',
        'details',
        'attachment',
        'assigned_to',
        'preferred_contact_channel',
        'price',
        'expected_completion_date',
        'admin_note',
    ):
        if field in values:
            setattr(proposal, field, values[field])
    _validate_transition(proposal, new_status, assigned_to)
    proposal.status = new_status
    proposal.save()
    if 'services' in values:
        proposal.services.set(values['services'])

    AuditLog.objects.create(
        actor=actor,
        action=(
            f'Changed project request status from {old_status} to {new_status}'
            if old_status != new_status
            else 'Updated project request'
        ),
        object_type='ProjectProposal',
        object_id=str(proposal.pk),
    )
    if old_status != new_status:
        ProjectProgress.objects.create(
            proposal=proposal,
            title=f'Request {proposal.get_status_display().lower()}',
            summary=proposal.admin_note,
            status=_PROGRESS_STATUS[new_status],
        )
        Notification.objects.create(
            title='Project request updated',
            body=f'Your request {proposal.ticket_reference} is now {proposal.get_status_display()}.',
            user=proposal.user,
            audience=proposal.user.username,
        )
    return proposal
