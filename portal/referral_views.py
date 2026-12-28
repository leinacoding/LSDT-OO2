import hashlib

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_GET

from .models import ReferralClick, ReferralLink
from .referrals import create_commission_withdrawal


@require_GET
def referral_redirect(request, code):
    referral_link = get_object_or_404(ReferralLink, code=code, is_active=True)
    if not request.user.is_authenticated or referral_link.owner_id != request.user.pk:
        if request.session.session_key is None:
            request.session.create()
        visitor_hash = hashlib.sha256(
            request.session.session_key.encode('utf-8'),
        ).hexdigest()
        ReferralClick.objects.get_or_create(
            referral_link=referral_link,
            visitor_hash=visitor_hash,
        )
        request.session['referral_code'] = referral_link.code
    else:
        request.session.pop('referral_code', None)
    return redirect('register')


@login_required
def commission_section_redirect(request):
    if request.method == 'POST':
        try:
            create_commission_withdrawal(
                request.user,
                request.POST.get('amount', ''),
                ip_address=request.META.get('REMOTE_ADDR') or None,
            )
        except ValidationError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(request, 'Your commission withdrawal request was sent to the administrator.')
    return redirect(f"{reverse('user_dashboard')}#user-commissions")
