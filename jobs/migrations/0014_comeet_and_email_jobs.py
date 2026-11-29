from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('jobs', '0013_profile_saved_answers'),
    ]

    operations = [
        migrations.AlterField(
            model_name='watchedcompany',
            name='source',
            field=models.CharField(choices=[('GREENHOUSE', 'Greenhouse'), ('GREENHOUSE_EU', 'Greenhouse (EU)'), ('LEVER', 'Lever'), ('LEVER_EU', 'Lever (EU)'), ('SMARTRECRUITERS', 'SmartRecruiters'), ('COMEET', 'Comeet')], max_length=20),
        ),
        migrations.AddField(
            model_name='foundjob',
            name='origin',
            field=models.CharField(blank=True, max_length=50),
        ),
    ]
