from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('jobs', '0011_profile_application_info'),
    ]

    operations = [
        migrations.AddField(
            model_name='jobapplication',
            name='next_step_date',
            field=models.DateField(blank=True, null=True),
        ),
    ]
