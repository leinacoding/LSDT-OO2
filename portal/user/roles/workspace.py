from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.urls import reverse

from .views import role_dashboard
from ..users.views import user_dashboard

ROLE_DASHBOARDS = {
    'super_admin': 'admin_dashboard',
    'normal_user': 'normal_user_dashboard',
    'assistant_admin': 'assistant_admin_dashboard',
    'manager': 'manager_dashboard',
    'staff': 'staff_dashboard',
    'instructor': 'instructor_dashboard',
    'developer': 'developer_dashboard',
    'designer': 'designer_dashboard',
    'client': 'client_dashboard',
    'student': 'student_dashboard',
    'cybersecurity': 'cybersecurity_dashboard',
    'employment': 'employment_dashboard',
    'advertiser': 'advertiser_dashboard',
    'freelancer': 'freelancer_dashboard',
    'creator': 'creator_dashboard',
    'custom': 'custom_dashboard',
    'support': 'support_dashboard',
}


def dashboard_url_for_user(user):
    role = getattr(getattr(user, 'profile', None), 'role', 'student')
    return reverse(ROLE_DASHBOARDS.get(role, 'student_dashboard'))


@login_required
def dashboard(request):
    return redirect(dashboard_url_for_user(request.user))


normal_user_dashboard = role_dashboard('normal_user')
employment_dashboard = user_dashboard
assistant_admin_dashboard = role_dashboard('assistant_admin')
manager_dashboard = role_dashboard('manager')
staff_dashboard = role_dashboard('staff')
instructor_dashboard = role_dashboard('instructor')
developer_dashboard = role_dashboard('developer')
designer_dashboard = role_dashboard('designer')
client_dashboard = role_dashboard('client')
student_dashboard = role_dashboard('student')
cybersecurity_dashboard = role_dashboard('cybersecurity')
advertiser_dashboard = role_dashboard('advertiser')
freelancer_dashboard = user_dashboard
creator_dashboard = role_dashboard('creator')
custom_dashboard = role_dashboard('custom')
support_dashboard = role_dashboard('support')