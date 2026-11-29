from django.db import migrations, models


def delete_workday_companies(apps, schema_editor):
    """Workday support was removed (it blocks automatic requests)."""
    WatchedCompany = apps.get_model("jobs", "WatchedCompany")
    WatchedCompany.objects.filter(source="WORKDAY").delete()


class Migration(migrations.Migration):

    dependencies = [
        ('jobs', '0008_alter_watchedcompany_source'),
    ]

    operations = [
        migrations.RunPython(delete_workday_companies, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='watchedcompany',
            name='source',
            field=models.CharField(choices=[('GREENHOUSE', 'Greenhouse'), ('GREENHOUSE_EU', 'Greenhouse (EU)'), ('LEVER', 'Lever'), ('LEVER_EU', 'Lever (EU)'), ('SMARTRECRUITERS', 'SmartRecruiters')], max_length=20),
        ),
    ]
