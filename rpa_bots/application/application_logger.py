"""Activity log + progress reporting for one application run.

Log lines describe *what happened* ("14 fields detected"), never field values,
so the log can be shown to staff without leaking candidate data. Entries are
buffered and sent to the backend with the next progress report.
"""
import time


class ApplicationLogger:
    def __init__(self):
        self.entries = []       # kept locally too (useful in tests / the run log file)
        self._pending = []

    def _add(self, level, message):
        entry = {'level': level, 'message': str(message)[:500]}
        self.entries.append({**entry, 'at': time.strftime('%H:%M:%S')})
        self._pending.append(entry)
        print(f'{time.strftime("%H:%M:%S")} [{level}] {message}', flush=True)

    def info(self, message):
        self._add('info', message)

    def warning(self, message):
        self._add('warning', message)

    def error(self, message):
        self._add('error', message)

    def drain(self):
        """Entries not yet sent to the backend."""
        pending, self._pending = self._pending, []
        return pending
