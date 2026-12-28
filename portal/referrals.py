from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .models import (
    AuditLog,
    CampaignCommission,
    CommissionWithdrawal,
    Notification,
    Payment,
    ReferralAttribution,
    ReferralCommission,
    ReferralLink,
    SystemSetting,
)
from .permissions import is_full_admin


DEFAULT_REFERRAL_COMMISSION_RATE = Decimal('5.00')
CENT = Decimal('0.01')


def referral_commission_rate():
    setting = SystemSetting.objects.filter(key='referral_commission_rate').first()
    value = setting.value.strip() if setting else str(DEFAULT_REFERRAL_COMMISSION_RATE)
    try:
        rate = Decimal(value)
    except InvalidOperation as error:
        raise ValidationError('The referral commission rate must be a valid percentage.') from error
    if not rate.is_finite() or rate < 0 or rate > 100:
        raise ValidationError('The referral commission rate must be between 0 and 100 percent.')
    return rate


@transaction.atomic
def award_referral_commission(payment, actor):
    if payment.status != 'paid':
        raise ValidationError('Commissions can only be created for verified payments.')

    referral = ReferralAttribution.objects.select_for_update().select_related(
        'referral_link',
        'referral_link__owner',
        'referred_user',
    ).filter(referred_user=payment.user).first()
    if referral is None or referral.referral_link.owner_id == payment.user_id:
        return None

    rate = referral_commission_rate()
    amount = (payment.amount * rate / Decimal('100')).quantize(CENT, rounding=ROUND_HALF_UP)
    commission, created = ReferralCommission.objects.select_for_update().get_or_create(
        payment=payment,
        defaults={
            'referral': referral,
            'rate_percent': rate,
            'amount': amount,
            'status': 'earned',
        },
    )
    re_earned = not created and commission.status == 'reversed'
    if re_earned:
        commission.referral = referral
        commission.rate_percent = rate
        commission.amount = amount
        commission.status = 'earned'
        commission.save(update_fields=['referral', 'rate_percent', 'amount', 'status', 'updated_at'])

    if referral.qualified_at is None:
        referral.qualified_at = timezone.now()
        referral.save(update_fields=['qualified_at'])

    if created or re_earned:
        Notification.objects.create(
            title='Referral commission earned',
            body=f'A referred account completed a verified payment. Your commission is KES {amount}.',
            user=referral.referral_link.owner,
            audience=referral.referral_link.owner.get_username(),
        )
        AuditLog.objects.create(
            actor=actor,
            action='Awarded referral commission',
            object_type='ReferralCommission',
            object_id=str(commission.pk),
        )
    return commission


@transaction.atomic
def reverse_referral_commission(payment, actor):
    commission = ReferralCommission.objects.select_for_update().select_related(
        'referral',
        'referral__referral_link__owner',
    ).filter(payment=payment, status='earned').first()
    if commission is None:
        return None

    commission.status = 'reversed'
    commission.save(update_fields=['status', 'updated_at'])
    referral = commission.referral
    if not referral.commissions.filter(status='earned').exists():
        referral.qualified_at = None
        referral.save(update_fields=['qualified_at'])
    Notification.objects.create(
        title='Referral commission reversed',
        body=f'Commission for payment {payment.reference} was reversed because the payment is no longer confirmed.',
        user=referral.referral_link.owner,
        audience=referral.referral_link.owner.get_username(),
    )
    AuditLog.objects.create(
        actor=actor,
        action='Reversed referral commission',
        object_type='ReferralCommission',
        object_id=str(commission.pk),
    )
    return commission


def available_commission_balance(user):
    referral_earned = ReferralCommission.objects.filter(
        referral__referral_link__owner=user,
        status='earned',
    ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    campaign_earned = CampaignCommission.objects.filter(
        campaign__owner=user,
        status='approved',
    ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    reserved = CommissionWithdrawal.objects.filter(
        user=user,
        status__in=['pending', 'approved', 'paid'],
    ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    return referral_earned + campaign_earned - reserved


def commission_section_context(user):
    link, _ = ReferralLink.objects.get_or_create(owner=user)
    commissions = ReferralCommission.objects.filter(
        referral__referral_link=link,
    ).select_related('payment', 'referral__referred_user')
    campaign_commissions = CampaignCommission.objects.filter(
        campaign__owner=user,
    ).select_related('payment', 'campaign')
    withdrawals = CommissionWithdrawal.objects.filter(user=user).select_related('reviewed_by')
    earned_total = commissions.filter(status='earned').aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    paid_withdrawals = withdrawals.filter(status='paid').aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    return {
        'referral_link': link,
        'referral_click_count': link.clicks.count(),
        'referral_registration_count': link.attributions.count(),
        'referral_qualified_count': link.attributions.filter(qualified_at__isnull=False).count(),
        'referral_commission_rate': referral_commission_rate(),
        'referral_earned_total': earned_total,
        'referral_paid_total': paid_withdrawals,
        'referral_available_balance': available_commission_balance(user),
        'referral_commissions': commissions[:20],
        'campaign_commissions': campaign_commissions[:20],
        'campaign_commission_total': campaign_commissions.filter(
            status__in=['pending', 'approved'],
        ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00'),
        'commission_withdrawals': withdrawals[:20],
    }


def create_commission_withdrawal(user, amount, actor=None, ip_address=None):
    try:
        parsed_amount = Decimal(str(amount))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValidationError('Enter a valid withdrawal amount.') from error
    if not parsed_amount.is_finite() or parsed_amount <= 0:
        raise ValidationError('Withdrawal amount must be greater than zero.')
    if parsed_amount != parsed_amount.quantize(CENT):
        raise ValidationError('Withdrawal amounts can have no more than two decimal places.')

    with transaction.atomic():
        link, _ = ReferralLink.objects.get_or_create(owner=user)
        ReferralLink.objects.select_for_update().get(pk=link.pk)
        available = available_commission_balance(user)
        if parsed_amount > available:
            raise ValidationError('The withdrawal amount is greater than your available commission balance.')
        withdrawal = CommissionWithdrawal.objects.create(user=user, amount=parsed_amount)
        AuditLog.objects.create(
            actor=actor or user,
            action='Requested commission withdrawal',
            object_type='CommissionWithdrawal',
            object_id=str(withdrawal.pk),
            ip_address=ip_address,
        )
        Notification.objects.create(
            title='Commission withdrawal requested',
            body=f'{user.get_username()} requested a commission withdrawal of KES {parsed_amount}.',
            audience='admin',
        )
    return withdrawal


def review_commission_withdrawal(withdrawal_id, *, actor, decision, review_note='', payout_reference=''):
    if not is_full_admin(actor):
        raise PermissionDenied('Only administrators can review commission withdrawals.')
    allowed_transitions = {
        'pending': {'approved', 'rejected'},
        'approved': {'paid', 'rejected'},
    }
    with transaction.atomic():
        try:
            withdrawal_id = int(withdrawal_id)
        except (TypeError, ValueError) as error:
            raise ValidationError('Select a valid commission withdrawal.') from error
        try:
            withdrawal = CommissionWithdrawal.objects.select_for_update().select_related('user').get(pk=withdrawal_id)
        except CommissionWithdrawal.DoesNotExist as error:
            raise ValidationError('This commission withdrawal no longer exists.') from error
        if decision not in allowed_transitions.get(withdrawal.status, set()):
            raise ValidationError('This withdrawal cannot move to the selected status.')
        if decision == 'approved' and available_commission_balance(withdrawal.user) < 0:
            raise ValidationError('The available commission balance no longer covers reserved withdrawals.')
        if decision == 'paid' and not payout_reference.strip():
            raise ValidationError('Enter the completed payout transaction reference before marking paid.')

        withdrawal.status = decision
        withdrawal.reviewed_by = actor
        withdrawal.reviewed_at = timezone.now()
        withdrawal.review_note = review_note.strip()[:1000]
        if decision == 'paid':
            withdrawal.payout_reference = payout_reference.strip()[:120]
        withdrawal.save(update_fields=[
            'status',
            'reviewed_by',
            'reviewed_at',
            'review_note',
            'payout_reference',
        ])
        AuditLog.objects.create(
            actor=actor,
            action=f'{decision.title()} commission withdrawal',
            object_type='CommissionWithdrawal',
            object_id=str(withdrawal.pk),
        )
        Notification.objects.create(
            title='Commission withdrawal updated',
            body=f'Your withdrawal {withdrawal.reference} is now {withdrawal.get_status_display()}.',
            user=withdrawal.user,
            audience=withdrawal.user.get_username(),
        )
    return withdrawal


@transaction.atomic
def record_referral_registration(referral_link, user, actor=None):
    if referral_link is None or referral_link.owner_id == user.pk or not referral_link.is_active:
        return None
    referral, created = ReferralAttribution.objects.get_or_create(
        referred_user=user,
        defaults={'referral_link': referral_link},
    )
    if created:
        Notification.objects.create(
            title='New referral registration',
            body=f'{user.get_username()} registered through your referral link.',
            user=referral_link.owner,
            audience=referral_link.owner.get_username(),
        )
        AuditLog.objects.create(
            actor=actor or user,
            action='Recorded referral registration',
            object_type='ReferralAttribution',
            object_id=str(referral.pk),
        )
    return referral


def reverse_referral_commission_if_unpaid(payment, actor):
    if payment.status == 'paid':
        return None
    return reverse_referral_commission(payment, actor)
