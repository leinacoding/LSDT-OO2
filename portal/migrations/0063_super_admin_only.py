from django.db import migrations, models
from django.db.models import Q


def promote_legacy_owner(apps, schema_editor):
    UserProfile = apps.get_model('portal', 'UserProfile')
    profiles = UserProfile.objects.using(schema_editor.connection.alias)
    owner_profiles = profiles.filter(role='owner')
    super_admin_count = profiles.filter(role='super_admin').count()

    if owner_profiles.exists() and super_admin_count:
        raise RuntimeError(
            'Both Owner and Super Admin profiles exist. Resolve the intended '
            'Super Admin account before applying this migration.'
        )
    if super_admin_count > 1:
        raise RuntimeError(
            'Multiple Super Admin profiles exist. Keep one Super Admin before '
            'applying this migration.'
        )

    owner_profiles.update(role='super_admin')


class Migration(migrations.Migration):
    dependencies = [
        ('portal', '0062_userprofile_phone_verification_required'),
    ]

    operations = [
        migrations.RunPython(promote_legacy_owner, migrations.RunPython.noop),
        migrations.RemoveConstraint(
            model_name='userprofile',
            name='one_owner_profile',
        ),
        migrations.AlterField(
            model_name='userprofile',
            name='role',
            field=models.CharField(
                choices=[
                    ('normal_user', 'Normal User'),
                    ('super_admin', 'Super Admin'),
                    ('assistant_admin', 'Assistant Admin'),
                    ('manager', 'Manager'),
                    ('staff', 'Staff'),
                    ('instructor', 'Instructor'),
                    ('developer', 'Developer'),
                    ('designer', 'Designer'),
                    ('client', 'Client'),
                    ('student', 'Student'),
                    ('cybersecurity', 'Cyber Online'),
                    ('employment', 'Job / Employment'),
                    ('advertiser', 'Advertisement'),
                    ('freelancer', 'Freelancer'),
                    ('creator', 'Content Creator'),
                    ('custom', 'Other / Custom'),
                    ('support', 'Support'),
                ],
                default='student',
                max_length=30,
            ),
        ),
        migrations.AddConstraint(
            model_name='userprofile',
            constraint=models.UniqueConstraint(
                condition=Q(('role', 'super_admin')),
                fields=('role',),
                name='one_super_admin_profile',
            ),
        ),
    ]
