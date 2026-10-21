"""Launching the browser-automation runner as a separate, visible process.

The runner (``rpa_bots/application/runner.py``) must outlive the HTTP request:
it keeps Chrome open for the student's review and clicks submit only when the
backend later sends the ``submit`` command. The per-run bot token is handed to
the process through its environment only - never written to disk or returned
by any API.
"""
import os
import subprocess
import sys
from pathlib import Path

from django.conf import settings

RUNS_DIR = Path(settings.BASE_DIR) / 'rpa_bots' / 'application_runs'


def api_url():
    return getattr(settings, 'SCHOLARSYNC_API_URL', 'http://127.0.0.1:8000')


def launch_runner(application, token):
    """Spawn the runner for ``application``. Raises on failure to start."""
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    env = {
        **os.environ,
        'SCHOLARSYNC_BOT_TOKEN': token,
        'SCHOLARSYNC_API_URL': api_url(),
    }
    if getattr(settings, 'APPLICATION_RUNNER', 'python') == 'robot':
        cmd = [sys.executable, '-m', 'robot', '--outputdir', str(RUNS_DIR),
               '--output', f'application_{application.pk}.xml', '--log', f'application_{application.pk}_log.html',
               '--report', 'NONE', '--variable', f'APPLICATION_ID:{application.pk}',
               str(Path(settings.BASE_DIR) / 'rpa_bots' / 'auto_apply.robot')]
    else:
        cmd = [sys.executable, '-m', 'rpa_bots.application.runner',
               '--application-id', str(application.pk)]
    flags = getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
    with open(RUNS_DIR / f'application_{application.pk}.log', 'ab') as out:
        return subprocess.Popen(
            cmd, cwd=str(settings.BASE_DIR), env=env, stdout=out, stderr=subprocess.STDOUT,
            creationflags=flags,
        )
