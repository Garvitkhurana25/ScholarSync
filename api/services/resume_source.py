"""Resume source folders: where the RPA bot looks for the resume on disk.

The Profile page stores one or more folders (primary ``resume_folder`` plus any
``extra_resume_folders``). The bot reads those paths from a small JSON config
file written here, so the folder list the user configures in the web UI and the
folders the bot scans stay in sync.

Only the file's path + mtime are compared for change detection - the file
contents are never read by Django; the bot does the actual fetch.
"""
import datetime
import glob
import json
import os
import re
from pathlib import Path

from django.utils import timezone

from api.services.resume import ALLOWED_EXTENSIONS

BOT_CONFIG_PATH = Path(__file__).resolve().parent.parent.parent / 'rpa_bots' / 'resume_sources.json'


def default_folder():
    """The usual Windows Desktop path for the logged-in OS user."""
    return str(Path.home() / 'Desktop')


def resolve_folders(profile):
    """Primary folder + extras; fall back to the Desktop when nothing is set."""
    folders = []
    if profile.resume_folder:
        folders.append(profile.resume_folder)
    folders.extend(f or '' for f in (profile.extra_resume_folders or []))
    folders = [f for f in folders if f]
    return folders or [default_folder()]


# Filename heuristics so a newer certificate/completion PDF doesn't get picked
# over the actual resume. Kept in sync with rpa_bots/windows_explorer.py.
RESUME_NAME_MARKERS = ('resume', 'curriculumvitae', 'curriculum vitae')
CERTIFICATE_NAME_MARKERS = (
    'certificate', 'certificat', 'completion', 'badge', 'course', 'coursera',
    'udemy', 'accomplishment', 'transcript', 'grade', 'score', 'cert',
)


def _is_resume_named(name):
    lower = name.lower()
    if any(marker in lower for marker in RESUME_NAME_MARKERS):
        return True
    return re.search(r'(^|[\s_.-])cv($|[\s_.-])', lower) is not None


def _is_certificate_named(name):
    lower = name.lower()
    return any(marker in lower for marker in CERTIFICATE_NAME_MARKERS)


def _pick_resume(candidates):
    """Choose the resume from a list of .pdf/.docx paths.

    Prefers files whose name signals a resume/CV; otherwise drops obvious
    certificate/completion documents; otherwise falls back to the newest file.
    """
    def newest(files):
        return max(files, key=os.path.getmtime) if files else None

    named = [f for f in candidates if _is_resume_named(os.path.basename(f))]
    if named:
        return newest(named)
    not_cert = [f for f in candidates if not _is_certificate_named(os.path.basename(f))]
    if not_cert:
        return newest(not_cert)
    return newest(candidates)


def newest_resume_in(folders):
    """Return ``(path, modified_dt)`` of the best resume .pdf/.docx across folders.

    Missing folders are skipped. ``(None, None)`` when nothing is found.
    ``modified_dt`` is a timezone-aware ``datetime`` (from the file mtime).
    """
    candidates = []
    for folder in folders:
        expanded = os.path.expandvars(os.path.expanduser(folder))
        if not os.path.isdir(expanded):
            continue
        for ext in ALLOWED_EXTENSIONS:
            candidates.extend(glob.glob(os.path.join(expanded, '*' + ext)))
    if not candidates:
        return None, None
    best_path = _pick_resume(candidates)
    modified = timezone.make_aware(
        datetime.datetime.fromtimestamp(os.path.getmtime(best_path)),
        timezone.get_current_timezone(),
    )
    return best_path, modified


def write_bot_config(profile, session_key, csrf_token=''):
    """Persist the folder list + login session for the RPA bot to consume.

    The bot authenticates by injecting ``session_key`` as the Django session
    cookie in its browser, so no portal password is needed.
    """
    config = {
        'folders': resolve_folders(profile),
        'session_key': session_key,
        'csrf_token': csrf_token,
    }
    BOT_CONFIG_PATH.write_text(
        json.dumps(config, indent=2), encoding='utf-8',
    )
    return config


def list_resumes_in(folders, limit=8):
    """Ranked resume candidates across folders (best first).

    Same heuristic as ``_pick_resume``: resume/CV-named files first, then other
    non-certificate files, then certificates last; newest first within a tier.
    Returns a list of absolute paths.
    """
    candidates = []
    for folder in folders:
        expanded = os.path.expandvars(os.path.expanduser(folder))
        if not os.path.isdir(expanded):
            continue
        for ext in ALLOWED_EXTENSIONS:
            candidates.extend(glob.glob(os.path.join(expanded, '*' + ext)))

    def tier(path):
        name = os.path.basename(path)
        if _is_resume_named(name):
            return 0
        return 2 if _is_certificate_named(name) else 1

    ranked = sorted(candidates, key=lambda p: (tier(p), -os.path.getmtime(p)))
    return ranked[:limit]
