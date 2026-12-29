from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum

from .models import (
    AuditLog,
    CampaignAttribution,
    CampaignCommission,
    CampaignProofSubmission,
    Notification,
    Payment,
)


CENT = Decimal('0.01')


@transaction.atomic
def record_campaign_registration(campaign, user, actor=None):
    if campaign is None or campaign.owner_id == user.pk:
        return None
    attribution, created = CampaignAttribution.objects.get_or_create(
        user=user,
        defaults={'campaign': campaign},
    )
    if created:
        Notification.objects.create(
            title='New campaign registration',
            body=f'{user.get_username()} registered through campaign {campaign.name}.',
            user=campaign.owner,
            audience=campaign.owner.get_username(),
        )
        AuditLog.objects.create(
            actor=actor or user,
            action='Recorded campaign registration',
            object_type='CampaignAttribution',
            object_id=str(attribution.pk),
        )
    return attribution


@transaction.atomic
def award_campaign_commission(payment, actor):
    if payment.status != 'paid':
        raise ValidationError('Campaign commissions can only be created for verified payments.')
    attribution = CampaignAttribution.objects.select_for_update().select_related(
        'campaign',
        'campaign__owner',
        'user',
    ).filter(user=payment.user).first()
    if attribution is None:
        return None

    campaign = attribution.campaign
    if (
        campaign.status not in {'active', 'completed'}
        or payment.amount < campaign.minimum_purchase
        or campaign.commission_rate <= 0
        or not campaign.proof_submissions.filter(
            status='verified',
            platform__in=campaign.platforms,
        ).exists()
    ):
        return None

    amount = (
        payment.amount * campaign.commission_rate / Decimal('100')
    ).quantize(CENT, rounding=ROUND_HALF_UP)
    commission, created = CampaignCommission.objects.select_for_update().get_or_create(
        payment=payment,
        defaults={
            'campaign': campaign,
            'rate_percent': campaign.commission_rate,
            'amount': amount,
            'status': 'pending',
        },
    )
    re_earned = not created and commission.status == 'reversed'
    if re_earned:
        commission.campaign = campaign
        commission.rate_percent = campaign.commission_rate
        commission.amount = amount
        commission.status = 'pending'
        commission.save(update_fields=[
            'campaign',
            'rate_percent',
            'amount',
            'status',
            'updated_at',
        ])
    if created or re_earned:
        Notification.objects.create(
            title='Campaign commission awaiting review',
            body=f'Payment {payment.reference} qualified for a campaign commission of KES {amount}.',
            user=campaign.owner,
            audience=campaign.owner.get_username(),
        )
        AuditLog.objects.create(
            actor=actor,
            action='Recorded campaign commission for review',
            object_type='CampaignCommission',
            object_id=str(commission.pk),
        )
    return commission


@transaction.atomic
def reverse_campaign_commission(payment, actor):
    commission = CampaignCommission.objects.select_for_update().select_related(
        'campaign',
        'campaign__owner',
    ).filter(payment=payment).exclude(status='reversed').first()
    if commission is None:
        return None
    commission.status = 'reversed'
    commission.save(update_fields=['status', 'updated_at'])
    Notification.objects.create(
        title='Campaign commission reversed',
        body=f'Campaign commission for payment {payment.reference} was reversed because the payment is no longer confirmed.',
        user=commission.campaign.owner,
        audience=commission.campaign.owner.get_username(),
    )
    AuditLog.objects.create(
        actor=actor,
        action='Reversed campaign commission',
        object_type='CampaignCommission',
        object_id=str(commission.pk),
    )
    return commission


def campaign_dashboard_context(user, request):
    from django.db.models import Count
    from django.urls import reverse

    from .models import AdvertisementCampaign

    campaigns = AdvertisementCampaign.objects.filter(owner=user).annotate(
        visit_count=Count('visits', distinct=True),
        registration_count=Count('attributions', distinct=True),
    ).prefetch_related('proof_submissions').order_by('-created_at')
    for campaign in campaigns:
        campaign.tracking_url = request.build_absolute_uri(
            reverse('campaign_redirect', args=[campaign.code]),
        )
        campaign.public_proof_platforms = [
            (value, label)
            for value, label in CampaignProofSubmission.PUBLIC_PLATFORM_CHOICES
            if value in campaign.platforms
        ]
    commissions = CampaignCommission.objects.filter(
        campaign__owner=user,
    ).select_related('campaign', 'payment')
    return {
        'campaigns': campaigns,
        'campaign_platform_choices': AdvertisementCampaign.PLATFORM_CHOICES,
        'campaign_commissions': commissions[:30],
        'campaign_commission_total': commissions.filter(
            status__in=['pending', 'approved'],
        ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00'),
    }
