from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('jobs', '0005_profile_cv_template'),
    ]

    operations = [
        migrations.AddField(
            model_name='foundjob',
            name='seen',
            field=models.BooleanField(default=False),
        ),
    ]
