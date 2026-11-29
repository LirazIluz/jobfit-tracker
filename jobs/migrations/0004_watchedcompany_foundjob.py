from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('jobs', '0003_profile'),
    ]

    operations = [
        migrations.CreateModel(
            name='WatchedCompany',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=200)),
                ('source', models.CharField(choices=[('GREENHOUSE', 'Greenhouse'), ('LEVER', 'Lever'), ('LEVER_EU', 'Lever (EU)')], max_length=20)),
                ('slug', models.CharField(max_length=100)),
                ('last_checked', models.DateTimeField(blank=True, null=True)),
                ('last_error', models.TextField(blank=True)),
            ],
            options={
                'unique_together': {('source', 'slug')},
            },
        ),
        migrations.CreateModel(
            name='FoundJob',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('company', models.CharField(max_length=200)),
                ('title', models.CharField(max_length=300)),
                ('url', models.URLField(max_length=500, unique=True)),
                ('location', models.CharField(blank=True, max_length=200)),
                ('description', models.TextField(blank=True)),
                ('job_type', models.CharField(blank=True, max_length=20)),
                ('skills_found', models.JSONField(blank=True, default=list)),
                ('skills_missing', models.JSONField(blank=True, default=list)),
                ('fit_score', models.IntegerField(blank=True, null=True)),
                ('hidden', models.BooleanField(default=False)),
                ('found_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'ordering': ['-fit_score', '-found_at'],
            },
        ),
    ]
