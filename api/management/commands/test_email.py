"""Send a test email through the configured (admin) SMTP settings."""
from django.core.management.base import BaseCommand

from api.services.email import send_test_email


class Command(BaseCommand):
    help = 'Send a test email and report which email backend handled it.'

    def add_arguments(self, parser):
        parser.add_argument('recipient', help='Email address to send the test to.')

    def handle(self, *args, **options):
        recipient = options['recipient']
        backend = send_test_email(recipient)
        self.stdout.write(self.style.SUCCESS(
            f'Test email sent to {recipient} via {backend}.'
        ))
