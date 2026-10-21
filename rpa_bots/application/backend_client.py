"""HTTP client the runner uses to talk to the Django backend.

Authenticates with the per-run bot token (``X-Bot-Token``) handed over through
the environment - never a user password or session cookie.
"""
import os

import requests


class BackendError(Exception):
    pass


class BackendClient:
    def __init__(self, base_url, application_id, token, timeout=15):
        if not token:
            raise BackendError('SCHOLARSYNC_BOT_TOKEN is not set.')
        self.base = f'{base_url.rstrip("/")}/api/bot/applications/{application_id}'
        self.headers = {'X-Bot-Token': token}
        self.timeout = timeout

    @classmethod
    def from_env(cls, application_id):
        return cls(os.environ.get('SCHOLARSYNC_API_URL', 'http://127.0.0.1:8000'),
                   application_id, os.environ.get('SCHOLARSYNC_BOT_TOKEN', ''))

    def _call(self, method, path, **kwargs):
        try:
            resp = requests.request(method, f'{self.base}/{path}/', headers=self.headers,
                                    timeout=self.timeout, **kwargs)
        except requests.RequestException as exc:
            raise BackendError(f'Backend unreachable: {exc}') from exc
        if resp.status_code != 200:
            raise BackendError(f'Backend returned {resp.status_code}: {resp.text[:200]}')
        return resp.json()

    def context(self):
        return self._call('GET', 'context')

    def command(self):
        return self._call('GET', 'command')

    def report(self, payload):
        return self._call('POST', 'report', json=payload)
