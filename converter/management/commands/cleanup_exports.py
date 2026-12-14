"""Delete expired conversion files and old failed jobs."""

from django.core.management.base import BaseCommand

from converter.models import Job


class Command(BaseCommand):
    help = "Remove expired audio files and stale failed jobs."

    def handle(self, *args, **options):
        removed = Job.cleanup_expired()
        self.stdout.write(self.style.SUCCESS(f"Removed {removed} expired job(s)."))
