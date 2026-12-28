from django.core.exceptions import ObjectDoesNotExist, ValidationError


class RoleBasedMinimumLengthValidator:
    ADMIN_ROLES = {'super_admin', 'assistant_admin'}

    def validate(self, password, user=None):
        role = None
        if user is not None:
            try:
                role = user.profile.role
            except ObjectDoesNotExist:
                pass

        minimum = 12 if role in self.ADMIN_ROLES else 8
        if len(password) < minimum:
            raise ValidationError(
                'This password must contain at least %(min_length)d characters.',
                code='password_too_short',
                params={'min_length': minimum},
            )

    def get_help_text(self):
        return 'Use at least 8 characters; administrator accounts require at least 12.'
