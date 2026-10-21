"""Run every RPA scrape suite (then housekeeping) in one command.

This is the "automatic" data-collection entry point for Module 1: it shells
out to each Robot Framework opportunity suite, which scrapes the source site
and POSTs the batch to ``/api/ingest/``, then runs housekeeping (re-match +
link verification).

If the Django API isn't already running it bootstraps ``runserver`` for the
duration of the run so the bots always have somewhere to ingest, then stops
the server it started (a pre-existing server is left untouched).
"""
import subprocess
import sys
import time

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from pathlib import Path

API_URL = 'http://127.0.0.1:8000/api/csrf/'
HEALTH_URL = 'http://127.0.0.1:8000'

# source name -> robot suite (relative to the project root).
SUITES = {
    'internshala': 'internshala_internships.robot',
    'freshersnow': 'freshersnow_scholarships.robot',
    'indeed': 'indeed_internships.robot',
    'linkedin': 'linkedin_internships.robot',
    'hellointern': 'hellointern_internships.robot',
    'naukri': 'naukri_internships.robot',
}
HOUSEKEEPING = 'housekeeping.robot'


class Command(BaseCommand):
    help = 'Run all RPA scrape suites (then housekeeping) against the local API.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--suite', action='append', choices=[*SUITES],
            help='Run only these source(s); repeatable. Defaults to all.',
        )
        parser.add_argument(
            '--skip-housekeeping', action='store_true',
            help='Do not run the housekeeping suite afterwards.',
        )

    def handle(self, *args, **options):
        base_dir = Path(settings.BASE_DIR)
        python_exe = base_dir / 'venv' / 'Scripts' / 'python.exe'
        robot_exe = base_dir / 'venv' / 'Scripts' / 'robot.exe'

        names = options['suite'] or list(SUITES)
        if not all(n in SUITES for n in names):
            raise CommandError(f"Unknown suite. Valid: {', '.join(SUITES)}")

        # Make sure the bots have somewhere to POST.
        server = self._ensure_server(python_exe, base_dir)
        try:
            results = {}
            for name in names:
                suite = base_dir / 'rpa_bots' / SUITES[name]
                self.stdout.write(f'\n=== Running {name} ({suite.name}) ===')
                proc = subprocess.run(
                    [str(robot_exe), '--outputdir', 'rpa_bots', str(suite)],
                    cwd=base_dir, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, text=True,
                )
                results[name] = proc.returncode
                self._tail(proc.stdout, last=4)

            if not options['skip_housekeeping']:
                self.stdout.write('\n=== Running housekeeping (match_all + verify_links) ===')
                proc = subprocess.run(
                    [str(robot_exe), '--outputdir', 'rpa_bots',
                     str(base_dir / 'rpa_bots' / HOUSEKEEPING)],
                    cwd=base_dir, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, text=True,
                )
                results['housekeeping'] = proc.returncode
                self._tail(proc.stdout, last=4)

            self._summary(results)
            failed = [k for k, rc in results.items() if rc != 0]
            if failed:
                raise CommandError(f"Failed suites: {', '.join(failed)}")
        finally:
            if server is not None:
                self.stdout.write('\nStopping the runserver this command started...')
                server.terminate()

    # -- helpers -----------------------------------------------------------

    def _ensure_server(self, python_exe, base_dir):
        try:
            if requests.get(API_URL, timeout=3).status_code < 500:
                self.stdout.write('API already reachable - reusing it.')
                return None
        except requests.RequestException:
            pass

        self.stdout.write('API not reachable - bootstrapping runserver...')
        server = subprocess.Popen(
            [str(python_exe), 'manage.py', 'runserver', '127.0.0.1:8000', '--noreload'],
            cwd=base_dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        for _ in range(20):
            time.sleep(1)
            try:
                if requests.get(API_URL, timeout=2).status_code < 500:
                    self.stdout.write('API is up.')
                    return server
            except requests.RequestException:
                continue
        server.terminate()
        raise CommandError('Timed out waiting for the API to start.')

    def _tail(self, text, last=4):
        lines = [ln for ln in text.splitlines() if ln.strip()]
        for line in lines[-last:]:
            self.stdout.write(f'    {line}')

    def _summary(self, results):
        self.stdout.write('\n=== Summary ===')
        for name, rc in results.items():
            ok = rc == 0
            self.stdout.write(
                self.style.SUCCESS(f'  [PASS] {name}') if ok
                else self.style.ERROR(f'  [FAIL] {name} (exit {rc})')
            )
