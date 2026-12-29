# Generated for the rebuilt non-admin member workspace.

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('portal', '0050_dashboardadvertisement_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='MemberWorkspace',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('headline', models.CharField(blank=True, max_length=160)),
                ('summary', models.TextField(blank=True)),
                ('website', models.URLField(blank=True)),
                ('availability', models.CharField(
                    choices=[('available', 'Available'), ('limited', 'Limited availability'), ('busy', 'Currently busy'), ('unavailable', 'Unavailable')],
                    default='available',
                    max_length=20,
                )),
                ('notification_preference', models.CharField(
                    choices=[('portal', 'Portal notifications'), ('email', 'Email and portal'), ('essential', 'Essential updates only')],
                    default='portal',
                    max_length=20,
                )),
                ('preferences', models.JSONField(blank=True, default=dict)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('user', models.OneToOneField(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='member_workspace',
                    to=settings.AUTH_USER_MODEL,
                )),
            ],
        ),
    ]
