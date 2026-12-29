from uuid import uuid4

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import SuspiciousFileOperation
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .dashboard_context import dashboard_template_context
from .models import AccessCode, AuditLog, DocumentComment, DocumentCommentReaction, DocumentDownload, DocumentViewRequest, DownloadRequest, Notification, Payment, WorkDocument
from .permissions import is_full_admin
from .verification import (
    clear_code_attempts,
    code_attempt_key,
    code_attempts_exceeded,
    record_failed_code_attempt,
)
from .workflow import update_proposal


def _active_document(pk, user):
    document = get_object_or_404(WorkDocument, pk=pk, status='active')
    if not is_full_admin(user) and document.owner_id != user.pk:
        raise Http404
    return document


def _active_document_access(document, user, request):
    if is_full_admin(user):
        return True, 'admin'
    access_code = AccessCode.objects.filter(document=document, user=user, is_active=True).order_by('-created_at').first()
    if (
        access_code
        and (not access_code.expires_at or access_code.expires_at > timezone.now())
        and request.session.get(f'document_access_{document.pk}') == access_code.pk
    ):
        return True, 'approved' if access_code.max_downloads > 0 else 'viewer'
    return False, 'none'


def direct_download_available(document, user):
    if is_full_admin(user):
        return True
    if (
        document.owner_id != user.pk
        or document.progress_status != 'completed'
        or document.download_price != 0
    ):
        return False
    proposal = document.proposal
    if proposal is None:
        return True
    return (
        proposal.price in (None, 0)
        and proposal.status in {'completed', 'delivered'}
    )


@login_required
def work_document_view(request, pk):
    document = _active_document(pk, request.user)
    dashboard_context = dashboard_template_context(request.user, active_section='documents')
    can_download_directly = direct_download_available(document, request.user)
    has_access, access_type = _active_document_access(document, request.user, request)
    if not has_access:
        view_request = DocumentViewRequest.objects.filter(
            document=document,
            user=request.user,
        ).order_by('-created_at').first()
        access_code = AccessCode.objects.filter(
            document=document,
            user=request.user,
            is_active=True,
        ).order_by('-created_at').first()
        access_code_required = bool(
            access_code
            and (not access_code.expires_at or access_code.expires_at > timezone.now())
            and request.session.get(f'document_access_{document.pk}') != access_code.pk
        )
        return render(request, 'documents/view.html', {
            **dashboard_context,
            'document': document,
            'comments': document.comments.none(),
            'can_request_view': not access_code_required,
            'access_code_required': access_code_required,
            'read_only': True,
            'view_request': view_request,
            'direct_download_available': can_download_directly,
        })

    is_admin = access_type == 'admin'
    read_only = access_type == 'viewer'
    if request.method == 'POST':
        message = request.POST.get('message', '').strip()
        if not message:
            messages.error(request, 'Write a comment before sending it.')
        else:
            DocumentComment.objects.create(document=document, user=request.user, message=message)
            AuditLog.objects.create(actor=request.user, action='Commented on document', object_type='WorkDocument', object_id=str(document.pk))
            messages.success(
                request,
                'Your reply was sent to the assigned user.' if is_admin else 'Your comment was sent to the administrator.',
            )
        return redirect('work_document_view', pk=document.pk)
    comments = document.comments.select_related('user').annotate(
        likes_count=Count('reactions', filter=Q(reactions__reaction='like')),
        dislikes_count=Count('reactions', filter=Q(reactions__reaction='dislike')),
    ).prefetch_related(
        Prefetch(
            'reactions',
            queryset=DocumentCommentReaction.objects.filter(user=request.user),
            to_attr='current_user_reactions',
        )
    )
    return render(request, 'documents/view.html', {
        **dashboard_context,
        'document': document,
        'comments': comments,
        'is_owner': is_admin,
        'read_only': read_only,
        'direct_download_available': can_download_directly,
        'download_request': DownloadRequest.objects.filter(
            document=document,
            user=request.user,
        ).order_by('-created_at').first(),
    })


@login_required
def request_document_view(request, pk):
    document = _active_document(pk, request.user)
    if request.method != 'POST':
        return redirect('work_document_view', pk=pk)

    has_access, _ = _active_document_access(document, request.user, request)
    if has_access:
        messages.info(request, 'You already have access to this work.')
        return redirect('work_document_view', pk=pk)

    access_code = AccessCode.objects.filter(
        document=document,
        user=request.user,
        is_active=True,
    ).order_by('-created_at').first()
    if access_code and (not access_code.expires_at or access_code.expires_at > timezone.now()):
        messages.info(request, 'Your access is approved. Enter the administrator-issued code to unlock this work.')
        return redirect('work_document_view', pk=pk)

    reason = request.POST.get('reason', '').strip()[:1000]
    view_request, created = DocumentViewRequest.objects.get_or_create(
        document=document,
        user=request.user,
        status='pending',
        defaults={'reason': reason},
    )
    if created:
        Notification.objects.create(
            title='New document view request',
            body=f'{request.user.username} requested view-only access to {document.title}.',
            audience='admin',
        )
        AuditLog.objects.create(
            actor=request.user,
            action='Requested document view',
            object_type='WorkDocument',
            object_id=str(document.pk),
        )
        messages.success(request, 'Your request was sent for administrator review. View access is not available until it is approved.')
    else:
        messages.info(request, 'Your view-only request is already waiting for administrator review.')
    return redirect('work_document_view', pk=pk)


@login_required
def request_document_download(request, pk):
    document = _active_document(pk, request.user)
    if request.method != 'POST':
        return redirect('work_document_view', pk=pk)
    if not document.file:
        messages.info(request, 'The administrator must attach the deliverable before you can request a download.')
        return redirect('work_document_view', pk=pk)
    if not is_full_admin(request.user) and document.progress_status != 'completed':
        messages.info(request, 'Download requests open after the administrator marks this work complete.')
        return redirect('work_document_view', pk=pk)
    if (
        document.proposal_id
        and document.proposal.price
        and document.proposal.price > 0
        and not Payment.objects.filter(
            proposal=document.proposal,
            user=request.user,
            status='paid',
        ).exists()
    ):
        messages.error(request, 'Submit and complete the booking payment before requesting a download.')
        return redirect('pay_for_proposal', pk=document.proposal_id)
    has_access, _ = _active_document_access(document, request.user, request)
    if not has_access:
        messages.error(request, 'Request and redeem view access before requesting a download.')
        return redirect('work_document_view', pk=pk)

    pending_request = DownloadRequest.objects.filter(
        document=document,
        user=request.user,
        status__in=['payment_required', 'pending'],
    ).first()
    active_download_code = AccessCode.objects.filter(
        document=document,
        user=request.user,
        is_active=True,
        max_downloads__gt=0,
    ).order_by('-created_at').first()
    if pending_request:
        messages.info(request, 'Your download request is already waiting for administrator review.')
        return redirect('work_document_view', pk=pk)
    if active_download_code and (
        not active_download_code.expires_at or active_download_code.expires_at > timezone.now()
    ) and active_download_code.download_count < active_download_code.max_downloads:
        messages.info(request, 'Download access is already approved. Enter the administrator-issued code to continue.')
        return redirect('work_document_view', pk=pk)

    DownloadRequest.objects.create(
        document=document,
        user=request.user,
        amount=document.download_price,
    )
    Notification.objects.create(title='New document download request', body=f'{request.user.username} requested access to {document.title}.', audience='admin')
    AuditLog.objects.create(actor=request.user, action='Requested document download', object_type='WorkDocument', object_id=str(document.pk))
    messages.info(request, 'Your download request was sent to the administrator. Payment is required only if this work has a fee.')
    return redirect('work_document_view', pk=pk)


@login_required
def download_work_document(request, pk):
    document = _active_document(pk, request.user)
    if not document.file:
        raise Http404('This document has no file attached.')
    if not is_full_admin(request.user) and document.progress_status != 'completed':
        messages.info(request, 'The administrator will enable downloading when this work is complete.')
        return redirect('work_document_view', pk=pk)
    direct_download = direct_download_available(document, request.user)
    if direct_download:
        try:
            file_handle = document.file.open('rb')
        except (FileNotFoundError, SuspiciousFileOperation) as error:
            raise Http404('The work document could not be found.') from error
        with transaction.atomic():
            DocumentDownload.objects.create(
                document=document,
                user=request.user,
                ip_address=request.META.get('REMOTE_ADDR') or None,
            )
            AuditLog.objects.create(
                actor=request.user,
                action='Downloaded assigned document',
                object_type='WorkDocument',
                object_id=str(document.pk),
            )
            if (
                document.proposal_id
                and document.owner_id == request.user.pk
                and document.proposal.status == 'completed'
            ):
                update_proposal(
                    document.proposal_id,
                    actor=request.user,
                    values={'status': 'delivered'},
                )
        return FileResponse(file_handle, as_attachment=True, filename=document.file.name.rsplit('/', 1)[-1])

    code = AccessCode.objects.filter(
        document=document,
        user=request.user,
        is_active=True,
    ).select_related('payment', 'payment__proposal').order_by('-created_at').first()
    redeemed_code_id = request.session.get(f'document_access_{document.pk}')
    if not code or code.max_downloads <= 0 or code.pk != redeemed_code_id or (code.expires_at and code.expires_at <= timezone.now()) or code.download_count >= code.max_downloads:
        messages.error(request, 'An active administrator access code is required before downloading.')
        return redirect('work_document_view', pk=pk)
    if document.proposal_id and document.proposal.price and document.proposal.price > 0:
        if (
            not code.payment_id
            or code.payment.status != 'paid'
            or code.payment.proposal_id != document.proposal_id
            or document.proposal.status not in {'access_authorized', 'delivered'}
        ):
            messages.error(request, 'Verified payment authorization is required before downloading this booking.')
            return redirect('work_document_view', pk=pk)
    try:
        file_handle = document.file.open('rb')
    except (FileNotFoundError, SuspiciousFileOperation) as error:
        raise Http404('The work document could not be found.') from error
    with transaction.atomic():
        code = AccessCode.objects.select_for_update().get(pk=code.pk)
        if (
            not code.is_active
            or code.download_count >= code.max_downloads
            or (code.expires_at and code.expires_at <= timezone.now())
        ):
            file_handle.close()
            messages.error(request, 'This access code has expired or reached its download limit.')
            return redirect('work_document_view', pk=pk)
        code.download_count += 1
        if code.download_count >= code.max_downloads:
            code.is_active = False
        code.save(update_fields=['download_count', 'is_active'])
        DocumentDownload.objects.create(
            document=document,
            user=request.user,
            payment=code.payment,
            ip_address=request.META.get('REMOTE_ADDR') or None,
        )
        AuditLog.objects.create(
            actor=request.user,
            action='Downloaded protected document',
            object_type='WorkDocument',
            object_id=str(document.pk),
        )
        if document.proposal_id and document.proposal.status == 'access_authorized':
            update_proposal(
                document.proposal_id,
                actor=request.user,
                values={'status': 'delivered'},
            )
    return FileResponse(file_handle, as_attachment=True, filename=document.file.name.rsplit('/', 1)[-1])


@login_required
def redeem_document_code(request, pk):
    document = _active_document(pk, request.user)
    if request.method != 'POST':
        return redirect('work_document_view', pk=pk)
    attempt_key = code_attempt_key('document', request.user.pk, document.pk)
    if code_attempts_exceeded(attempt_key):
        messages.error(request, 'Too many verification attempts. Wait 10 minutes before trying again.')
        return redirect('work_document_view', pk=pk)
    submitted_code = request.POST.get('code', '').strip()
    code = AccessCode.objects.filter(document=document, user=request.user, code=submitted_code, is_active=True).first()
    if not code or (code.expires_at and code.expires_at <= timezone.now()):
        record_failed_code_attempt(attempt_key)
        AuditLog.objects.create(
            actor=request.user,
            action='Rejected invalid document access code',
            object_type='WorkDocument',
            object_id=str(document.pk),
            result='denied',
        )
        messages.error(request, 'That access code is invalid or expired.')
    else:
        clear_code_attempts(attempt_key)
        request.session[f'document_access_{document.pk}'] = code.pk
        messages.success(request, 'Access code accepted. Approved document actions are now available.')
    return redirect('work_document_view', pk=pk)


@login_required
@require_POST
def react_to_document_comment(request, pk, comment_pk):
    document = _active_document(pk, request.user)
    has_access, _ = _active_document_access(document, request.user, request)
    if not has_access:
        messages.error(request, 'An approved, redeemed access code is required to react to comments.')
        return redirect('work_document_view', pk=pk)

    comment = get_object_or_404(DocumentComment, pk=comment_pk, document=document)
    reaction = request.POST.get('reaction', '')
    if reaction not in dict(DocumentCommentReaction.REACTION_CHOICES):
        messages.error(request, 'Choose Like or Dislike.')
        return redirect('work_document_view', pk=pk)

    current_reaction, created = DocumentCommentReaction.objects.get_or_create(
        comment=comment,
        user=request.user,
        defaults={'reaction': reaction},
    )
    if not created:
        if current_reaction.reaction == reaction:
            current_reaction.delete()
            messages.info(request, 'Your reaction was removed.')
        else:
            current_reaction.reaction = reaction
            current_reaction.save(update_fields=['reaction'])
            messages.success(request, 'Your reaction was updated.')
    else:
        messages.success(request, 'Your reaction was saved.')
    return redirect('work_document_view', pk=pk)


@login_required
def preview_work_document(request, pk):
    document = _active_document(pk, request.user)
    has_access, _ = _active_document_access(document, request.user, request)
    if not has_access:
        messages.error(request, 'An active access code is required before viewing this protected work.')
        return redirect('dashboard')
    if not document.file:
        raise Http404('This document has no file attached.')
    file_handle = document.file.open('rb')
    AuditLog.objects.create(
        actor=request.user,
        action='Previewed protected document',
        object_type='WorkDocument',
        object_id=str(document.pk),
    )
    response = FileResponse(file_handle, as_attachment=False, filename=document.file.name.rsplit('/', 1)[-1])
    response['Content-Disposition'] = f'inline; filename="{document.file.name.rsplit("/", 1)[-1]}"'
    return response