from functools import wraps
from django.http import HttpResponseForbidden


def is_super_admin(user):
    if user is None or not getattr(user, 'is_authenticated', False):
        return False
    if not getattr(user, 'is_active', False):
        return False
    profile = getattr(user, 'profile', None)
    return bool(profile is not None and profile.role == 'super_admin')


def is_owner(user):
    return is_super_admin(user)


def is_full_admin(user):
    return is_super_admin(user)


def is_normal_user(user):
    return bool(user is not None and getattr(user, 'is_authenticated', False) and not is_super_admin(user))


def owner_required(view_func):
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not is_owner(request.user):
            return HttpResponseForbidden('403 Forbidden: Super Admin access required.')
        return view_func(request, *args, **kwargs)
    return _wrapped_view
