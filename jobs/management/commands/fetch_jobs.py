from django.core.management.base import BaseCommand

from jobs.feed import refresh_feed
from jobs.models import get_my_skills


class Command(BaseCommand):
    help = "Fetch new student positions from all watched companies."

    def handle(self, *args, **options):
        result = refresh_feed(get_my_skills())
        self.stdout.write(f"New jobs: {result['new_jobs']}")
        for error in result["errors"]:
            self.stderr.write(f"Error - {error}")
