from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('portal', '0018_navigationlink'),
    ]

    operations = [
        migrations.AddField(
            model_name='category',
            name='logo_url',
            field=models.URLField(blank=True, default=''),
        ),
        migrations.AddField(
            model_name='category',
            name='logo',
            field=models.FileField(blank=True, upload_to='category-logos/'),
        ),
    ]