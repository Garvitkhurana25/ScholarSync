from django.core.management.base import BaseCommand

from api.services.link_verifier import verify_links


class Command(BaseCommand):
    help = 'Check saved application links and mark dead ones as expired (RPA Task 5).'

    def handle(self, *args, **options):
        result = verify_links()
        run = result['run']
        expired = result['expired']
        self.stdout.write(self.style.SUCCESS(
            f"Verified {run.records_found} links: {len(expired)} expired (run id={run.pk})."
        ))
        for opp in expired:
            self.stdout.write(f"  - {opp.title} ({opp.application_link})")
