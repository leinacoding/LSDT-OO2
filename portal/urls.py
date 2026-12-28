from django.contrib.auth import views as auth_views
from django.shortcuts import redirect
from django.urls import path
from . import views
from .user.roles.views import super_admin_dashboard
from .user.roles.workspace import (assistant_admin_dashboard, client_dashboard, custom_dashboard,
                                   creator_dashboard, developer_dashboard, designer_dashboard,
                                   employment_dashboard, instructor_dashboard, manager_dashboard,
                                   normal_user_dashboard, advertiser_dashboard, freelancer_dashboard,
                                   staff_dashboard, student_dashboard, support_dashboard,
                                   cybersecurity_dashboard)
from .user.users.views import user_dashboard
from .admin_area.backend.views import dashboard as admin_dashboard
from .admin_area.backend.views import mark_device_sold, module, module_delete, module_edit, proposal_attachment_download, storefront_add, verify_user_phone
from .payment.backend.views import mpesa_callback
from .user.roles.views import submit_project_proposal, submit_project_comment, submit_dashboard_message
from .work.views import apply_for_job, client_job_dashboard, dismiss_dashboard_advertisement, portfolio_download, work_board, work_dashboard
from .documents import download_work_document, preview_work_document, react_to_document_comment, redeem_document_code, request_document_download, request_document_view, work_document_view
from .referral_views import commission_section_redirect, referral_redirect
from .campaign_views import campaign_dashboard, campaign_redirect

urlpatterns = [
    path('dashboard/users/', user_dashboard, name='user_dashboard'),
    path('', views.home, name='home'),
    path('assistant/request/', views.company_assistant_request, name='company_assistant_request'),
    path('service/<int:pk>/', views.service_detail, name='service_detail'),
    path('project/<int:pk>/', views.project_detail, name='project_detail'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('dashboard/campaigns/', campaign_dashboard, name='campaign_dashboard'),
    path('r/<str:code>/', referral_redirect, name='referral_redirect'),
    path('dashboard/commissions/', commission_section_redirect, name='commission_dashboard'),
    path('c/<str:code>/', campaign_redirect, name='campaign_redirect'),
    path('dashboard/normal-user/', normal_user_dashboard, name='normal_user_dashboard'),
    path('owner/', views.owner_dashboard, name='owner_dashboard'),
    path('owner/login/', views.OwnerLoginView.as_view(template_name='registration/login.html', next_page='/owner/'), name='owner_login'),
    path('dashboard/super-admin/', super_admin_dashboard, name='super_admin_dashboard'),
    path('dashboard/assistant-admin/', assistant_admin_dashboard, name='assistant_admin_dashboard'),
    path('dashboard/manager/', manager_dashboard, name='manager_dashboard'),
    path('dashboard/staff/', staff_dashboard, name='staff_dashboard'),
    path('dashboard/instructor/', instructor_dashboard, name='instructor_dashboard'),
    path('dashboard/developer/', developer_dashboard, name='developer_dashboard'),
    path('dashboard/designer/', designer_dashboard, name='designer_dashboard'),
    path('dashboard/client/', client_dashboard, name='client_dashboard'),
    path('dashboard/student/', student_dashboard, name='student_dashboard'),
    path('dashboard/cyber-online/', cybersecurity_dashboard, name='cybersecurity_dashboard'),
    path('dashboard/employment/', employment_dashboard, name='employment_dashboard'),
    path('dashboard/advertiser/', advertiser_dashboard, name='advertiser_dashboard'),
    path('dashboard/freelancer/', freelancer_dashboard, name='freelancer_dashboard'),
    path('dashboard/creator/', creator_dashboard, name='creator_dashboard'),
    path('dashboard/custom/', custom_dashboard, name='custom_dashboard'),
    path('dashboard/support/', support_dashboard, name='support_dashboard'),
    path('dashboard/work/', work_dashboard, name='work_dashboard'),
    path('dashboard/advertisements/<int:pk>/dismiss/', dismiss_dashboard_advertisement, name='dismiss_dashboard_advertisement'),
    path('dashboard/client-jobs/', client_job_dashboard, name='client_job_dashboard'),
    path('work/', work_board, name='work_board'),
    path('work/jobs/<int:pk>/apply/', apply_for_job, name='apply_for_job'),
    path('work/portfolio/<int:pk>/file/', portfolio_download, name='portfolio_download'),
    path('admin-dashboard/', admin_dashboard, name='admin_dashboard'),
    path('admin-dashboard/add-storefront-item/', storefront_add, name='admin_storefront_add'),
    path('admin-dashboard/devices/<int:pk>/mark-sold/', mark_device_sold, name='admin_device_mark_sold'),
    path('admin-dashboard/<str:module_name>/', module, name='admin_module'),
    path('admin-dashboard/<str:module_name>/add/', module_edit, name='admin_module_add'),
    path('admin-dashboard/<str:module_name>/<int:pk>/edit/', module_edit, name='admin_module_edit'),
    path('admin-dashboard/<str:module_name>/<int:pk>/delete/', module_delete, name='admin_module_delete'),
    path('admin-dashboard/users/<int:pk>/verify-phone/', verify_user_phone, name='admin_verify_user_phone'),
    path('admin-dashboard/proposals/<int:pk>/attachments/<int:attachment_pk>/', proposal_attachment_download, name='admin_proposal_attachment'),
    path('proposal/submit/', submit_project_proposal, name='submit_project_proposal'),
    path('proposal/<int:pk>/comment/', submit_project_comment, name='submit_project_comment'),
    path('support/message/', submit_dashboard_message, name='submit_dashboard_message'),
    path('documents/<int:pk>/', work_document_view, name='work_document_view'),
    path('documents/<int:pk>/request-view/', request_document_view, name='request_document_view'),
    path('documents/<int:pk>/request-download/', request_document_download, name='request_document_download'),
    path('documents/<int:pk>/download/', download_work_document, name='download_work_document'),
    path('documents/<int:pk>/preview/', preview_work_document, name='preview_work_document'),
    path('documents/<int:pk>/redeem-code/', redeem_document_code, name='redeem_document_code'),
    path('documents/<int:pk>/comments/<int:comment_pk>/reaction/', react_to_document_comment, name='react_to_document_comment'),
    path('project/<int:pk>/pay/', views.pay_for_project, name='pay_for_project'),
    path('proposal/<int:pk>/pay/', views.pay_for_proposal, name='pay_for_proposal'),
    path('payments/mpesa/callback/<str:token>/', mpesa_callback, name='mpesa_callback'),
    path('project/<int:pk>/redeem-code/', views.redeem_project_code, name='redeem_project_code'),
    path('project/<int:pk>/download/', views.download_project, name='download_project'),
    path('login/', views.SecureLoginView.as_view(template_name='registration/login.html'), name='login'),
    path('login/verification/', views.verification_sign_in, name='verification_sign_in'),
    path('login/verification/code/', views.verification_code, name='verification_code'),
    path('super-admin/login/', lambda request: redirect('/owner/login/', permanent=False), name='super_admin_login'),
    path('password-reset/', auth_views.PasswordResetView.as_view(template_name='registration/password_reset_form.html', email_template_name='registration/password_reset_email.html', subject_template_name='registration/password_reset_subject.txt'), name='password_reset'),
    path('username-recovery/', views.username_recovery, name='username_recovery'),
    path('password-reset/done/', auth_views.PasswordResetDoneView.as_view(template_name='registration/password_reset_done.html'), name='password_reset_done'),
    path('reset/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(template_name='registration/password_reset_confirm.html'), name='password_reset_confirm'),
    path('reset/done/', auth_views.PasswordResetCompleteView.as_view(template_name='registration/password_reset_complete.html'), name='password_reset_complete'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('register/', views.register, name='register'),
    path('register/verify-phone/', views.registration_phone_verification, name='registration_phone_verification'),
]
