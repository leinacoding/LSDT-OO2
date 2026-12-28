from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [
        ('portal', '0010_sociallink_icon_class_alter_sociallink_platform'),
    ]

    operations = [
        migrations.AddConstraint(
            model_name='userprofile',
            constraint=models.UniqueConstraint(
                condition=Q(('role', 'super_admin')),
                fields=('role',),
                name='one_super_admin_profile',
            ),
        ),
    ]