import logging
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from ..campaigns import award_campaign_commission
from ..models import AccessCode, AuditLog, Notification, Payment, ProjectProposal, WorkDocument, make_access_code
from ..referrals import award_referral_commission
from ..workflow import update_proposal


logger = logging.getLogger(__name__)


def _issue_proposal_access(payment, actor):
    proposal = ProjectProposal.objects.select_for_update().get(pk=payment.proposal_id)
    document = WorkDocument.objects.filter(
        proposal=proposal,
        progress_status='completed',
        status='active',
    ).order_by('-updated_at').first()
    if document is None or not document.file or not document.file.storage.exists(document.file.name):
        Notification.objects.create(
            title='Verified payment needs delivery review',
            body=f'Payment {payment.reference} is verified, but the completed private deliverable is unavailable.',
            audience='admin',
        )
        return ''

    code = payment.access_code or make_access_code()
    access_code, _created = AccessCode.objects.get_or_create(
        payment=payment,
        document=document,
        user=payment.user,
        defaults={
            'code': code,
            'expires_at': (
                timezone.now() + timedelta(days=document.access_code_expiry_days)
                if document.access_code_expiry_days
                else None
            ),
            'max_downloads': document.access_code_max_downloads,
            'permissions': ['download'],
            'print_allowed': document.print_allowed,
            'share_allowed': document.share_allowed,
        },
    )
    if not payment.access_code:
        payment.access_code = access_code.code
        payment.save(update_fields=['access_code'])

    if proposal.status == 'awaiting_payment':
        update_proposal(proposal.pk, actor=actor, values={'status': 'paid'})
    proposal.refresh_from_db()
    if proposal.status == 'paid' and access_code.is_active:
        update_proposal(proposal.pk, actor=actor, values={'status': 'access_authorized'})
    return access_code.code if access_code.is_active else ''


@transaction.atomic
def confirm_mpesa_payment(
    payment_id,
    *,
    result_code,
    result_description,
    receipt_number,
    callback_amount,
    callback_phone,
):
    payment = Payment.objects.select_for_update().select_related('user', 'project').get(pk=payment_id)
    if payment.status == 'paid':
        if payment.mpesa_receipt_number == receipt_number:
            return payment, False
        raise ValidationError('This payment was already confirmed with a different M-Pesa receipt.')
    if payment.status != 'pending':
        raise ValidationError('Only pending payments can be confirmed by an M-Pesa callback.')
    if result_code != 0 or not receipt_number:
        raise ValidationError('The M-Pesa callback does not contain a successful payment result.')
    if callback_amount != payment.amount:
        raise ValidationError('The M-Pesa callback amount does not match the requested payment.')
    if callback_phone != payment.mpesa_phone_number:
        raise ValidationError('The M-Pesa callback phone number does not match this checkout.')

    payment.status = 'paid'
    payment.mpesa_receipt_number = receipt_number
    payment.result_code = result_code
    payment.result_description = result_description[:255]
    payment.save(update_fields=[
        'status',
        'mpesa_receipt_number',
        'result_code',
        'result_description',
    ])

    actor = payment.user
    issued_code = ''
    if payment.proposal_id:
        issued_code = _issue_proposal_access(payment, actor)
    elif payment.project_id:
        if payment.project.has_download_file and payment.project.download_ready:
            issued_code = payment.access_code or make_access_code()
            payment.access_code = issued_code
            payment.save(update_fields=['access_code'])
        else:
            Notification.objects.create(
                title='Verified payment needs delivery review',
                body=f'Payment {payment.reference} is verified, but the project deliverable is not ready.',
                audience='admin',
            )

    Notification.objects.create(
        title='M-Pesa payment verified',
        body=(
            f'Payment {payment.reference} is verified and an access code has been generated. '
            'An administrator will send it to your portal dashboard.'
            if issued_code
            else f'Payment {payment.reference} is verified. An administrator will review delivery access.'
        ),
        user=payment.user,
        audience=payment.user.get_username(),
    )
    AuditLog.objects.create(
        actor=actor,
        action='Verified M-Pesa payment callback',
        object_type='Payment',
        object_id=str(payment.pk),
    )
    try:
        award_referral_commission(payment, actor)
    except ValidationError:
        logger.exception('Could not award referral commission for verified payment %s', payment.pk)
        Notification.objects.create(
            title='Referral commission needs review',
            body=f'Payment {payment.reference} was verified, but its referral commission could not be calculated.',
            audience='admin',
        )
    try:
        award_campaign_commission(payment, actor)
    except ValidationError:
        logger.exception('Could not award campaign commission for verified payment %s', payment.pk)
        Notification.objects.create(
            title='Campaign commission needs review',
            body=f'Payment {payment.reference} was verified, but its campaign commission could not be calculated.',
            audience='admin',
        )
    return payment, True


@transaction.atomic
def record_mpesa_failure(payment_id, *, result_code, result_description):
    payment = Payment.objects.select_for_update().get(pk=payment_id)
    if payment.status != 'pending':
        return payment, False
    payment.status = 'failed'
    payment.result_code = result_code
    payment.result_description = result_description[:255]
    payment.save(update_fields=['status', 'result_code', 'result_description'])
    Notification.objects.create(
        title='M-Pesa payment failed',
        body=f'Payment {payment.reference} was not completed. You can start a new checkout from your dashboard.',
        user=payment.user,
        audience=payment.user.get_username(),
    )
    AuditLog.objects.create(
        actor=payment.user,
        action='Recorded failed M-Pesa payment',
        object_type='Payment',
        object_id=str(payment.pk),
        result='denied',
    )
    return payment, True
