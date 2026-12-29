from django.db import migrations


def remove_contact_navigation_link(apps, schema_editor):
    pass


def restore_contact_navigation_link(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('portal', '0033_separate_hire_and_contact_sections'),
    ]

    operations = [
        migrations.RunPython(
            remove_contact_navigation_link,
            restore_contact_navigation_link,
        ),
    ]
