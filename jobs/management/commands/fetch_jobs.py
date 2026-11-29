from django.core.management.base import BaseCommand

from jobs.email_alerts import import_email_alerts
from jobs.feed import refresh_feed
from jobs.models import get_my_skills


class Command(BaseCommand):
    help = "Fetch new student positions from all watched companies and from job alert emails."

    def handle(self, *args, **options):
        result = refresh_feed(get_my_skills())
        emails = import_email_alerts()
        self.stdout.write(f"New jobs: {result['new_jobs']} from companies, {emails['new_jobs']} from email alerts")
        for error in result["errors"] + emails["errors"]:
            self.stderr.write(f"Error - {error}")
