import json
import logging
import secrets

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import SuspiciousFileOperation
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import FileResponse, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from ...dashboard_context import dashboard_template_context
from ...models import AuditLog, Notification, Payment, Project, ProjectProposal, UserProfile, WorkDocument, make_payment_reference
from ...permissions import is_full_admin
from ...verification import (
    clear_code_attempts,
    code_attempt_key,
    code_attempts_exceeded,
    record_failed_code_attempt,
)
from ...workflow import update_proposal
from ..confirmation import confirm_mpesa_payment, record_mpesa_failure
from ..daraja import (
    DarajaError,
    callback_token_matches,
    daraja_is_configured,
    initiate_stk_push,
    normalize_phone_number,
    parse_callback,
    query_stk_push,
)


logger = logging.getLogger(__name__)


def _start_mpesa_checkout(request, payment):
    phone_number = request.POST.get('mpesa_phone_number', '').strip()
    if not phone_number:
        phone_number = UserProfile.objects.filter(user=request.user).values_list(
            'phone_number',
            flat=True,
        ).first() or ''
    try:
        normalized_phone = normalize_phone_number(phone_number)
        initiate_stk_push(payment, normalized_phone)
    except (ValueError, DarajaError) as error:
        logger.warning('M-Pesa checkout could not be started for payment %s: %s', payment.pk, error)
        messages.error(request, str(error))
        return False
    AuditLog.objects.create(
        actor=request.user,
        action='Started M-Pesa checkout',
        object_type='Payment',
        object_id=str(payment.pk),
        ip_address=request.META.get('REMOTE_ADDR') or None,
    )
    messages.info(
        request,
        'An M-Pesa payment prompt was sent to your phone. The payment remains pending until Safaricom confirms it.',
    )
    return True


@csrf_exempt
@require_POST
def mpesa_callback(request, token):
    if not callback_token_matches(token):
        return HttpResponse(status=404)
    try:
        payload = json.loads(request.body.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return HttpResponseBadRequest('Invalid callback JSON.')
    try:
        details = parse_callback(payload)
    except DarajaError:
        return HttpResponseBadRequest('Invalid M-Pesa callback.')

    payment = Payment.objects.filter(
        checkout_request_id=details['checkout_request_id'],
        merchant_request_id=details['merchant_request_id'],
    ).first()
    if payment is None:
        return HttpResponse(status=404)
    if payment.status == 'paid':
        if payment.mpesa_receipt_number == details['receipt_number']:
            return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Already processed.'})
        return JsonResponse({'ResultCode': 1, 'ResultDesc': 'Conflicting payment callback.'}, status=409)
    if payment.status != 'pending':
        return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Payment is already closed.'})

    try:
        provider_result = query_stk_push(payment)
        provider_result_code = int(provider_result['ResultCode'])
    except (DarajaError, KeyError, TypeError, ValueError) as error:
        logger.warning('Could not reconcile M-Pesa callback for payment %s: %s', payment.pk, error)
        return JsonResponse(
            {'ResultCode': 1, 'ResultDesc': 'Payment confirmation is awaiting server reconciliation.'},
            status=503,
        )
    if provider_result_code != details['result_code']:
        return JsonResponse(
            {'ResultCode': 1, 'ResultDesc': 'Provider status does not match the callback.'},
            status=503,
        )

    if details['result_code'] != 0:
        record_mpesa_failure(
            payment.pk,
            result_code=details['result_code'],
            result_description=details['result_description'],
        )
        return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Payment failure recorded.'})
    if details['amount'] is None or not details['receipt_number'] or not details['phone_number']:
        return HttpResponseBadRequest('Successful callback is missing transaction details.')
    try:
        callback_phone = normalize_phone_number(details['phone_number'])
        confirm_mpesa_payment(
            payment.pk,
            result_code=details['result_code'],
            result_description=details['result_description'],
            receipt_number=details['receipt_number'],
            callback_amount=details['amount'],
            callback_phone=callback_phone,
        )
    except ValueError as error:
        return HttpResponseBadRequest(str(error))
    except ValidationError as error:
        return JsonResponse({'ResultCode': 1, 'ResultDesc': error.messages[0]}, status=409)
    except IntegrityError:
        logger.exception('M-Pesa receipt conflicted while confirming payment %s', payment.pk)
        return JsonResponse({'ResultCode': 1, 'ResultDesc': 'Transaction receipt has already been processed.'}, status=409)
    return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Payment verified.'})


def _require_project_download(request, project):
    if project.has_download_file and (project.download_ready or is_full_admin(request.user)):
        return True
    messages.info(
        request,
        'This project is not available for download until the administrator marks its deliverable complete.'
        if project.has_download_file
        else 'This project is not currently available for download.',
    )
    return False


def _redirect_for_unavailable_project(request, pk):
    if is_full_admin(request.user):
        return redirect('project_detail', pk=pk)
    return redirect('dashboard')


@login_required
def pay_for_project(request, pk):
    project = get_object_or_404(Project, pk=pk)
    if not _require_project_download(request, project):
        return _redirect_for_unavailable_project(request, pk)
    if not project.is_paid:
        return redirect('download_project', pk=pk)
    payment = Payment.objects.filter(user=request.user, project=project).first()
    if payment and payment.status == 'paid':
        if payment.access_code:
            messages.info(request, 'Payment is already confirmed. Enter your access code from the project page.')
        else:
            messages.info(request, 'Payment is confirmed. An administrator still needs to issue your access code.')
        return redirect('project_detail', pk=pk)
    if request.method == 'POST':
        payment_method = request.POST.get('payment_method', 'manual').strip()
        if payment_method not in {'manual', 'mpesa'}:
            messages.error(request, 'Choose a valid payment method.')
            return redirect('pay_for_project', pk=pk)
        if payment_method == 'mpesa' and not daraja_is_configured():
            messages.error(request, 'M-Pesa is not configured. Use the manual payment option or contact the administrator.')
            return redirect('pay_for_project', pk=pk)
        channel = request.POST.get('code_delivery_channel', 'email').strip()
        if channel not in dict(Payment.CODE_DELIVERY_CHANNEL_CHOICES):
            messages.error(request, 'Choose a valid code delivery preference.')
            return redirect('pay_for_project', pk=pk)

        phone_number = UserProfile.objects.filter(user=request.user).values_list(
            'phone_number',
            flat=True,
        ).first() or ''
        if channel == 'email':
            delivery_target = request.user.email.strip()
        elif channel in {'whatsapp', 'sms'}:
            delivery_target = phone_number.strip()
        else:
            delivery_target = request.POST.get('code_delivery_target', '').strip()[:255]
        if not delivery_target:
            messages.error(request, 'Add a contact address or phone number for the selected delivery method.')
            return redirect('pay_for_project', pk=pk)

        payment, created = Payment.objects.get_or_create(
            user=request.user,
            project=project,
            defaults={
                'reference': make_payment_reference(),
                'amount': project.price,
                'status': 'pending',
                'code_delivery_channel': channel,
                'code_delivery_target': delivery_target,
            },
        )
        if not created and payment.status == 'paid':
            messages.success(request, 'Your payment has already been confirmed. Enter your access code from the project page.')
            return redirect('project_detail', pk=pk)
        if not created and payment.status in {'failed', 'cancelled'}:
            payment.reference = make_payment_reference()
            payment.amount = project.price
            payment.status = 'pending'
            payment.access_code = ''
            payment.code_verified_at = None
            payment.checkout_request_id = None
            payment.merchant_request_id = None
            payment.mpesa_phone_number = ''
            payment.mpesa_request_started_at = None
            payment.mpesa_receipt_number = ''
            payment.result_code = None
            payment.result_description = ''
            payment.code_delivery_channel = channel
            payment.code_delivery_target = delivery_target
            payment.save(update_fields=[
                'reference',
                'amount',
                'status',
                'access_code',
                'code_verified_at',
                'checkout_request_id',
                'merchant_request_id',
                'mpesa_phone_number',
                'mpesa_request_started_at',
                'mpesa_receipt_number',
                'result_code',
                'result_description',
                'code_delivery_channel',
                'code_delivery_target',
            ])
        if payment.mpesa_request_started_at:
            messages.info(
                request,
                'This M-Pesa checkout is still pending. Do not start another payment while its status is being confirmed.',
            )
            return redirect('pay_for_project', pk=pk)
        if payment_method == 'mpesa':
            _start_mpesa_checkout(request, payment)
            return redirect('pay_for_project', pk=pk)
        messages.info(request, 'Payment request submitted. An administrator must confirm payment and send your access code.')
        return redirect('project_detail', pk=pk)
    context = dashboard_template_context(request.user, active_section='project-payments')
    context['project'] = project
    context['payment'] = payment
    context['payment_amount'] = project.price
    context['payment_subject'] = project.title
    context['code_delivery_channels'] = Payment.CODE_DELIVERY_CHANNEL_CHOICES
    context['mpesa_enabled'] = daraja_is_configured()
    context['profile'] = UserProfile.objects.filter(user=request.user).first()
    return render(request, 'payment.html', context)


@login_required
def pay_for_proposal(request, pk):
    proposal = get_object_or_404(ProjectProposal, pk=pk, user=request.user)
    if proposal.status != 'awaiting_payment' or proposal.price is None or proposal.price <= 0:
        messages.error(request, 'This request is not ready for payment.')
        return redirect('dashboard')
    deliverable_exists = any(
        document.file and document.file.storage.exists(document.file.name)
        for document in WorkDocument.objects.filter(
            proposal=proposal,
            progress_status='completed',
            status='active',
        )
    )
    if not deliverable_exists:
        messages.error(request, 'The completed private deliverable is not available yet.')
        return redirect('dashboard')

    payment = Payment.objects.filter(user=request.user, proposal=proposal).first()
    if request.method == 'POST':
        if payment and payment.status == 'paid':
            messages.info(request, 'Payment is already confirmed for this request.')
            return redirect('dashboard')
        payment_method = request.POST.get('payment_method', 'manual').strip()
        if payment_method not in {'manual', 'mpesa'}:
            messages.error(request, 'Choose a valid payment method.')
            return redirect('pay_for_proposal', pk=pk)
        if payment_method == 'mpesa' and not daraja_is_configured():
            messages.error(request, 'M-Pesa is not configured. Use the manual payment option or contact the administrator.')
            return redirect('pay_for_proposal', pk=pk)
        channel = request.POST.get('code_delivery_channel', 'email').strip()
        if channel not in dict(Payment.CODE_DELIVERY_CHANNEL_CHOICES):
            messages.error(request, 'Choose a valid code delivery preference.')
            return redirect('pay_for_proposal', pk=pk)

        phone_number = UserProfile.objects.filter(user=request.user).values_list(
            'phone_number',
            flat=True,
        ).first() or ''
        if channel == 'email':
            delivery_target = request.user.email.strip()
        elif channel in {'whatsapp', 'sms'}:
            delivery_target = phone_number.strip()
        else:
            delivery_target = request.POST.get('code_delivery_target', '').strip()[:255]
        if not delivery_target:
            messages.error(request, 'Add a contact address or phone number for the selected delivery method.')
            return redirect('pay_for_proposal', pk=pk)

        with transaction.atomic():
            payment, created = Payment.objects.get_or_create(
                user=request.user,
                proposal=proposal,
                defaults={
                    'reference': make_payment_reference(),
                    'amount': proposal.price,
                    'status': 'pending',
                    'code_delivery_channel': channel,
                    'code_delivery_target': delivery_target,
                },
            )
            if not created and payment.status in {'failed', 'cancelled'}:
                payment.reference = make_payment_reference()
                payment.amount = proposal.price
                payment.status = 'pending'
                payment.access_code = ''
                payment.code_verified_at = None
                payment.checkout_request_id = None
                payment.merchant_request_id = None
                payment.mpesa_phone_number = ''
                payment.mpesa_request_started_at = None
                payment.mpesa_receipt_number = ''
                payment.result_code = None
                payment.result_description = ''
                payment.code_delivery_channel = channel
                payment.code_delivery_target = delivery_target
                payment.save(update_fields=[
                    'reference',
                    'amount',
                    'status',
                    'access_code',
                    'code_verified_at',
                    'checkout_request_id',
                    'merchant_request_id',
                    'mpesa_phone_number',
                    'mpesa_request_started_at',
                    'mpesa_receipt_number',
                    'result_code',
                    'result_description',
                    'code_delivery_channel',
                    'code_delivery_target',
                ])
                created = True
            elif not created and payment.mpesa_request_started_at:
                messages.info(request, 'This M-Pesa checkout is still pending. Do not start another payment while its status is being confirmed.')
                return redirect('pay_for_proposal', pk=pk)
            elif not created and payment_method == 'manual':
                messages.info(request, 'A payment request is already waiting for administrator verification.')
                return redirect('dashboard')
            if created:
                Notification.objects.create(
                    title='New booking payment request',
                    body=f'{request.user.username} submitted payment request {payment.reference} for ticket {proposal.ticket_reference}.',
                    audience='admin',
                )
                AuditLog.objects.create(
                    actor=request.user,
                    action='Submitted booking payment request',
                    object_type='Payment',
                    object_id=str(payment.pk),
                    ip_address=request.META.get('REMOTE_ADDR') or None,
                )
        if payment_method == 'mpesa':
            _start_mpesa_checkout(request, payment)
            return redirect('pay_for_proposal', pk=pk)
        messages.success(request, 'Your payment request is pending administrator verification.')
        return redirect('dashboard')

    context = dashboard_template_context(request.user, active_section='project-payments')
    context.update({
        'proposal': proposal,
        'payment': payment,
        'payment_amount': proposal.price,
        'payment_subject': proposal.title,
        'code_delivery_channels': Payment.CODE_DELIVERY_CHANNEL_CHOICES,
        'mpesa_enabled': daraja_is_configured(),
        'profile': UserProfile.objects.filter(user=request.user).first(),
    })
    return render(request, 'payment.html', context)


@login_required
@require_POST
def redeem_project_code(request, pk):
    project = get_object_or_404(Project, pk=pk)
    if not _require_project_download(request, project):
        return _redirect_for_unavailable_project(request, pk)
    payment = Payment.objects.filter(user=request.user, project=project).first()
    if not payment or payment.status != 'paid' or not payment.access_code:
        messages.error(request, 'Payment must be confirmed and an administrator-issued code must be available first.')
        return redirect('project_detail', pk=pk)

    attempt_key = code_attempt_key('project', request.user.pk, project.pk)
    if code_attempts_exceeded(attempt_key):
        messages.error(request, 'Too many verification attempts. Wait 10 minutes before trying again.')
        return redirect('project_detail', pk=pk)
    submitted_code = request.POST.get('access_code', '').strip()
    if not submitted_code or not secrets.compare_digest(
        submitted_code.encode('utf-8'),
        payment.access_code.encode('utf-8'),
    ):
        record_failed_code_attempt(attempt_key)
        AuditLog.objects.create(
            actor=request.user,
            action='Rejected invalid project access code',
            object_type='Project',
            object_id=str(project.pk),
            result='denied',
        )
        messages.error(request, 'That access code is invalid. Check the code sent by the administrator and try again.')
        return redirect('project_detail', pk=pk)

    clear_code_attempts(attempt_key)
    if payment.code_verified_at is None:
        payment.code_verified_at = timezone.now()
        payment.save(update_fields=['code_verified_at'])
        AuditLog.objects.create(
            actor=request.user,
            action='Verified project access code',
            object_type='Project',
            object_id=str(project.pk),
        )
    return redirect('download_project', pk=pk)


@login_required
def download_project(request, pk):
    project = get_object_or_404(Project, pk=pk)
    if not _require_project_download(request, project):
        return _redirect_for_unavailable_project(request, pk)
    project_admin = is_full_admin(request.user)
    payment = Payment.objects.filter(user=request.user, project=project).order_by('-created_at').first()

    if project.is_paid and not project_admin:
        if not payment or payment.status != 'paid':
            messages.error(request, 'Complete payment before downloading this deliverable.')
            return redirect('pay_for_project', pk=pk)
        if not payment.access_code:
            messages.info(request, 'Payment is confirmed. An administrator still needs to issue your access code.')
            return redirect('project_detail', pk=pk)
        if payment.code_verified_at is None:
            messages.info(request, 'Enter the access code sent by the administrator before downloading.')
            return redirect('project_detail', pk=pk)

    try:
        file_handle = project.download_file.open('rb')
    except (FileNotFoundError, SuspiciousFileOperation):
        messages.error(
            request,
            'This project deliverable is temporarily unavailable. Please contact the administrator.',
        )
        return redirect('project_detail', pk=pk)
    return FileResponse(
        file_handle,
        as_attachment=True,
        filename=project.download_file.name.rsplit('/', 1)[-1],
    )
