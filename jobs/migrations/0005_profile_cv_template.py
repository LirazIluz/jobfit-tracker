from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('jobs', '0004_watchedcompany_foundjob'),
    ]

    operations = [
        migrations.AddField(
            model_name='profile',
            name='cv_template',
            field=models.BinaryField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='profile',
            name='cv_template_name',
            field=models.CharField(blank=True, max_length=200),
        ),
    ]
