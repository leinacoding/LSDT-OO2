import hashlib
from urllib.parse import urlparse

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET

from .models import (
    AdvertisementCampaign,
    AuditLog,
    CampaignProofSubmission,
    CampaignVisit,
    Notification,
)
from .permissions import is_full_admin


def _campaign_dashboard_redirect():
    return redirect(f"{reverse('user_dashboard')}#campaigns")


@require_GET
def campaign_redirect(request, code):
    campaign = get_object_or_404(AdvertisementCampaign, code=code, status='active')
    if not campaign.is_live():
        return redirect('home')
    if not request.user.is_authenticated or campaign.owner_id != request.user.pk:
        if request.session.session_key is None:
            request.session.create()
        visitor_hash = hashlib.sha256(
            request.session.session_key.encode('utf-8'),
        ).hexdigest()
        CampaignVisit.objects.get_or_create(
            campaign=campaign,
            visitor_hash=visitor_hash,
        )
        request.session['campaign_code'] = campaign.code
    else:
        request.session.pop('campaign_code', None)
    return redirect('home')


@login_required
def campaign_dashboard(request):
    if is_full_admin(request.user):
        return redirect('admin_dashboard')
    if request.method != 'POST':
        return _campaign_dashboard_redirect()

    action = request.POST.get('action', '').strip()
    if action == 'create_campaign':
        name = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        platforms = list(dict.fromkeys(request.POST.getlist('platforms')))
        allowed_platforms = dict(AdvertisementCampaign.PLATFORM_CHOICES)
        if not name or len(name) > 160 or len(description) > 2000:
            messages.error(request, 'Enter a campaign name and keep its description under 2000 characters.')
            return _campaign_dashboard_redirect()
        if not platforms or any(platform not in allowed_platforms for platform in platforms):
            messages.error(request, 'Choose at least one supported campaign platform.')
            return _campaign_dashboard_redirect()
        campaign = AdvertisementCampaign(
            owner=request.user,
            name=name,
            description=description,
            platforms=platforms,
            status='pending_review',
        )
        try:
            campaign.full_clean()
            campaign.save()
        except ValidationError as error:
            messages.error(request, error.messages[0])
            return _campaign_dashboard_redirect()
        Notification.objects.create(
            title='Advertisement campaign submitted',
            body=f'{request.user.get_username()} submitted campaign {campaign.name} for review.',
            audience='admin',
        )
        AuditLog.objects.create(
            actor=request.user,
            action='Submitted advertisement campaign',
            object_type='AdvertisementCampaign',
            object_id=str(campaign.pk),
            ip_address=request.META.get('REMOTE_ADDR') or None,
        )
        messages.success(request, 'Campaign submitted. Tracking becomes active after administrator approval.')
        return _campaign_dashboard_redirect()

    if action == 'submit_campaign_proof':
        campaign = get_object_or_404(
            AdvertisementCampaign,
            pk=request.POST.get('campaign_id'),
            owner=request.user,
        )
        if not campaign.is_live():
            messages.error(request, 'Only active campaigns can receive social post evidence.')
            return _campaign_dashboard_redirect()
        platform = request.POST.get('platform', '').strip()
        allowed_proof_platforms = dict(CampaignProofSubmission.PUBLIC_PLATFORM_CHOICES)
        if platform not in allowed_proof_platforms or platform not in campaign.platforms:
            messages.error(request, 'Choose a public-post platform selected for this campaign.')
            return _campaign_dashboard_redirect()
        post_url = request.POST.get('post_url', '').strip()
        evidence_notes = request.POST.get('evidence_notes', '').strip()
        if len(evidence_notes) > 2000:
            messages.error(request, 'Keep the evidence notes under 2000 characters.')
            return _campaign_dashboard_redirect()
        try:
            URLValidator(schemes=['https'])(post_url)
        except ValidationError:
            messages.error(request, 'Enter the public HTTPS URL of the post.')
            return _campaign_dashboard_redirect()
        if not urlparse(post_url).netloc:
            messages.error(request, 'Enter a complete public post URL.')
            return _campaign_dashboard_redirect()
        try:
            with transaction.atomic():
                proof = CampaignProofSubmission.objects.create(
                    campaign=campaign,
                    platform=platform,
                    post_url=post_url,
                    evidence_notes=evidence_notes,
                )
                Notification.objects.create(
                    title='Campaign post awaiting verification',
                    body=f'{request.user.get_username()} submitted post evidence for campaign {campaign.name}.',
                    audience='admin',
                )
                AuditLog.objects.create(
                    actor=request.user,
                    action='Submitted campaign post evidence',
                    object_type='CampaignProofSubmission',
                    object_id=str(proof.pk),
                    ip_address=request.META.get('REMOTE_ADDR') or None,
                )
        except IntegrityError:
            messages.error(request, 'That post URL has already been submitted for verification.')
            return _campaign_dashboard_redirect()
        messages.success(request, 'Post evidence submitted for administrator verification.')
        return _campaign_dashboard_redirect()

    messages.error(request, 'Unsupported campaign action.')
    return _campaign_dashboard_redirect()
