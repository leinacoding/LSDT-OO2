import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('portal', '0051_memberworkspace'),
    ]

    operations = [
        migrations.RenameModel(
            old_name='MemberWorkspace',
            new_name='UserWorkspace',
        ),
        migrations.AlterField(
            model_name='userworkspace',
            name='user',
            field=models.OneToOneField(
                on_delete=django.db.models.deletion.CASCADE,
                related_name='user_workspace',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
