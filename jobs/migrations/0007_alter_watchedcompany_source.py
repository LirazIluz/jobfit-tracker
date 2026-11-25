from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('jobs', '0006_foundjob_seen'),
    ]

    operations = [
        migrations.AlterField(
            model_name='watchedcompany',
            name='source',
            field=models.CharField(choices=[('GREENHOUSE', 'Greenhouse'), ('GREENHOUSE_EU', 'Greenhouse (EU)'), ('LEVER', 'Lever'), ('LEVER_EU', 'Lever (EU)')], max_length=20),
        ),
    ]
