"""Register / remove a Windows Scheduled Task that runs the RPA scrape suites
on a daily schedule (so data collection is automatic, Module 1).

The task runs ``run_bots.bat`` only while the user is logged on, which is what
the Chrome/Explorer automation needs (it drives the real desktop session).
"""
import re
import subprocess
import sys

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from pathlib import Path

TASK_NAME = 'ScholarSync Bots'


class Command(BaseCommand):
    help = 'Create/remove a daily Windows Scheduled Task that runs the bots.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--daily', default='09:30', metavar='HH:MM',
            help='Time to run each day (24h), e.g. 09:30.',
        )
        parser.add_argument(
            '--remove', action='store_true',
            help='Remove the scheduled task instead of creating it.',
        )

    def handle(self, *args, **options):
        if not sys.platform.startswith('win'):
            self.stderr.write(
                'Windows Task Scheduler is only available on Windows. '
                'Run "manage.py run_bots" manually or via your own scheduler instead.'
            )
            return

        if options['remove']:
            self._run(['schtasks', '/delete', '/tn', TASK_NAME, '/f'])
            self.stdout.write(self.style.SUCCESS(
                f'Removed scheduled task "{TASK_NAME}".'))
            return

        match = re.fullmatch(r'([01]\d|2[0-3]):([0-5]\d)', options['daily'])
        if not match:
            raise CommandError('--daily must be HH:MM in 24-hour format, e.g. 09:30.')
        time = f'{match.group(1)}:{match.group(2)}'

        bat = Path(settings.BASE_DIR) / 'run_bots.bat'
        if not bat.is_file():
            raise CommandError(f'Missing {bat} - cannot schedule bots.')

        self._run([
            'schtasks', '/create', '/tn', TASK_NAME,
            '/tr', f'"{bat}"',
            '/sc', 'daily', '/st', time, '/f',
        ])
        self.stdout.write(self.style.SUCCESS(
            f'Scheduled task "{TASK_NAME}" to run {bat.name} daily at {time}.'))

    def _run(self, cmd):
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise CommandError(
                f'{" ".join(cmd[:3])}... failed (exit {proc.returncode}): '
                f'{proc.stderr.strip() or proc.stdout.strip()}'
            )
