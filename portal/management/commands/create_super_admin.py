import getpass

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from portal.models import UserProfile


class Command(BaseCommand):
    help = 'Create or update the single Super Admin account.'

    def add_arguments(self, parser):
        parser.add_argument('--username', required=True)
        parser.add_argument('--email', required=True)

    def handle(self, *args, **options):
        user_model = get_user_model()
        username = options['username']
        email = options['email'].lower()
        existing_super_admin = UserProfile.objects.filter(
            role='super_admin',
        ).select_related('user').first()
        existing_legacy_owner = UserProfile.objects.filter(
            role='owner',
        ).select_related('user').first()
        user = user_model.objects.filter(username__iexact=username).first()

        if existing_super_admin and (user is None or existing_super_admin.user_id != user.pk):
            raise CommandError(
                f'The Super Admin account already exists as "{existing_super_admin.user.username}". '
                'Use that account or remove it before creating another.'
            )
        if existing_legacy_owner and (
            user is None or existing_legacy_owner.user_id != user.pk
        ):
            raise CommandError(
                f'The legacy Owner account exists as "{existing_legacy_owner.user.username}". '
                'Promote that account to Super Admin before creating another.'
            )

        if user is None:
            user = user_model(username=username)
        user.email = email
        password = getpass.getpass('Super Admin password: ')
        password_confirmation = getpass.getpass('Confirm Super Admin password: ')
        if password != password_confirmation:
            raise CommandError('The passwords did not match.')
        if len(password) < 12:
            raise CommandError('Super Admin passwords must contain at least 12 characters.')
        try:
            validate_password(password, user)
        except ValidationError as error:
            raise CommandError('; '.join(error.messages)) from error

        with transaction.atomic():
            user.is_active = True
            user.is_staff = True
            user.is_superuser = True
            user.set_password(password)
            user.save()
            UserProfile.objects.update_or_create(user=user, defaults={'role': 'super_admin', 'is_approved': True})
        self.stdout.write(self.style.SUCCESS(f'Super Admin account ready: {user.username}'))
