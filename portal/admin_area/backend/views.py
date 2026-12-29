from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import FieldDoesNotExist, SuspiciousFileOperation, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Prefetch, Q, Sum
from django.db.models.deletion import ProtectedError
from django import forms
from django.forms import modelform_factory
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
import os

from ...models import (APIIntegration, Announcement, AuditLog, BackupRecord, Category, DashboardAdvertisement, DigitalListing, DeviceListing, Event, EmployerProfile, HomePageTraffic, Job,
                       CampaignProofSubmission, JobApplication, MediaAsset, NavigationLink, Notification, Payment, Project, ProjectComment, ProjectProposal, Report, RepairService, Service,
                       DocumentDownload, ProjectProposalAttachment, ROLE_RESPONSIBILITIES, SiteSection, SocialLink, StylePreference, SupportTicket, SupportReply, SystemSetting, UserProfile, VisitorMessage, WorkDocument, DownloadRequest, AccessCode, DocumentComment, DocumentViewRequest, make_access_code)
from ...permissions import is_full_admin
from ...models import CommissionWithdrawal, ReferralCommission, ReferralLink
from ...referrals import award_referral_commission, reverse_referral_commission, review_commission_withdrawal
from ...campaigns import award_campaign_commission, reverse_campaign_commission
from ...workflow import allowed_proposal_transitions, update_proposal

staff_member_required = user_passes_test(lambda user: user.is_active and is_full_admin(user))

from .registry import ADMIN_MODULES, ADMIN_NAV_SECTIONS, CRUD_MODELS, MODULE_CONFIG, SEARCH_FIELDS
CRUD_MODELS['users'] = get_user_model()

STOREFRONT_CATALOG_CHOICES = (
    ('devices', 'Laptops & devices'),
    ('repairs', 'Repairs'),
    ('digital-listings', 'Products & support'),
)


class AdminUserForm(forms.ModelForm):
    role = forms.ChoiceField(choices=UserProfile.ROLE_CHOICES)
    phone_number = forms.CharField(required=False)
    is_approved = forms.BooleanField(required=False, label='Approved to sign in')
    password = forms.CharField(
        required=False,
        widget=forms.PasswordInput,
        help_text='Leave blank to keep the current password. Passwords are securely hashed and cannot be viewed. Administrator accounts require at least 12 characters.',
    )

    class Meta:
        model = get_user_model()
        fields = ('username', 'email', 'first_name', 'last_name', 'is_active', 'is_staff')

    def clean_password(self):
        password = self.cleaned_data.get('password', '')
        if not self.instance.pk and not password:
            raise forms.ValidationError('A password is required when creating an account.')
        if password:
            role = self.cleaned_data.get('role')
            if (role in {'super_admin', 'assistant_admin'} or self.cleaned_data.get('is_staff')) and len(password) < 12:
                raise forms.ValidationError('Administrator passwords must contain at least 12 characters.')
            validate_password(password, self.instance)
        return password

    def clean_role(self):
        role = self.cleaned_data['role']
        if role == 'super_admin':
            existing_admins = UserProfile.objects.filter(role=role)
            if self.instance.pk:
                existing_admins = existing_admins.exclude(user=self.instance)
            if existing_admins.exists():
                raise forms.ValidationError(f'The {dict(UserProfile.ROLE_CHOICES)[role]} role is already assigned.')
        return role

    def clean(self):
        cleaned_data = super().clean()
        profile = getattr(self.instance, 'profile', None)
        if (
            profile
            and profile.phone_verification_required
            and cleaned_data.get('is_approved')
            and (
                not profile.is_phone_verified
                or cleaned_data.get('phone_number') != profile.phone_number
            )
        ):
            self.add_error('is_approved', 'Verify the registration phone number before approving this account.')
        return cleaned_data

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        profile = getattr(self.instance, 'profile', None)
        if profile:
            self.initial.update(role=profile.role, phone_number=profile.phone_number, is_approved=profile.is_approved)

    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            profile, _ = UserProfile.objects.get_or_create(user=user)
            phone_number = self.cleaned_data['phone_number']
            phone_changed = profile.phone_number != phone_number
            profile.role = self.cleaned_data['role']
            profile.phone_number = phone_number
            profile.is_approved = self.cleaned_data['is_approved']
            if phone_changed and profile.phone_verification_required:
                profile.is_phone_verified = False
            profile.save(update_fields=['role', 'phone_number', 'is_approved', 'is_phone_verified'])
            password = self.cleaned_data.get('password')
            if password:
                user.set_password(password)
                user.save(update_fields=['password'])
        return user


class StorefrontCatalogChoiceForm(forms.Form):
    catalog = forms.ChoiceField(
        choices=STOREFRONT_CATALOG_CHOICES,
        widget=forms.RadioSelect,
        label='Choose one catalog',
    )


def _save_admin_record(form, model, instance, user):
    previous_campaign_proof_status = None
    previous_payment_status = None
    if instance is not None and model in {CampaignProofSubmission, Payment}:
        previous_status = model.objects.filter(pk=instance.pk).values_list('status', flat=True).first()
        if model is CampaignProofSubmission:
            previous_campaign_proof_status = previous_status
        else:
            previous_payment_status = previous_status
    record = form.save(commit=False)
    if model is Notification:
        if instance is None:
            record.channel = 'web'
            record.sent_at = timezone.now()
        record.audience = record.user.get_username() if record.user_id else 'all'
    payment_was_paid = model is Payment and previous_payment_status == 'paid'
    campaign_proof_status_changed = (
        model is CampaignProofSubmission
        and (instance is None or previous_campaign_proof_status != record.status)
    )
    if campaign_proof_status_changed:
        record.reviewed_by = user
        record.reviewed_at = timezone.now()
    if model is Payment:
        previous_code = instance.access_code if instance else ''
        if record.status == 'paid' and (
            instance is None or instance.status != 'paid' or not record.access_code
        ):
            record.access_code = make_access_code()
        elif record.status != 'paid':
            record.access_code = ''
        if record.status != 'paid' or record.access_code != previous_code:
            record.code_verified_at = None
    if model is MediaAsset:
        if record.uploaded_by_id is None:
            record.uploaded_by = user
        if instance is None and record.status == 'pending' and (record.file or record.external_url):
            record.status = 'approved'
    record.save()
    if campaign_proof_status_changed and instance is not None:
        Notification.objects.create(
            title='Campaign post verification updated',
            body=f'Your post evidence for {record.campaign.name} is {record.get_status_display().lower()}. {record.review_note}',
            user=record.campaign.owner,
            audience=record.campaign.owner.get_username(),
        )
    if model is ProjectComment and instance is None:
        Notification.objects.create(
            title='New project request reply',
            body=f'An administrator replied to your message on ticket {record.proposal.ticket_reference}.',
            user=record.proposal.user,
            audience=record.proposal.user.get_username(),
        )
    if model is Payment and record.proposal_id and record.status == 'paid':
        proposal = ProjectProposal.objects.select_for_update().get(pk=record.proposal_id)
        document = WorkDocument.objects.filter(
            proposal=proposal,
            progress_status='completed',
            status='active',
        ).order_by('-updated_at').first()
        if document is None or not document.file or not document.file.storage.exists(document.file.name):
            raise ValidationError('The completed private deliverable is unavailable; this payment cannot authorize access.')
        access_code = AccessCode.objects.filter(
            payment=record,
            document=document,
            user=record.user,
        ).first()
        if access_code is None:
            now = timezone.now()
            expiry_days = document.access_code_expiry_days
            access_code = AccessCode.objects.create(
                payment=record,
                document=document,
                user=record.user,
                code=record.access_code,
                expires_at=now + timedelta(days=expiry_days) if expiry_days else None,
                max_downloads=document.access_code_max_downloads,
                permissions=['download'],
                print_allowed=document.print_allowed,
                share_allowed=document.share_allowed,
            )
        if proposal.status == 'awaiting_payment':
            update_proposal(proposal.pk, actor=user, values={'status': 'paid'})
        proposal.refresh_from_db()
        if proposal.status == 'paid' and access_code.is_active:
            update_proposal(proposal.pk, actor=user, values={'status': 'access_authorized'})
        if not payment_was_paid:
            Notification.objects.create(
                title='Booking payment verified',
                body=f'Payment {record.reference} was verified. An administrator will send your access code to your portal dashboard.',
                user=record.user,
                audience=record.user.username,
            )
    if model is Payment:
        if record.status == 'paid':
            award_referral_commission(record, user)
            award_campaign_commission(record, user)
        else:
            reverse_referral_commission(record, user)
            reverse_campaign_commission(record, user)
    if model is DownloadRequest:
        if record.status == 'approved':
            access_code = AccessCode.objects.filter(download_request=record).first()
            if access_code is None:
                now = timezone.now()
                expiry_days = record.document.access_code_expiry_days
                AccessCode.objects.create(
                    document=record.document,
                    user=record.user,
                    download_request=record,
                    expires_at=now + timedelta(days=expiry_days) if expiry_days else None,
                    max_downloads=record.document.access_code_max_downloads,
                    permissions=['download'],
                    print_allowed=record.document.print_allowed,
                    share_allowed=record.document.share_allowed,
                )
                Notification.objects.create(
                    title='Download access approved',
                    body=f'An access code is ready for {record.document.title}.',
                    audience=record.user.username,
                )
        else:
            AccessCode.objects.filter(download_request=record, is_active=True).update(is_active=False)
    if model is WorkDocument and instance is None:
        Notification.objects.create(title='New work document available', body=f'{record.title} was added to {record.owner.username}\'s private workspace.', audience=record.owner.username)
    if model is AccessCode and instance is None:
        Notification.objects.create(title='Download access approved', body=f'An access code is ready for {record.document.title}.', audience=record.user.username)
    return record


def _send_access_code_notification(user, code, title, instructions, actor, object_type, object_id):
    Notification.objects.create(
        title='Access code sent',
        body=f'{title}\nCode: {code}\n{instructions}',
        user=user,
        audience=user.username,
    )
    AuditLog.objects.create(
        actor=actor,
        action='Sent access code in user portal',
        object_type=object_type,
        object_id=str(object_id),
    )


@staff_member_required
def module(request, module_name):
    if module_name not in MODULE_CONFIG:
        from django.http import Http404
        raise Http404('Admin module not found.')
    title, description, key = MODULE_CONFIG[module_name]
    if module_name == 'payments' and request.method == 'POST':
        payment = get_object_or_404(
            Payment.objects.select_related('user', 'project', 'proposal'),
            pk=request.POST.get('payment_id'),
            status='paid',
        )
        if payment.project_id and payment.access_code:
            code = payment.access_code
            instructions = (
                f'Open the project page at {reverse("project_detail", args=[payment.project_id])} '
                'and enter this code to unlock the download.'
            )
        elif payment.proposal_id and payment.access_code:
            access_code = AccessCode.objects.select_related('document').filter(
                payment=payment,
                user=payment.user,
                code=payment.access_code,
                is_active=True,
            ).first()
            if access_code is None:
                messages.error(request, 'The booking deliverable has no active download code to send.')
                return redirect('admin_module', module_name=module_name)
            code = access_code.code
            instructions = (
                f'Open your protected file at {reverse("work_document_view", args=[access_code.document_id])} '
                'and enter this code to unlock the approved download.'
            )
        else:
            messages.error(request, 'This paid record has no available project or booking access code.')
            return redirect('admin_module', module_name=module_name)
        target_title = payment.project.title if payment.project_id else payment.proposal.title
        _send_access_code_notification(
            payment.user,
            code,
            f'Your download code for {target_title}.',
            instructions,
            request.user,
            'Payment',
            payment.pk,
        )
        messages.success(request, 'The access code was sent to the user dashboard.')
        return redirect('admin_module', module_name=module_name)
    if module_name == 'access-codes' and request.method == 'POST':
        access_code = get_object_or_404(
            AccessCode.objects.select_related('document', 'user', 'payment', 'download_request'),
            pk=request.POST.get('access_code_id'),
            is_active=True,
        )
        if access_code.expires_at and access_code.expires_at <= timezone.now():
            messages.error(request, 'This access code has expired and cannot be sent.')
            return redirect('admin_module', module_name=module_name)
        if access_code.max_downloads == 0:
            title_text = f'Your view-only code for {access_code.document.title}.'
            instructions = (
                f'Open Files & views in your dashboard, select View access for this file, '
                f'and enter the code at {reverse("work_document_view", args=[access_code.document_id])}. '
                'This code allows viewing only; it does not allow downloading.'
            )
        else:
            title_text = f'Your download code for {access_code.document.title}.'
            instructions = (
                f'Open Files & views in your dashboard, select View access for this file, '
                f'and enter the code at {reverse("work_document_view", args=[access_code.document_id])}.'
            )
        _send_access_code_notification(
            access_code.user,
            access_code.code,
            title_text,
            instructions,
            request.user,
            'AccessCode',
            access_code.pk,
        )
        messages.success(request, 'The access code was sent to the user dashboard.')
        return redirect('admin_module', module_name=module_name)
    if module_name == 'view-requests':
        if request.method == 'POST':
            if request.POST.get('action') == 'send_code':
                view_request = get_object_or_404(
                    DocumentViewRequest.objects.select_related(
                        'document',
                        'user',
                        'access_code',
                    ),
                    pk=request.POST.get('request_id'),
                    status='approved',
                )
                access_code = view_request.access_code
                if (
                    access_code is None
                    or not access_code.is_active
                    or access_code.max_downloads != 0
                    or (access_code.expires_at and access_code.expires_at <= timezone.now())
                ):
                    messages.error(request, 'This approved request has no active view-only code to send.')
                else:
                    _send_access_code_notification(
                        view_request.user,
                        access_code.code,
                        f'Your view-only code for {view_request.document.title}.',
                        (
                            f'Open Files & views in your dashboard, select View access, '
                            f'and enter the code at {reverse("work_document_view", args=[view_request.document_id])}. '
                            'This code allows viewing only; it does not allow downloading.'
                        ),
                        request.user,
                        'DocumentViewRequest',
                        view_request.pk,
                    )
                    messages.success(request, 'The view-only code was sent to the user dashboard.')
                return redirect(f'{reverse("admin_module", args=[module_name])}?status=approved')
            record_id = request.POST.get('request_id')
            decision = request.POST.get('decision', '')
            review_note = request.POST.get('review_note', '').strip()[:1000]
            if decision not in {'approved', 'rejected'}:
                messages.error(request, 'Choose whether to approve or reject the request.')
                return redirect('admin_module', module_name=module_name)

            with transaction.atomic():
                record = get_object_or_404(
                    DocumentViewRequest.objects.select_for_update().select_related('document', 'user'),
                    pk=record_id,
                )
                if record.status != 'pending':
                    messages.info(request, 'This request has already been reviewed.')
                else:
                    now = timezone.now()
                    if decision == 'approved':
                        expiry_days = record.document.access_code_expiry_days
                        expires_at = now + timedelta(days=expiry_days) if expiry_days else None
                        AccessCode.objects.filter(
                            document=record.document,
                            user=record.user,
                            max_downloads=0,
                            is_active=True,
                        ).update(is_active=False)
                        access_code = AccessCode.objects.create(
                            document=record.document,
                            user=record.user,
                            max_downloads=0,
                            expires_at=expires_at,
                            print_allowed=False,
                            share_allowed=False,
                        )
                        record.access_code = access_code
                        notification_title = 'View-only access approved'
                        notification_body = f'Your request to view {record.document.title} was approved.'
                        audit_action = 'Approved document view request'
                    else:
                        notification_title = 'View-only access request declined'
                        notification_body = f'Your request to view {record.document.title} was declined.'
                        audit_action = 'Rejected document view request'
                    if review_note:
                        notification_body = f'{notification_body} Administrator note: {review_note}'
                    record.status = decision
                    record.reviewed_by = request.user
                    record.reviewed_at = now
                    record.review_note = review_note
                    record.save(update_fields=[
                        'status', 'reviewed_by', 'reviewed_at', 'review_note', 'access_code',
                    ])
                    Notification.objects.create(
                        title=notification_title,
                        body=notification_body,
                        user=record.user,
                        audience=record.user.username,
                    )
                    AuditLog.objects.create(
                        actor=request.user,
                        action=audit_action,
                        object_type='DocumentViewRequest',
                        object_id=str(record.pk),
                    )
                    messages.success(request, 'The view access request was reviewed.')
            return redirect(f'{reverse("admin_module", args=[module_name])}?status={decision}')

        query = request.GET.get('q', '').strip()
        selected_status = request.GET.get('status', 'pending').strip()
        records = DocumentViewRequest.objects.select_related(
            'document',
            'document__owner',
            'user',
            'reviewed_by',
            'access_code',
        ).order_by('created_at' if selected_status == 'pending' else '-created_at')
        if query:
            search_query = Q()
            for field in SEARCH_FIELDS['view-requests']:
                search_query |= Q(**{f'{field}__icontains': query})
            records = records.filter(search_query)
        status_choices = DocumentViewRequest.STATUS_CHOICES
        if selected_status not in dict(status_choices):
            selected_status = ''
        if selected_status:
            records = records.filter(status=selected_status)
        page_obj = Paginator(records, 25).get_page(request.GET.get('page'))
        return render(request, 'admin/modules/module.html', {
            'title': title,
            'description': description,
            'module_name': module_name,
            'records': page_obj.object_list,
            'page_obj': page_obj,
            'query': query,
            'selected_status': selected_status,
            'status_choices': status_choices,
            'can_edit': False,
            'view_requests_workspace': True,
            'admin_modules': ADMIN_MODULES,
            'admin_nav_sections': ADMIN_NAV_SECTIONS,
            'active_module': module_name,
        })
    if module_name == 'support':
        if request.method == 'POST':
            ticket = SupportTicket.objects.select_related('user').filter(
                pk=request.POST.get('ticket_id'),
            ).first()
            if ticket is None:
                messages.error(request, 'The support ticket was not found.')
                return redirect('admin_module', module_name='support')

            action = request.POST.get('action', '').strip()
            if action == 'update':
                status = request.POST.get('status', '').strip()
                priority = request.POST.get('priority', '').strip()
                assigned_id = request.POST.get('assigned_to', '').strip()
                if status not in dict(SupportTicket.STATUS_CHOICES):
                    messages.error(request, 'Choose a valid ticket status.')
                    return redirect('admin_module', module_name='support')
                if priority not in dict(SupportTicket.PRIORITY_CHOICES):
                    messages.error(request, 'Choose a valid ticket priority.')
                    return redirect('admin_module', module_name='support')
                assigned_to = None
                if assigned_id:
                    assigned_to = get_user_model().objects.filter(
                        pk=assigned_id,
                        is_active=True,
                        is_staff=True,
                    ).first()
                ticket.status = status
                ticket.priority = priority
                ticket.assigned_to = assigned_to
                ticket.internal_notes = request.POST.get('internal_notes', '').strip()[:4000]
                ticket.save(update_fields=['status', 'priority', 'assigned_to', 'internal_notes'])
                AuditLog.objects.create(
                    actor=request.user,
                    action='Updated support ticket',
                    object_type='SupportTicket',
                    object_id=str(ticket.pk),
                )
                Notification.objects.create(
                    title='Support ticket updated',
                    body=f'{ticket.reference} is now {ticket.get_status_display()} with {ticket.get_priority_display()} priority.',
                    user=ticket.user,
                    audience=ticket.user.username,
                )
                messages.success(request, f'{ticket.reference} was updated.')
            elif action == 'reply':
                reply_message = request.POST.get('message', '').strip()
                if not reply_message or len(reply_message) > 4000:
                    messages.error(request, 'Add a reply between 1 and 4000 characters.')
                    return redirect('admin_module', module_name='support')
                if ticket.status == 'closed':
                    messages.error(request, 'Reopen the ticket before sending a reply.')
                    return redirect('admin_module', module_name='support')
                SupportReply.objects.create(
                    ticket=ticket,
                    author=request.user,
                    message=reply_message,
                    is_staff_reply=True,
                )
                Notification.objects.create(
                    title='New reply from LSDT support',
                    body=f'Administrator replied to {ticket.reference}: {ticket.subject}.',
                    user=ticket.user,
                    audience=ticket.user.username,
                )
                AuditLog.objects.create(
                    actor=request.user,
                    action='Replied to support ticket',
                    object_type='SupportTicket',
                    object_id=str(ticket.pk),
                )
                messages.success(request, f'Reply sent to {ticket.user.username}.')
            return redirect('admin_module', module_name='support')

        query = request.GET.get('q', '').strip()
        selected_status = request.GET.get('status', '').strip()
        records = SupportTicket.objects.select_related(
            'user',
            'assigned_to',
        ).prefetch_related('replies__author').order_by('-created_at')
        if query:
            records = records.filter(
                Q(reference__icontains=query)
                | Q(subject__icontains=query)
                | Q(description__icontains=query)
                | Q(user__username__icontains=query)
                | Q(user__email__icontains=query)
            )
        if selected_status in dict(SupportTicket.STATUS_CHOICES):
            records = records.filter(status=selected_status)
        page_obj = Paginator(records, 25).get_page(request.GET.get('page'))
        staff_users = get_user_model().objects.filter(is_active=True, is_staff=True).order_by('username')
        return render(request, 'admin/modules/module.html', {
            'title': title,
            'description': description,
            'module_name': module_name,
            'records': page_obj.object_list,
            'page_obj': page_obj,
            'query': query,
            'selected_status': selected_status,
            'status_choices': SupportTicket.STATUS_CHOICES,
            'priority_choices': SupportTicket.PRIORITY_CHOICES,
            'staff_users': staff_users,
            'support_open_count': records.filter(status='open').count(),
            'support_progress_count': records.filter(status='in_progress').count(),
            'support_closed_count': records.filter(status='closed').count(),
            'can_edit': False,
            'support_workspace': True,
            'admin_modules': ADMIN_MODULES,
            'admin_nav_sections': ADMIN_NAV_SECTIONS,
            'active_module': module_name,
        })
    if module_name == 'roles':
        role_counts = dict(UserProfile.objects.values_list('role').annotate(total=Count('id')))
        role_cards = [
            {
                'key': role,
                'label': details['label'],
                'access': details['access'],
                'responsibilities': details['responsibilities'],
                'user_count': role_counts.get(role, 0),
                'can_assign': role not in {'owner', 'super_admin'} or (
                    role == 'super_admin' and role_counts.get(role, 0) == 0
                ),
            }
            for role, details in ROLE_RESPONSIBILITIES.items()
        ]
        query = request.GET.get('q', '').strip()
        if query:
            role_cards = [
                card for card in role_cards
                if query.lower() in card['label'].lower() or query.lower() in ' '.join(card['responsibilities']).lower() or query.lower() in card['access'].lower()
            ]
        return render(request, 'admin/modules/module.html', {
            'title': title,
            'description': description,
            'module_name': module_name,
            'records': role_cards,
            'page_obj': None,
            'query': query,
            'selected_status': '',
            'status_choices': [],
            'can_edit': False,
            'role_cards': role_cards,
            'admin_modules': ADMIN_MODULES,
            'admin_nav_sections': ADMIN_NAV_SECTIONS,
            'active_module': module_name,
        })
    if module_name == 'withdrawals' and request.method == 'POST':
        try:
            review_commission_withdrawal(
                request.POST.get('withdrawal_id'),
                actor=request.user,
                decision=request.POST.get('decision', ''),
                review_note=request.POST.get('review_note', ''),
                payout_reference=request.POST.get('payout_reference', ''),
            )
        except ValidationError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(request, 'The commission withdrawal was updated.')
        return redirect('admin_module', module_name='withdrawals')
    if module_name in {'referrals', 'commissions', 'withdrawals'}:
        module_models = {
            'referrals': ReferralLink,
            'commissions': ReferralCommission,
            'withdrawals': CommissionWithdrawal,
        }
        module_data = module_models[module_name].objects.all()
        if module_name == 'referrals':
            module_data = module_data.select_related('owner').annotate(
                click_count=Count('clicks', distinct=True),
                registration_count=Count('attributions', distinct=True),
                qualified_count=Count(
                    'attributions',
                    filter=Q(attributions__qualified_at__isnull=False),
                    distinct=True,
                ),
            )
        elif module_name == 'commissions':
            module_data = module_data.select_related(
                'payment',
                'referral__referral_link__owner',
                'referral__referred_user',
            )
        else:
            module_data = module_data.select_related('user', 'reviewed_by')
        query = request.GET.get('q', '').strip()
        if query:
            search_query = Q()
            for field in SEARCH_FIELDS[module_name]:
                search_query |= Q(**{f'{field}__icontains': query})
            module_data = module_data.filter(search_query)
        selected_status = request.GET.get('status', '').strip()
        status_choices = []
        if module_name in {'commissions', 'withdrawals'}:
            status_choices = module_models[module_name].STATUS_CHOICES
            if selected_status not in dict(status_choices):
                selected_status = ''
            if selected_status:
                module_data = module_data.filter(status=selected_status)
        page_obj = Paginator(module_data.order_by('-created_at'), 25).get_page(request.GET.get('page'))
        return render(request, 'admin/modules/module.html', {
            'title': title,
            'description': description,
            'module_name': module_name,
            'records': page_obj.object_list,
            'page_obj': page_obj,
            'query': query,
            'selected_status': selected_status,
            'status_choices': status_choices,
            'can_edit': False,
            'referral_workspace': module_name == 'referrals',
            'commission_workspace': module_name == 'commissions',
            'withdrawal_workspace': module_name == 'withdrawals',
            'admin_modules': ADMIN_MODULES,
            'admin_nav_sections': ADMIN_NAV_SECTIONS,
            'active_module': module_name,
        })
    if module_name == 'analytics':
        user_model = get_user_model()
        paid_revenue = Payment.objects.filter(status='paid').aggregate(total=Sum('amount'))['total'] or 0
        traffic_totals = HomePageTraffic.objects.aggregate(
            page_views=Sum('page_views'),
            unique_daily_sessions=Sum('unique_daily_sessions'),
        )
        traffic_by_device = {
            row['device_type']: row
            for row in HomePageTraffic.objects.values('device_type').annotate(
                page_views=Sum('page_views'),
                unique_daily_sessions=Sum('unique_daily_sessions'),
            )
        }
        homepage_traffic_devices = [
            {
                'label': label,
                'page_views': traffic_by_device.get(device_type, {}).get('page_views') or 0,
                'unique_daily_sessions': traffic_by_device.get(device_type, {}).get('unique_daily_sessions') or 0,
            }
            for device_type, label in HomePageTraffic.DEVICE_TYPE_CHOICES
        ]
        homepage_traffic_days = (
            HomePageTraffic.objects
            .filter(date__gte=timezone.localdate() - timedelta(days=29))
            .values('date')
            .annotate(
                page_views=Sum('page_views'),
                unique_daily_sessions=Sum('unique_daily_sessions'),
            )
            .order_by('-date')
        )
        analytics_groups = [
            {
                'title': 'People & accounts',
                'metrics': [
                    {'label': 'Registered users', 'value': user_model.objects.count()},
                    {'label': 'Active accounts', 'value': user_model.objects.filter(is_active=True).count()},
                    {'label': 'Approved profiles', 'value': UserProfile.objects.filter(is_approved=True).count()},
                ],
            },
            {
                'title': 'Work & marketplace',
                'metrics': [
                    {'label': 'Jobs', 'value': Job.objects.count()},
                    {'label': 'Applications', 'value': JobApplication.objects.count()},
                    {'label': 'Employers', 'value': EmployerProfile.objects.count()},
                    {'label': 'Project requests', 'value': ProjectProposal.objects.count()},
                ],
            },
            {
                'title': 'Payments & delivery',
                'metrics': [
                    {'label': 'Payment records', 'value': Payment.objects.count()},
                    {'label': 'Paid transactions', 'value': Payment.objects.filter(status='paid').count()},
                    {'label': 'Paid total', 'value': f'KES {paid_revenue}'},
                    {'label': 'Protected documents', 'value': WorkDocument.objects.count()},
                ],
            },
            {
                'title': 'Public website',
                'metrics': [
                    {'label': 'Services', 'value': Service.objects.count()},
                    {'label': 'Projects', 'value': Project.objects.count()},
                    {'label': 'Media items', 'value': MediaAsset.objects.count()},
                    {'label': 'Events', 'value': Event.objects.count()},
                    {'label': 'Announcements', 'value': Announcement.objects.count()},
                    {'label': 'Homepage visits (unique daily sessions)', 'value': traffic_totals['unique_daily_sessions'] or 0},
                    {'label': 'Homepage page views', 'value': traffic_totals['page_views'] or 0},
                ],
            },
        ]
        return render(request, 'admin/modules/module.html', {
            'title': title,
            'description': description,
            'module_name': module_name,
            'analytics_groups': analytics_groups,
            'homepage_traffic_devices': homepage_traffic_devices,
            'homepage_traffic_days': homepage_traffic_days,
            'page_obj': None,
            'query': '',
            'selected_status': '',
            'status_choices': [],
            'can_edit': False,
            'admin_modules': ADMIN_MODULES,
            'admin_nav_sections': ADMIN_NAV_SECTIONS,
            'active_module': module_name,
        })
    if module_name == 'categories':
        query = request.GET.get('q', '').strip()
        service_queryset = Service.objects.order_by('order', 'title')
        if query:
            service_queryset = service_queryset.filter(title__icontains=query)
            category_data = Category.objects.filter(Q(name__icontains=query) | Q(services__title__icontains=query)).distinct()
        else:
            category_data = Category.objects.all()
        category_data = category_data.prefetch_related(Prefetch('services', queryset=service_queryset, to_attr='workspace_services')).order_by('order', 'name')
        paginator = Paginator(category_data, 25)
        page_obj = paginator.get_page(request.GET.get('page'))
        return render(request, 'admin/modules/module.html', {
            'title': title,
            'description': description,
            'module_name': module_name,
            'records': page_obj.object_list,
            'page_obj': page_obj,
            'query': query,
            'selected_status': '',
            'status_choices': [],
            'can_edit': True,
            'admin_modules': ADMIN_MODULES,
            'admin_nav_sections': ADMIN_NAV_SECTIONS,
            'active_module': module_name,
            'category_workspace': True,
        })
    module_data = {
        'users': get_user_model().objects.select_related('profile').order_by('-date_joined'),
        'employers': EmployerProfile.objects.order_by('-created_at'),
        'jobs': Job.objects.select_related('employer', 'category').order_by('-created_at'),
        'projects': Project.objects.order_by('-created_at'),
        'applications': JobApplication.objects.select_related('job', 'applicant').order_by('-created_at'),
        'payments': Payment.objects.select_related('user', 'project', 'proposal').order_by('-created_at'),
        'devices': DeviceListing.objects.order_by('-created_at'),
        'repairs': RepairService.objects.order_by('-created_at'),
        'digital-listings': DigitalListing.objects.order_by('-created_at'),
        'content': Announcement.objects.order_by('-created_at'),
        'dashboard-ads': DashboardAdvertisement.objects.order_by('-created_at'),
        'services': Service.objects.select_related('category').order_by('category__order', 'order', 'title'),
        'media': MediaAsset.objects.order_by('-created_at'),
        'visitor-messages': VisitorMessage.objects.order_by('-created_at'),
        'documents': WorkDocument.objects.select_related(
            'owner',
            'proposal',
            'proposal__user',
        ).order_by('-updated_at'),
        'downloads': DocumentDownload.objects.select_related(
            'document',
            'user',
            'payment',
        ).order_by('-downloaded_at'),
        'download-requests': DownloadRequest.objects.select_related('document', 'user').prefetch_related('access_codes').order_by('-created_at'),
        'access-codes': AccessCode.objects.select_related(
            'document',
            'user',
            'download_request',
            'payment',
        ).order_by('-created_at'),
        'document-comments': DocumentComment.objects.select_related('document', 'user').order_by('-created_at'),
        'events': Event.objects.order_by('-starts_at'),
        'categories': Category.objects.order_by('order', 'name'),
        'navigation-links': NavigationLink.objects.order_by('sort_order', 'label'),
        'layout': SiteSection.objects.order_by('sort_order', 'section_type', 'slug'),
        'branding': SiteSection.objects.filter(section_type__in=['header', 'banner']).order_by('section_type', 'sort_order', 'slug'),
        'social': SocialLink.objects.order_by('sort_order', 'platform'),
        'styles': StylePreference.objects.order_by('part'),
        'proposals': ProjectProposal.objects.select_related('user', 'assigned_to').prefetch_related(
            'services',
            'attachments',
            'work_documents',
        ).order_by('-updated_at'),
        'reports': Report.objects.select_related('reporter', 'assigned_to').order_by('-created_at'),
        'security': AuditLog.objects.select_related('actor').order_by('-created_at'),
        'notifications': Notification.objects.order_by('-created_at'),
        'support': SupportTicket.objects.select_related('user', 'assigned_to').order_by('-created_at'),
        'settings': SystemSetting.objects.order_by('key'),
        'backups': BackupRecord.objects.order_by('-created_at'),
        'api': APIIntegration.objects.order_by('name'),
        'roles': UserProfile.objects.select_related('user').order_by('role'),
    }.get(key, [])
    query = request.GET.get('q', '').strip()
    if query and module_name in SEARCH_FIELDS:
        search_query = Q()
        for field in SEARCH_FIELDS[module_name]:
            search_query |= Q(**{f'{field}__icontains': query})
        module_data = module_data.filter(search_query)
    status = request.GET.get('status', '').strip()
    role = request.GET.get('role', '').strip() if module_name == 'users' else ''
    role_choices = UserProfile.ROLE_CHOICES if module_name == 'users' else []
    if role and role in dict(role_choices):
        module_data = module_data.filter(profile__role=role)
    else:
        role = ''
    layout_part = request.GET.get('part', '').strip() if module_name == 'layout' else ''
    if layout_part:
        module_data = module_data.filter(section_type=layout_part)
        title = f'{layout_part.replace("_", " ").title()} layout'
    status_choices = []
    model = CRUD_MODELS.get(module_name)
    if model is not None:
        try:
            status_field = model._meta.get_field('status')
        except FieldDoesNotExist:
            status = ''
        else:
            status_choices = status_field.choices
            if status:
                module_data = module_data.filter(status=status)
    paginator = Paginator(module_data, 25)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(request, 'admin/modules/module.html', {
        'title': title,
        'description': description,
        'module_name': module_name,
        'records': page_obj.object_list,
        'page_obj': page_obj,
        'query': query,
        'selected_status': status,
        'status_choices': status_choices,
        'role_choices': role_choices,
        'selected_role': role,
        'can_edit': module_name in CRUD_MODELS,
        'admin_modules': ADMIN_MODULES,
        'admin_nav_sections': ADMIN_NAV_SECTIONS,
        'active_module': module_name,
    })


@staff_member_required
def verify_user_phone(request, pk):
    if request.method == 'POST':
        user = get_object_or_404(get_user_model(), pk=pk)
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.is_phone_verified = True
        profile.save(update_fields=['is_phone_verified'])
        AuditLog.objects.create(actor=request.user, action='Verified phone', object_type='User', object_id=str(user.pk))
    return redirect('admin_module', module_name='users')


@staff_member_required
def storefront_add(request):
    form = StorefrontCatalogChoiceForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        return redirect(
            'admin_module_add',
            module_name=form.cleaned_data['catalog'],
        )
    return render(request, 'admin/modules/storefront_catalog_choice.html', {
        'title': 'Add a storefront item',
        'form': form,
        'admin_modules': ADMIN_MODULES,
        'admin_nav_sections': ADMIN_NAV_SECTIONS,
        'active_module': 'storefront-add',
    })


@staff_member_required
def module_edit(request, module_name, pk=None):
    if module_name == 'users':
        user_model = get_user_model()
        instance = get_object_or_404(user_model, pk=pk) if pk else user_model()
        form = AdminUserForm(request.POST or None, instance=instance)
        if not pk and request.method != 'POST':
            requested_role = request.GET.get('role', '')
            if requested_role in dict(UserProfile.ROLE_CHOICES):
                form.initial['role'] = requested_role
        if request.method == 'POST' and form.is_valid():
            saved_record = form.save()
            AuditLog.objects.create(actor=request.user, action='Updated' if pk else 'Created', object_type='User', object_id=str(saved_record.pk))
            return redirect('admin_module', module_name='users')
        return render(request, 'admin/modules/module_form.html', {'title': MODULE_CONFIG[module_name][0], 'module_name': module_name, 'form': form, 'record': instance if pk else None, 'admin_modules': ADMIN_MODULES, 'admin_nav_sections': ADMIN_NAV_SECTIONS, 'active_module': module_name})
    model = CRUD_MODELS.get(module_name)
    if model is None:
        from django.http import Http404
        raise Http404('This module does not support editing.')
    if module_name == 'branding' and not pk:
        from django.http import Http404
        raise Http404('Choose the header or banner record to edit.')
    instance = get_object_or_404(model, pk=pk) if pk else None
    fields = [field.name for field in model._meta.fields if field.editable and field.name not in {'id', 'created_at', 'updated_at'}]
    if module_name == 'download-requests':
        fields = [
            field for field in fields
            if field not in {'delivery_channel', 'delivery_target', 'permissions'}
        ]
    if module_name == 'notifications':
        fields = ['title', 'body', 'user']
    if module_name == 'devices':
        fields = [
            'title', 'machine_type', 'brand', 'model', 'processor', 'ram',
            'storage', 'description', 'specifications', 'condition', 'price',
            'stock_quantity', 'is_available', 'is_sold', 'location', 'image', 'image_url',
            'image_display_style', 'action_url', 'is_published',
        ]
    elif module_name == 'repairs':
        fields = [
            'title', 'repair_type', 'device_types', 'description',
            'starting_price', 'turnaround', 'is_available', 'location',
            'image', 'image_url', 'image_display_style', 'action_url', 'is_published',
        ]
    elif module_name == 'digital-listings':
        fields = [
            'title', 'listing_type', 'category', 'description', 'price',
            'stock_quantity', 'is_available', 'location', 'image', 'image_url',
            'image_display_style', 'action_url', 'is_published',
        ]
    if module_name == 'branding':
        fields = ['section_type', 'title', 'description', 'image', 'is_active', 'sort_order', 'content']
    if module_name == 'dashboard-ads':
        fields = [
            'title', 'body', 'audience_roles', 'button_label', 'button_url',
            'starts_at', 'ends_at', 'is_published',
        ]
    if module_name == 'proposals':
        fields.extend(field.name for field in model._meta.many_to_many)
    form_class = modelform_factory(model, fields=fields)
    if module_name == 'notifications':
        base_form_class = form_class

        class InPortalNotificationAdminForm(base_form_class):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.fields['title'].label = 'Message title'
                self.fields['body'].label = 'Message'
                self.fields['body'].widget = forms.Textarea(attrs={'rows': 6})
                self.fields['body'].help_text = (
                    'Visible in the portal notification center only. Email, SMS, '
                    'and push delivery are not configured.'
                )
                self.fields['user'].required = False
                self.fields['user'].label = 'Recipient'
                self.fields['user'].help_text = (
                    'Choose one account for a private message, or leave this blank '
                    'to notify all portal users.'
                )

        form_class = InPortalNotificationAdminForm
    elif module_name == 'branding':
        base_form_class = form_class

        class BrandingAdminForm(base_form_class):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.fields['section_type'].choices = [
                    choice for choice in SiteSection.SECTION_TYPES
                    if choice[0] in {'header', 'banner'}
                ]
                self.fields['section_type'].disabled = True
                self.fields['content'].widget = forms.HiddenInput()
                self.initial['content'] = ''
                self.fields['image'].help_text = 'Upload a JPG, PNG, GIF, or WEBP file up to 50 MB.'

        form_class = BrandingAdminForm
    elif module_name == 'proposals':
        base_form_class = form_class

        class ProjectProposalAdminForm(base_form_class):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                status_field = self.fields['status']
                if self.instance and self.instance.pk:
                    allowed_statuses = {self.instance.status} | allowed_proposal_transitions(self.instance.status)
                    status_field.choices = [
                        choice for choice in ProjectProposal.STATUS_CHOICES
                        if choice[0] in allowed_statuses
                    ]
                else:
                    status_field.initial = 'submitted'
                    status_field.disabled = True
                self.fields['assigned_to'].queryset = get_user_model().objects.filter(
                    Q(is_staff=True)
                    | Q(profile__role__in=['super_admin', 'assistant_admin']),
                    is_active=True,
                ).distinct()
                self.fields['expected_completion_date'].widget = forms.DateInput(attrs={'type': 'date'})
                self.fields['services'].required = False

        form_class = ProjectProposalAdminForm
    elif module_name == 'documents':
        base_form_class = form_class

        class WorkDocumentAdminForm(base_form_class):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.fields['proposal'].help_text = (
                    'Optional: link this private file to the request it fulfills. '
                    'The selected request must belong to the selected user.'
                )

            def clean(self):
                cleaned_data = super().clean()
                proposal = cleaned_data.get('proposal')
                owner = cleaned_data.get('owner')
                if proposal and owner and proposal.user_id != owner.pk:
                    self.add_error(
                        'owner',
                        'The assigned user must own the selected project request.',
                    )
                return cleaned_data

        form_class = WorkDocumentAdminForm
    elif module_name == 'payments':
        base_form_class = form_class

        class ProposalPaymentAdminForm(base_form_class):
            def clean(self):
                cleaned_data = super().clean()
                proposal = cleaned_data.get('proposal')
                if proposal is None:
                    return cleaned_data
                if cleaned_data.get('project') or cleaned_data.get('download_request'):
                    self.add_error('proposal', 'A booking payment cannot also belong to a project or document request.')
                if cleaned_data.get('user') != proposal.user:
                    self.add_error('user', 'The payment user must own the selected booking.')
                if cleaned_data.get('amount') != proposal.price:
                    self.add_error('amount', 'The payment amount must match the administrator-approved booking price.')
                if self.instance and self.instance.pk and self.instance.status == 'paid' and cleaned_data.get('status') != 'paid':
                    self.add_error('status', 'A confirmed booking payment cannot be downgraded; use a verified refund workflow.')
                if cleaned_data.get('status') == 'paid' and (
                    not self.instance.pk or self.instance.status != 'paid'
                ):
                    if proposal.status != 'awaiting_payment':
                        self.add_error('status', 'The booking must be awaiting payment before confirmation.')
                    deliverable_exists = any(
                        document.file and document.file.storage.exists(document.file.name)
                        for document in WorkDocument.objects.filter(
                            proposal=proposal,
                            progress_status='completed',
                            status='active',
                        )
                    )
                    if not deliverable_exists:
                        self.add_error('status', 'A completed private deliverable is required before payment confirmation.')
                return cleaned_data

        form_class = ProposalPaymentAdminForm
    if module_name == 'media':
        base_form_class = form_class

        class MediaAssetAdminForm(base_form_class):
            source = forms.ChoiceField(
                choices=(('upload', 'Upload a video file'), ('external', 'Use an external URL')),
                widget=forms.RadioSelect,
                label='Video source',
                help_text='Choose one source for this video or livestream.',
                required=False,
            )

            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.initial['source'] = 'external' if self.instance and self.instance.external_url and not self.instance.file else 'upload'

            def clean(self):
                cleaned_data = super().clean()
                if cleaned_data.get('media_type') == 'livestream' and not cleaned_data.get('live_ends_at'):
                    self.add_error('live_ends_at', 'Set when this livestream should end.')
                if cleaned_data.get('media_type') in {'audio', 'image', 'document', 'flyer'}:
                    if not cleaned_data.get('file') and not (self.instance and self.instance.file):
                        self.add_error('file', 'Choose an uploaded file for this media type.')
                    cleaned_data['external_url'] = ''
                    return cleaned_data
                source = cleaned_data.get('source') or ('external' if cleaned_data.get('external_url') else 'upload')
                if source == 'upload':
                    if not cleaned_data.get('file') and not (self.instance and self.instance.file):
                        self.add_error('file', 'Choose a video file or select external URL.')
                    cleaned_data['external_url'] = ''
                elif source == 'external':
                    if not cleaned_data.get('external_url'):
                        self.add_error('external_url', 'Enter an external video or livestream URL.')
                    cleaned_data['file'] = False
                return cleaned_data

        form_class = MediaAssetAdminForm
    elif module_name == 'content':
        base_form_class = form_class

        class AnnouncementAdminForm(base_form_class):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.fields.pop('body', None)

            def clean(self):
                cleaned_data = super().clean()
                cleaned_data['body'] = ''
                if not cleaned_data.get('attachment') and not (self.instance and self.instance.attachment):
                    self.add_error('attachment', 'Choose a picture or PDF file for this advancement.')
                return cleaned_data

        form_class = AnnouncementAdminForm
    elif module_name == 'dashboard-ads':
        base_form_class = form_class
        targetable_role_choices = [
            choice for choice in UserProfile.ROLE_CHOICES
            if choice[0] == 'employment'
        ]

        class DashboardAdvertisementAdminForm(base_form_class):
            audience_roles = forms.MultipleChoiceField(
                choices=targetable_role_choices,
                required=False,
                widget=forms.CheckboxSelectMultiple,
                help_text='Leave Employment unchecked to show this ad to all Employment users.',
            )

            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.initial['audience_roles'] = (
                    self.instance.audience_roles if self.instance and self.instance.pk else []
                )
                self.fields['starts_at'].widget = forms.DateTimeInput(
                    format='%Y-%m-%dT%H:%M',
                    attrs={'type': 'datetime-local'},
                )
                self.fields['ends_at'].widget = forms.DateTimeInput(
                    format='%Y-%m-%dT%H:%M',
                    attrs={'type': 'datetime-local'},
                )
                self.fields['is_published'].help_text = (
                    'Only published ads within their schedule can appear in the Employment dashboard.'
                )

        form_class = DashboardAdvertisementAdminForm
    elif module_name in {'devices', 'repairs', 'digital-listings'}:
        base_form_class = form_class

        class StorefrontListingAdminForm(base_form_class):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.fields['image'].required = False
                self.fields['image'].help_text = (
                    'Upload a JPG, PNG, GIF, or WEBP image, or use the image URL below.'
                )
                self.fields['image_url'].help_text = (
                    'Use a direct image URL if you are not uploading a file. '
                    'At least one image source is required.'
                )
                self.fields['description'].widget = forms.Textarea(
                    attrs={'rows': 3, 'maxlength': 500}
                )
                self.fields['description'].help_text = (
                    'Keep this public description to 500 characters or fewer.'
                )
                if module_name == 'devices':
                    self.fields['description'].required = True
                    self.fields['is_sold'].help_text = (
                        'Sold devices are automatically marked unavailable and set to zero stock.'
                    )

            def clean_description(self):
                description = self.cleaned_data.get('description', '')
                if len(description) > 500 and (
                    not self.instance.pk
                    or description != self.instance.description
                ):
                    raise forms.ValidationError(
                        'Keep the public description to 500 characters or fewer.'
                    )
                return description

            def clean(self):
                cleaned_data = super().clean()
                image = cleaned_data.get('image')
                image_url = cleaned_data.get('image_url')
                has_existing_image = bool(
                    self.instance.pk and self.instance.image
                )
                if image is False:
                    has_existing_image = False
                elif image:
                    has_existing_image = True
                if not image_url and not has_existing_image:
                    self.add_error(
                        'image_url',
                        'Upload an image or enter an image URL.',
                    )
                if module_name == 'devices' and cleaned_data.get('is_sold'):
                    cleaned_data['is_available'] = False
                    cleaned_data['stock_quantity'] = 0
                return cleaned_data

        form_class = StorefrontListingAdminForm
    form = form_class(request.POST or None, request.FILES or None, instance=instance)
    if module_name == 'notifications' and instance is None and request.GET.get('user'):
        recipient = get_object_or_404(
            get_user_model(),
            pk=request.GET['user'],
        )
        form.initial['user'] = recipient.pk
    if module_name == 'services' and instance is None and request.GET.get('category'):
        form.initial['category'] = request.GET.get('category')
    if request.method == 'POST' and form.is_valid():
        if module_name == 'proposals' and instance:
            try:
                saved_record = update_proposal(
                    instance.pk,
                    actor=request.user,
                    values=form.cleaned_data,
                )
            except ValidationError as error:
                form.add_error('status', error)
                return render(request, 'admin/modules/module_form.html', {
                    'title': MODULE_CONFIG[module_name][0],
                    'module_name': module_name,
                    'form': form,
                    'record': instance,
                    'admin_modules': ADMIN_MODULES,
                    'admin_nav_sections': ADMIN_NAV_SECTIONS,
                    'active_module': module_name,
                })
        else:
            try:
                if model is Payment:
                    with transaction.atomic():
                        saved_record = _save_admin_record(form, model, instance, request.user)
                else:
                    saved_record = _save_admin_record(form, model, instance, request.user)
            except ValidationError as error:
                form.add_error(None, error)
                return render(request, 'admin/modules/module_form.html', {
                    'title': MODULE_CONFIG[module_name][0],
                    'module_name': module_name,
                    'form': form,
                    'record': instance,
                    'admin_modules': ADMIN_MODULES,
                    'admin_nav_sections': ADMIN_NAV_SECTIONS,
                    'active_module': module_name,
                })
            AuditLog.objects.create(
                actor=request.user,
                action='Updated' if instance else 'Created',
                object_type=model.__name__,
                object_id=str(saved_record.pk),
            )
        return redirect('admin_module', module_name=module_name)
    title = MODULE_CONFIG[module_name][0]
    return render(request, 'admin/modules/module_form.html', {'title': title, 'module_name': module_name, 'form': form, 'record': instance, 'admin_modules': ADMIN_MODULES, 'admin_nav_sections': ADMIN_NAV_SECTIONS, 'active_module': module_name})


@staff_member_required
@require_POST
def mark_device_sold(request, pk):
    device = get_object_or_404(DeviceListing, pk=pk)
    if device.is_sold:
        messages.info(request, f'{device.title} is already marked as sold.')
    else:
        DeviceListing.objects.filter(pk=device.pk).update(
            is_sold=True,
            is_available=False,
            stock_quantity=0,
        )
        AuditLog.objects.create(
            actor=request.user,
            action='Marked device as sold',
            object_type='DeviceListing',
            object_id=str(device.pk),
        )
        messages.success(request, f'{device.title} is now marked as sold.')
    return redirect('admin_module', module_name='devices')


@staff_member_required
def proposal_attachment_download(request, pk, attachment_pk):
    attachment = get_object_or_404(
        ProjectProposalAttachment.objects.select_related('proposal'),
        pk=attachment_pk,
        proposal_id=pk,
    )
    if not attachment.file:
        raise Http404('This request attachment is unavailable.')
    try:
        file_handle = attachment.file.open('rb')
    except (FileNotFoundError, SuspiciousFileOperation) as error:
        raise Http404('The request attachment could not be found.') from error
    return FileResponse(
        file_handle,
        as_attachment=True,
        filename=os.path.basename(attachment.file.name),
    )


@staff_member_required
def module_delete(request, module_name, pk):
    if module_name == 'users':
        instance = get_user_model().objects.filter(pk=pk).first()
        if instance is None:
            messages.warning(request, 'That user record no longer exists.')
            return redirect('admin_module', module_name='users')
        if instance.pk == request.user.pk:
            messages.error(request, 'You cannot delete the account currently controlling the administration center.')
            return redirect('admin_module', module_name='users')
        if request.method == 'POST':
            AuditLog.objects.create(actor=request.user, action='Deleted', object_type='User', object_id=str(instance.pk))
            instance.delete()
            return redirect('admin_module', module_name='users')
        return render(request, 'admin/modules/module_delete.html', {'title': MODULE_CONFIG[module_name][0], 'module_name': module_name, 'record': instance, 'admin_modules': ADMIN_MODULES, 'admin_nav_sections': ADMIN_NAV_SECTIONS, 'active_module': module_name})
    model = CRUD_MODELS.get(module_name)
    if model is None:
        from django.http import Http404
        raise Http404('This module does not support deletion.')
    instance = model.objects.filter(pk=pk).first()
    if instance is None:
        messages.warning(request, 'That record no longer exists. The list has been refreshed.')
        return redirect('admin_module', module_name=module_name)
    if request.method == 'POST':
        try:
            instance.delete()
        except ProtectedError:
            if module_name != 'categories':
                raise
            messages.error(
                request,
                'This job area still has jobs assigned to it. Move those jobs to another area before deleting it.',
            )
            return redirect('admin_module', module_name=module_name)
        AuditLog.objects.create(actor=request.user, action='Deleted', object_type=model.__name__, object_id=str(instance.pk))
        return redirect('admin_module', module_name=module_name)
    return render(request, 'admin/modules/module_delete.html', {'title': MODULE_CONFIG[module_name][0], 'module_name': module_name, 'record': instance, 'admin_modules': ADMIN_MODULES, 'admin_nav_sections': ADMIN_NAV_SECTIONS, 'active_module': module_name})


@staff_member_required
def dashboard(request):
    if request.method == 'POST':
        part = request.POST.get('part')
        theme = request.POST.get('theme')
        valid_parts = {choice[0] for choice in StylePreference.PART_CHOICES}
        valid_themes = {choice[0] for choice in StylePreference.THEME_CHOICES}
        if part in valid_parts and theme in valid_themes:
            StylePreference.objects.update_or_create(part=part, defaults={'theme': theme})
            AuditLog.objects.create(actor=request.user, action='Changed portal theme', object_type='StylePreference', object_id=part)
        return redirect('admin_dashboard')
    user_model = get_user_model()
    today_start = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
    total_users = user_model.objects.count()
    active_users = user_model.objects.filter(is_active=True).count()
    revenue = Payment.objects.filter(status='paid').aggregate(total=Sum('amount'))['total'] or 0
    role_counts = dict(UserProfile.objects.values_list('role').annotate(total=Count('id')))
    style_preferences = dict(StylePreference.objects.values_list('part', 'theme'))
    style_part_rows = [
        (part, label, style_preferences.get(part, 'theme-1'))
        for part, label in StylePreference.PART_CHOICES
    ]
    role_grants = [
        {
            'key': role,
            'label': details['label'],
            'access': details['access'],
            'responsibilities': details['responsibilities'],
            'can_write': role == 'super_admin',
        }
        for role, details in ROLE_RESPONSIBILITIES.items()
    ]
    app_part_sections = [
        {
            'title': section['title'],
            'description': section['description'],
            'modules': [
                {
                    'slug': module_key,
                    'title': module_title,
                    'description': (
                        MODULE_CONFIG[module_key][1]
                        if module_key in MODULE_CONFIG
                        else 'Choose one of the three public catalog types before adding a listing.'
                    ),
                    'action_label': (
                        'Manage records' if module_key in CRUD_MODELS
                        else 'Add a listing' if module_key == 'storefront-add'
                        else 'Review & assign' if module_key == 'roles'
                        else 'Review requests' if module_key == 'view-requests'
                        else 'View only'
                    ),
                }
                for module_key, module_title in section['modules']
            ],
        }
        for section in ADMIN_NAV_SECTIONS
    ]
    operations_metrics = [
        {
            'title': 'Accounts awaiting approval',
            'value': UserProfile.objects.filter(is_approved=False).count(),
            'module': 'users',
        },
        {
            'title': 'Project requests to review',
            'value': ProjectProposal.objects.filter(status__in=['submitted', 'under_review']).count(),
            'module': 'proposals',
        },
        {
            'title': 'Work in progress',
            'value': WorkDocument.objects.filter(status='active', progress_status='in_progress').count(),
            'module': 'documents',
        },
        {
            'title': 'Completed work',
            'value': WorkDocument.objects.filter(status='active', progress_status='completed').count(),
            'module': 'documents',
        },
        {
            'title': 'Payments awaiting review',
            'value': Payment.objects.filter(status='pending').count(),
            'module': 'payments',
        },
        {
            'title': 'Download requests awaiting payment or processing',
            'value': DownloadRequest.objects.filter(status__in=['payment_required', 'pending']).count(),
            'module': 'download-requests',
        },
        {
            'title': 'Active protected documents',
            'value': WorkDocument.objects.filter(status='active').count(),
            'module': 'documents',
        },
        {
            'title': 'View requests awaiting review',
            'value': DocumentViewRequest.objects.filter(status='pending').count(),
            'module': 'view-requests',
        },
        {
            'title': 'Access-code download uses recorded',
            'value': AccessCode.objects.aggregate(total=Sum('download_count'))['total'] or 0,
            'module': 'access-codes',
        },
    ]
    return render(request, 'admin/dashboard/dashboard.html', {
        'category_count': Category.objects.count(),
        'service_count': Service.objects.count(),
        'project_count': Project.objects.count(),
        'active_users': active_users,
        'today_users': user_model.objects.filter(date_joined__gte=today_start).count(),
        'today_payments': Payment.objects.filter(created_at__gte=today_start).count(),
        'today_proposals': ProjectProposal.objects.filter(created_at__gte=today_start).count(),
        'job_count': Job.objects.count(),
        'payment_count': Payment.objects.filter(status='paid').count(),
        'recent_payments': Payment.objects.select_related('user', 'project').order_by('-created_at')[:8],
        'announcements': Announcement.objects.all()[:5],
        'recent_users': user_model.objects.order_by('-date_joined')[:6],
        'recent_jobs': Job.objects.select_related('employer').order_by('-created_at')[:6],
        'recent_media': MediaAsset.objects.order_by('-created_at')[:6],
        'upcoming_events': Event.objects.filter(starts_at__gte=timezone.now()).order_by('starts_at')[:6],
        'revenue': revenue,
        'unread_notifications': Notification.objects.filter(sent_at__isnull=True).count(),
        'admin_modules': ADMIN_MODULES,
        'admin_nav_sections': ADMIN_NAV_SECTIONS,
        'app_part_sections': app_part_sections,
        'operations_metrics': operations_metrics,
        'metric_groups': [
            ('Users', [
                ('Total registered', total_users),
                ('Active users', active_users),
                ('Inactive accounts', total_users - active_users),
                ('Job seekers', sum(
                    role_counts.get(role, 0)
                    for role in ('student', 'employment', 'freelancer', 'cybersecurity')
                )),
                ('Employers', EmployerProfile.objects.count()),
            ]),
            ('Jobs and applications', [
                ('Jobs posted', Job.objects.count()),
                ('Pending jobs', Job.objects.filter(status='pending').count()),
                ('Approved jobs', Job.objects.filter(status='approved').count()),
                ('Applications', JobApplication.objects.count()),
            ]),
            ('Payments', [
                ('Successful payments', Payment.objects.filter(status='paid').count()),
                ('Pending payments', Payment.objects.filter(status='pending').count()),
                ('Failed payments', Payment.objects.filter(status='failed').count()),
                ('Transactions', Payment.objects.count()),
                ('Total revenue', f'KES {revenue}'),
            ]),
            ('Content and activity', [
                ('Uploaded files', Project.objects.exclude(download_file='').count()),
                ('Videos', MediaAsset.objects.filter(media_type='video').count()),
                ('Livestreams', MediaAsset.objects.filter(media_type='livestream').count()),
                ('Events', Event.objects.count()),
                ('Reports', Report.objects.count()),
                ('Announcements', Announcement.objects.count()),
            ]),
        ],
        'approval_counts': {
            'users': user_model.objects.filter(is_active=True).count(),
            'employers': EmployerProfile.objects.filter(is_approved=False).count(),
            'jobs': Job.objects.filter(status='pending').count(),
            'media': MediaAsset.objects.filter(status='pending').count(),
            'events': Event.objects.filter(status='pending').count(),
            'reports': Report.objects.filter(status='new').count(),
            'payments': Payment.objects.filter(status='pending').count(),
            'view_requests': DocumentViewRequest.objects.filter(status='pending').count(),
        },
        'activity_logs': AuditLog.objects.select_related('actor').order_by('-created_at')[:8],
        'open_tickets': SupportTicket.objects.filter(status__in=['open', 'in_progress']).count(),
        'enabled_integrations': APIIntegration.objects.filter(is_enabled=True).count(),
        'latest_backup': BackupRecord.objects.order_by('-created_at').first(),
        'admin_overview_sidebar': True,
        'style_part_rows': style_part_rows,
        'style_themes': StylePreference.THEME_CHOICES,
        'role_grants': role_grants,
        'latest_media': MediaAsset.objects.order_by('-created_at')[:5],
        'latest_audit': AuditLog.objects.select_related('actor').order_by('-created_at')[:5],
    })
