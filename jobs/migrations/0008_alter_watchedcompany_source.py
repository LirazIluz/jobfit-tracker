from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('jobs', '0007_alter_watchedcompany_source'),
    ]

    operations = [
        migrations.AlterField(
            model_name='watchedcompany',
            name='source',
            field=models.CharField(choices=[('GREENHOUSE', 'Greenhouse'), ('GREENHOUSE_EU', 'Greenhouse (EU)'), ('LEVER', 'Lever'), ('LEVER_EU', 'Lever (EU)'), ('WORKDAY', 'Workday'), ('SMARTRECRUITERS', 'SmartRecruiters')], max_length=20),
        ),
    ]
