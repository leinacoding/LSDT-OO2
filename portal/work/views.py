import os

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import SuspiciousFileOperation
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..models import (
    DashboardAdvertisement,
    DashboardAdvertisementDismissal,
    EmployerProfile,
    Job,
    JobApplication,
    PortfolioItem,
    UserProfile,
    WorkProfile,
)
from ..permissions import is_full_admin
from .forms import EmployerProfileForm, JobPostForm, PortfolioItemForm, WorkProfileForm


JOB_SEEKER_ROLES = {'freelancer', 'employment', 'student', 'cybersecurity'}
JOB_POSTER_ROLES = {'client', 'advertiser'}


def _account_profile(user):
    profile, _ = UserProfile.objects.get_or_create(user=user, defaults={'role': 'student'})
    return profile


@login_required
def work_dashboard(request):
    account_profile = _account_profile(request.user)
    if account_profile.role not in JOB_SEEKER_ROLES and not is_full_admin(request.user):
        return redirect('dashboard')
    if request.method != 'POST':
        return redirect(f"{reverse('user_dashboard')}#work-profile")

    work_profile, _ = WorkProfile.objects.get_or_create(user=request.user)
    profile_form = WorkProfileForm(instance=work_profile)
    portfolio_form = PortfolioItemForm()

    if request.method == 'POST' and request.POST.get('action') == 'save_work_profile':
        profile_form = WorkProfileForm(request.POST, instance=work_profile)
        if profile_form.is_valid():
            profile_form.save()
            messages.success(request, 'Your work profile and selected areas have been saved.')
            return redirect(f"{reverse('user_dashboard')}#work-profile")
        messages.error(request, profile_form.errors.as_text())
    elif request.method == 'POST' and request.POST.get('action') == 'add_portfolio_item':
        portfolio_form = PortfolioItemForm(request.POST, request.FILES)
        if portfolio_form.is_valid():
            item = portfolio_form.save(commit=False)
            item.profile = work_profile
            item.save()
            messages.success(request, 'Your portfolio item was saved in your private account folder.')
            return redirect(f"{reverse('user_dashboard')}#portfolio")
        messages.error(request, portfolio_form.errors.as_text())
    else:
        messages.error(request, 'Unsupported work profile action.')

    return redirect(f"{reverse('user_dashboard')}#work-profile")


@login_required
@require_POST
def dismiss_dashboard_advertisement(request, pk):
    account_profile = _account_profile(request.user)
    if account_profile.role != 'employment':
        raise Http404
    advertisement = get_object_or_404(DashboardAdvertisement, pk=pk)
    if not advertisement.targets_role(account_profile.role):
        raise Http404
    DashboardAdvertisementDismissal.objects.get_or_create(
        advertisement=advertisement,
        user=request.user,
    )
    return redirect(f"{reverse('user_dashboard')}#user-overview")


@login_required
def work_board(request):
    account_profile = _account_profile(request.user)
    if account_profile.role not in JOB_SEEKER_ROLES and account_profile.role not in JOB_POSTER_ROLES and not is_full_admin(request.user):
        return redirect('dashboard')

    query = request.GET.urlencode()
    target = reverse('user_dashboard')
    if query:
        target = f'{target}?{query}'
    return redirect(f'{target}#job-board')


@login_required
@require_POST
def apply_for_job(request, pk):
    account_profile = _account_profile(request.user)
    if account_profile.role not in JOB_SEEKER_ROLES and not is_full_admin(request.user):
        messages.error(request, 'Your account type cannot apply for work. Use a worker account to apply.')
        return redirect(f"{reverse('user_dashboard')}#job-board")

    job = get_object_or_404(
        Job.objects.select_related('employer').filter(
            Q(deadline__isnull=True) | Q(deadline__gte=timezone.localdate())
        ),
        pk=pk,
        status='approved',
    )
    if job.employer.user_id == request.user.pk:
        messages.error(request, 'You cannot apply to your own job post.')
        return redirect(f"{reverse('user_dashboard')}#job-board")

    cover_note = request.POST.get('cover_note', '').strip()
    if len(cover_note) > 4000:
        messages.error(request, 'Your application message must be 4,000 characters or fewer.')
        return redirect(f"{reverse('user_dashboard')}#job-board")

    try:
        with transaction.atomic():
            JobApplication.objects.create(job=job, applicant=request.user, cover_note=cover_note)
    except IntegrityError:
        messages.info(request, 'You have already applied for this job.')
    else:
        messages.success(request, 'Your application was sent to the job poster.')
    return redirect(f"{reverse('user_dashboard')}#job-board")


@login_required
def client_job_dashboard(request):
    account_profile = _account_profile(request.user)
    if account_profile.role not in JOB_POSTER_ROLES and not is_full_admin(request.user):
        return redirect('dashboard')
    if request.method != 'POST':
        return redirect(f"{reverse('user_dashboard')}#hiring")

    default_company_name = request.user.get_full_name().strip() or request.user.username
    employer, _ = EmployerProfile.objects.get_or_create(
        user=request.user,
        defaults={'company_name': default_company_name},
    )
    employer_form = EmployerProfileForm(instance=employer)
    job_form = JobPostForm()

    if request.method == 'POST' and request.POST.get('action') == 'save_employer_profile':
        employer_form = EmployerProfileForm(request.POST, instance=employer)
        if employer_form.is_valid():
            employer_form.save()
            messages.success(request, 'Your organization details have been saved.')
            return redirect(f"{reverse('user_dashboard')}#hiring")
        messages.error(request, employer_form.errors.as_text())
    elif request.method == 'POST' and request.POST.get('action') == 'post_job':
        job_form = JobPostForm(request.POST)
        if job_form.is_valid():
            job = job_form.save(commit=False)
            job.employer = employer
            job.status = 'pending'
            job.save()
            messages.success(request, 'Your job was submitted for administrator review.')
            return redirect(f"{reverse('user_dashboard')}#my-opportunities")
        messages.error(request, job_form.errors.as_text())
    else:
        messages.error(request, 'Unsupported hiring action.')

    return redirect(f"{reverse('user_dashboard')}#hiring")


@login_required
def portfolio_download(request, pk):
    item = get_object_or_404(PortfolioItem, pk=pk, profile__user=request.user)
    if not item.file:
        raise Http404('This portfolio item has no attached file.')
    try:
        file_handle = item.file.open('rb')
    except (FileNotFoundError, SuspiciousFileOperation) as error:
        raise Http404('The portfolio file could not be found.') from error
    return FileResponse(file_handle, as_attachment=True, filename=os.path.basename(item.file.name))
