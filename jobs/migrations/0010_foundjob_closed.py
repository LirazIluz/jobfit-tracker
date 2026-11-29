from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('jobs', '0009_remove_workday'),
    ]

    operations = [
        migrations.AddField(
            model_name='foundjob',
            name='closed',
            field=models.BooleanField(default=False),
        ),
    ]
