from django.contrib.auth import login, authenticate
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import LoginView
from django.contrib import messages
from django.core.cache import cache
from django.core.mail import send_mail
from django.contrib.auth.password_validation import validate_password
from django import forms
from django.db import IntegrityError, transaction
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.urls import reverse
from django.core.validators import RegexValidator
from django.utils.http import url_has_allowed_host_and_scheme
from urllib.parse import urlsplit
import phonenumbers
import secrets

from .frontend.home.views import company_assistant_request, home, project_detail, service_detail
from .payment.backend.views import download_project, pay_for_project, pay_for_proposal, redeem_project_code
from .user.roles.workspace import dashboard, dashboard_url_for_user
from .models import AdvertisementCampaign, ReferralLink, UserProfile
from .permissions import is_full_admin, is_owner
from .referrals import record_referral_registration
from .campaigns import record_campaign_registration
from .registration_otp import (
    RegistrationOTPError,
    ensure_registration_sms_available,
    issue_registration_code,
    registration_code_state,
    verify_registration_code,
)


COUNTRY_OPTIONS = sorted(
    (
        {
            'code': region,
            'dial_code': phonenumbers.country_code_for_region(region),
        }
        for region in phonenumbers.SUPPORTED_REGIONS
        if len(region) == 2 and phonenumbers.country_code_for_region(region)
    ),
    key=lambda country: country['code'],
)
COUNTRY_CHOICES = [
    (country['code'], f"{country['code']} (+{country['dial_code']})")
    for country in COUNTRY_OPTIONS
]


class EmailOrUsernameAuthenticationForm(AuthenticationForm):
    username = forms.CharField(
        label='Email, username or phone number',
        max_length=254,
        widget=forms.TextInput(attrs={
            'class': 'form-control form-control-lg',
            'autocomplete': 'username',
            'placeholder': 'Email, username or phone (+254...)',
            'autofocus': True,
        }),
    )

    def clean(self):
        username = self.cleaned_data.get('username')
        password = self.cleaned_data.get('password')

        if username and password:
            user_model = get_user_model()
            user = user_model.objects.filter(username__iexact=username).first()
            if user is None:
                user = user_model.objects.filter(email__iexact=username).first()
            if user is None:
                profile = UserProfile.objects.select_related('user').filter(
                    phone_number__iexact=username.strip(),
                ).first()
                user = profile.user if profile else None

            if user is None:
                raise forms.ValidationError(
                    self.error_messages['invalid_login'],
                    code='invalid_login',
                    params={'username': self.username_field.verbose_name},
                )

            self.user_cache = authenticate(self.request, username=user.username, password=password)
            if self.user_cache is None:
                raise forms.ValidationError(
                    self.error_messages['invalid_login'],
                    code='invalid_login',
                    params={'username': self.username_field.verbose_name},
                )

        return self.cleaned_data


class SecureLoginView(LoginView):
    authentication_form = EmailOrUsernameAuthenticationForm

    def get_success_url(self):
        redirect_to = self.get_redirect_url()
        if redirect_to and urlsplit(redirect_to).path != reverse('home'):
            return redirect_to
        if self.next_page:
            return self.get_default_redirect_url()

        return dashboard_url_for_user(self.request.user)

    def _rate_key(self):
        return f'login-failures:{self.request.META.get("REMOTE_ADDR", "unknown")}'

    def post(self, request, *args, **kwargs):
        if cache.get(self._rate_key(), 0) >= 5:
            form = self.get_form()
            form.add_error(None, 'Too many failed attempts.')
            return self.render_to_response(self.get_context_data(form=form))
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        key = self._rate_key()
        failures = cache.get(key, 0) + 1
        cache.set(key, failures, 900)
        if failures >= 5:
            form.add_error(None, 'Too many failed attempts.')
        return super().form_invalid(form)

    def form_valid(self, form):
        cache.delete(self._rate_key())
        profile = getattr(form.get_user(), 'profile', None)
        if profile and profile.phone_verification_required and not profile.is_phone_verified:
            form.add_error(None, 'Verify your registration phone number before signing in.')
            return self.render_to_response(self.get_context_data(form=form))
        if profile and not profile.is_approved and not is_full_admin(form.get_user()):
            form.add_error(None, 'Your registration is waiting for administrator approval.')
            return self.form_invalid(form)
        return super().form_valid(form)


class OwnerLoginView(SecureLoginView):
    def form_valid(self, form):
        if not is_owner(form.get_user()):
            form.add_error(None, 'Only a Super Admin can access this login.')
            return self.form_invalid(form)
        return super().form_valid(form)


class SuperAdminLoginView(OwnerLoginView):
    pass


class VerificationRequestForm(forms.Form):
    identifier = forms.CharField(label='Username or email', max_length=254)


class VerificationCodeForm(forms.Form):
    code = forms.CharField(label='Verification code', min_length=6, max_length=6)

    def clean_code(self):
        code = self.cleaned_data['code'].strip()
        if not code.isdigit():
            raise forms.ValidationError('Enter the six-digit code from your email.')
        return code


def verification_sign_in(request):
    if request.method == 'POST':
        form = VerificationRequestForm(request.POST)
        if form.is_valid():
            identifier = form.cleaned_data['identifier'].strip()
            user = get_user_model().objects.filter(username__iexact=identifier).first()
            if user is None:
                user = get_user_model().objects.filter(email__iexact=identifier).first()
            if user and user.email:
                attempt_key = f'verification-login-attempts:{user.pk}'
                request_key = f'verification-login-request:{user.pk}'
                if cache.get(attempt_key, 0) >= 5:
                    form.add_error(None, 'Too many verification attempts. Wait 10 minutes before requesting another code.')
                elif cache.get(request_key):
                    form.add_error(None, 'Please wait one minute before requesting another code.')
                else:
                    code = f'{secrets.randbelow(1000000):06d}'
                    cache.set(f'verification-login:{user.pk}', code, 600)
                    cache.set(request_key, True, 60)
                    request.session['verification_user_id'] = user.pk
                    request.session['verification_next'] = request.POST.get('next', '')
                    send_mail(
                        'Your LSDT verification code',
                        f'Your one-time LSDT sign-in code is {code}. It expires in 10 minutes.',
                        None,
                        [user.email],
                    )
                    return redirect('verification_code')
            form.add_error(None, 'We could not send a code for that account. Check your username or email.')
    else:
        form = VerificationRequestForm()
    return render(request, 'registration/verification_request.html', {'form': form})


def verification_code(request):
    user_id = request.session.get('verification_user_id')
    if not user_id:
        return redirect('verification_sign_in')
    if request.method == 'POST':
        form = VerificationCodeForm(request.POST)
        code_key = f'verification-login:{user_id}'
        attempt_key = f'verification-login-attempts:{user_id}'
        attempts = cache.get(attempt_key, 0)
        expected = cache.get(code_key)
        if attempts >= 5:
            cache.delete(code_key)
            request.session.pop('verification_user_id', None)
            request.session.pop('verification_next', None)
            form.add_error('code', 'Too many attempts. Request a new code after 10 minutes.')
        elif form.is_valid() and expected and secrets.compare_digest(form.cleaned_data['code'], expected):
            user = get_user_model().objects.filter(pk=user_id, is_active=True).first()
            if user:
                profile = getattr(user, 'profile', None)
                if profile and profile.phone_verification_required and not profile.is_phone_verified:
                    cache.delete(code_key)
                    cache.delete(attempt_key)
                    request.session.pop('verification_user_id', None)
                    request.session.pop('verification_next', None)
                    form.add_error(None, 'Verify your registration phone number before signing in.')
                elif profile and not profile.is_approved and not is_full_admin(user):
                    cache.delete(code_key)
                    cache.delete(attempt_key)
                    request.session.pop('verification_user_id', None)
                    request.session.pop('verification_next', None)
                    form.add_error(None, 'Your registration is waiting for administrator approval.')
                else:
                    cache.delete(code_key)
                    cache.delete(attempt_key)
                    request.session.pop('verification_user_id', None)
                    next_url = request.session.pop('verification_next', '')
                    if (
                        not url_has_allowed_host_and_scheme(next_url, {request.get_host()})
                        or urlsplit(next_url).path in {'', reverse('home'), reverse('dashboard')}
                    ):
                        next_url = dashboard_url_for_user(user)
                    login(request, user)
                    return redirect(next_url)
            else:
                form.add_error('code', 'That code is invalid or expired. Request a new code and try again.')
        else:
            attempts += 1
            cache.set(attempt_key, attempts, 600)
            if attempts >= 5:
                cache.delete(code_key)
                request.session.pop('verification_user_id', None)
                request.session.pop('verification_next', None)
                form.add_error('code', 'Too many attempts. Request a new code after 10 minutes.')
            else:
                form.add_error('code', 'That code is invalid or expired. Request a new code and try again.')
    else:
        form = VerificationCodeForm()
    return render(request, 'registration/verification_code.html', {'form': form})


def username_recovery(request):
    if request.method == 'POST':
        email = request.POST.get('email', '').strip()
        user = get_user_model().objects.filter(email__iexact=email).first()
        if user and user.email:
            send_mail('Your LSDT username', f'Your LSDT username is {user.username}.', None, [user.email])
        return render(request, 'registration/username_recovery_done.html')
    return render(request, 'registration/username_recovery.html')


def owner_dashboard(request):
    if not is_owner(request.user):
        return HttpResponseForbidden('403 Forbidden: Super Admin access required.')
    return redirect('admin_dashboard')


class RegistrationForm(forms.Form):
    PUBLIC_ROLE_CHOICES = [
        ('student', 'Student'),
        ('cybersecurity', 'Cyber Online'),
        ('client', 'Client'),
        ('employment', 'Job / Employment'),
        ('advertiser', 'Advertisement'),
        ('freelancer', 'Freelancer'),
        ('creator', 'Content Creator'),
        ('custom', 'Other / Custom'),
    ]

    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
    username = forms.CharField(
        min_length=4,
        max_length=150,
        validators=[RegexValidator(r'^[A-Za-z]+$', 'Use letters only.')],
    )
    email = forms.EmailField(max_length=254)
    country_code = forms.ChoiceField(choices=COUNTRY_CHOICES, initial='KE')
    phone_number = forms.CharField(max_length=30, widget=forms.TextInput(attrs={'type': 'tel'}))
    password1 = forms.CharField(min_length=8, max_length=128, widget=forms.PasswordInput)
    password2 = forms.CharField(min_length=8, max_length=128, widget=forms.PasswordInput)
    role = forms.ChoiceField(choices=PUBLIC_ROLE_CHOICES)

    @property
    def country_options(self):
        return COUNTRY_OPTIONS

    def clean_username(self):
        username = self.cleaned_data['username']
        if get_user_model().objects.filter(username__iexact=username).exists():
            raise forms.ValidationError('This username is already in use.')
        return username

    def clean_email(self):
        email = self.cleaned_data['email'].lower()
        if get_user_model().objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('This email is already in use.')
        return email

    def clean_phone_number(self):
        phone_number = self.cleaned_data['phone_number'].strip()
        country_code = self.cleaned_data.get('country_code')
        if not country_code:
            return phone_number
        try:
            parsed_number = phonenumbers.parse(phone_number, country_code)
        except phonenumbers.NumberParseException as error:
            raise forms.ValidationError('Enter a valid phone number for the selected country.') from error

        expected_calling_code = phonenumbers.country_code_for_region(country_code)
        if (
            not phonenumbers.is_valid_number(parsed_number)
            or parsed_number.country_code != expected_calling_code
        ):
            raise forms.ValidationError('Enter a valid phone number for the selected country.')

        phone_number = phonenumbers.format_number(
            parsed_number,
            phonenumbers.PhoneNumberFormat.E164,
        )
        if get_user_model().objects.filter(profile__phone_number=phone_number).exists():
            raise forms.ValidationError('This phone number is already registered.')
        return phone_number

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get('password1', '')
        password2 = cleaned_data.get('password2', '')
        if password1 != password2:
            raise forms.ValidationError('The passwords must match.')
        validation_user = get_user_model()(
            username=cleaned_data.get('username', ''),
            email=cleaned_data.get('email', ''),
            first_name=cleaned_data.get('first_name', ''),
            last_name=cleaned_data.get('last_name', ''),
        )
        validate_password(password1, validation_user)
        return cleaned_data

    def save(self):
        user = get_user_model()(
            username=self.cleaned_data['username'],
            email=self.cleaned_data['email'],
            first_name=self.cleaned_data['first_name'],
            last_name=self.cleaned_data['last_name'],
        )
        user.set_password(self.cleaned_data['password1'])
        user.save()
        return user


class RegistrationOTPForm(forms.Form):
    code = forms.CharField(
        label='4-digit verification code',
        min_length=4,
        max_length=4,
        widget=forms.TextInput(attrs={
            'class': 'otp-input',
            'inputmode': 'numeric',
            'autocomplete': 'one-time-code',
            'aria-label': '4-digit verification code',
            'pattern': '[0-9]{4}',
            'maxlength': '4',
            'minlength': '4',
            'aria-describedby': 'registration-otp-help',
            'autofocus': True,
        }),
    )

    def clean_code(self):
        code = self.cleaned_data['code']
        if not code.isascii() or not code.isdigit():
            raise forms.ValidationError('Enter the four-digit code sent to your phone.')
        return code


def register(request):
    next_url = request.POST.get('next', '') if request.method == 'POST' else request.GET.get('next', '')
    if not url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        next_url = ''

    if request.method == 'POST':
        form = RegistrationForm(request.POST)
        if form.is_valid():
            try:
                ensure_registration_sms_available(request.META.get('REMOTE_ADDR', 'unknown'))
            except RegistrationOTPError as error:
                form.add_error(None, str(error))
            else:
                try:
                    with transaction.atomic():
                        user = form.save()
                        UserProfile.objects.update_or_create(
                            user=user,
                            defaults={
                                'role': form.cleaned_data['role'],
                                'country_code': form.cleaned_data['country_code'],
                                'phone_number': form.cleaned_data['phone_number'],
                                'is_phone_verified': False,
                                'phone_verification_required': True,
                                'is_approved': False,
                            },
                        )
                        referral_code = request.session.get('referral_code', '')
                        if referral_code:
                            referral_link = ReferralLink.objects.filter(
                                code=referral_code,
                                is_active=True,
                            ).first()
                            record_referral_registration(referral_link, user)
                        campaign_code = request.session.get('campaign_code', '')
                        if campaign_code:
                            campaign = AdvertisementCampaign.objects.filter(
                                code=campaign_code,
                                status='active',
                            ).first()
                            if campaign and campaign.is_live():
                                record_campaign_registration(campaign, user)
                except IntegrityError as error:
                    if 'username' in str(error).lower():
                        form.add_error('username', 'This username is already in use.')
                    elif 'email' in str(error).lower():
                        form.add_error('email', 'This email is already in use.')
                    else:
                        form.add_error(None, 'We could not create the account. Please review the form and try again.')
                else:
                    request.session.pop('referral_code', None)
                    request.session.pop('campaign_code', None)
                    request.session['registration_otp_user_id'] = user.pk
                    request.session['registration_otp_next'] = next_url
                    try:
                        issue_registration_code(
                            user.pk,
                            user.profile.phone_number,
                            request.META.get('REMOTE_ADDR', 'unknown'),
                        )
                    except RegistrationOTPError as error:
                        messages.error(request, str(error))
                    return redirect('registration_phone_verification')
    else:
        form = RegistrationForm()
    return render(request, 'registration/register.html', {'form': form, 'next_url': next_url})


def registration_phone_verification(request):
    user_id = request.session.get('registration_otp_user_id')
    if not user_id:
        return redirect('register')

    user = get_user_model().objects.filter(pk=user_id, is_active=True).first()
    profile = UserProfile.objects.filter(user=user).first() if user else None
    if not profile or not profile.phone_verification_required:
        request.session.pop('registration_otp_user_id', None)
        request.session.pop('registration_otp_next', None)
        return redirect('register')

    next_url = request.session.get('registration_otp_next', '')
    if request.method == 'POST' and request.POST.get('action') == 'resend':
        try:
            issue_registration_code(
                user.pk,
                profile.phone_number,
                request.META.get('REMOTE_ADDR', 'unknown'),
            )
        except RegistrationOTPError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, 'A new verification code was sent.')
        return redirect('registration_phone_verification')

    form = RegistrationOTPForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        result = verify_registration_code(user.pk, form.cleaned_data['code'])
        if result == 'verified':
            profile.is_phone_verified = True
            profile.save(update_fields=['is_phone_verified'])
            request.session.pop('registration_otp_user_id', None)
            request.session.pop('registration_otp_next', None)
            return render(
                request,
                'registration/pending_approval.html',
                {'username': user.username, 'next_url': next_url},
            )
        if result == 'locked':
            form.add_error('code', 'Too many incorrect codes. Request a new code after the resend wait.')
        elif result == 'expired':
            form.add_error('code', 'That code has expired. Request a new code to continue.')
        else:
            form.add_error('code', 'That code is incorrect. Check it and try again.')

    phone_digits = ''.join(character for character in profile.phone_number if character.isdigit())
    return render(
        request,
        'registration/phone_verification.html',
        {
            'form': form,
            'username': user.username,
            'phone_last_four': phone_digits[-4:],
            'next_url': next_url,
            **registration_code_state(user.pk),
        },
    )
