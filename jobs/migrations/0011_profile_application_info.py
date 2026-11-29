from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('jobs', '0010_foundjob_closed'),
    ]

    operations = [
        migrations.AddField(
            model_name='profile',
            name='application_info',
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
