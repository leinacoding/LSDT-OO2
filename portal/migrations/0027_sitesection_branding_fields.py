import portal.models
from django.db import migrations, models


def create_brand_sections(apps, schema_editor):
    SiteSection = apps.get_model('portal', 'SiteSection')
    database = schema_editor.connection.alias
    for slug, section_type in (
        ('site-header', 'header'),
        ('site-banner', 'banner'),
    ):
        if not SiteSection.objects.using(database).filter(section_type=section_type).exists():
            candidate_slug = slug
            suffix = 2
            while SiteSection.objects.using(database).filter(slug=candidate_slug).exists():
                candidate_slug = f'{slug}-{suffix}'
                suffix += 1
            SiteSection.objects.using(database).create(
                slug=candidate_slug,
                section_type=section_type,
                is_active=True,
                sort_order=0,
            )


class Migration(migrations.Migration):

    dependencies = [
        ('portal', '0026_alter_portfolioitem_file_alter_project_download_file_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='sitesection',
            name='description',
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name='sitesection',
            name='image',
            field=models.FileField(
                blank=True,
                upload_to='site-branding/',
                validators=[portal.models.validate_portal_image],
            ),
        ),
        migrations.RunPython(create_brand_sections, migrations.RunPython.noop),
    ]
