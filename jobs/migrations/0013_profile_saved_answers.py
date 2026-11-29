from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('jobs', '0012_jobapplication_next_step_date'),
    ]

    operations = [
        migrations.AddField(
            model_name='profile',
            name='saved_answers',
            field=models.JSONField(blank=True, default=list),
        ),
    ]
