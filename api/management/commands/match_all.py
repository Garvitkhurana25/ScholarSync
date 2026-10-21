from django.core.management.base import BaseCommand

from api.models import StudentProfile
from api.services.matching import match_student


class Command(BaseCommand):
    help = 'Re-run matching for all active student profiles (RPA Task 3).'

    def handle(self, *args, **options):
        created = 0
        for profile in StudentProfile.objects.filter(is_active=True):
            before = profile.notifications.count()
            match_student(profile)
            created += profile.notifications.count() - before
        self.stdout.write(self.style.SUCCESS(
            f"Created {created} new notification(s) across active profiles."
        ))
