"""Internship application workflow: state machine, review/approval gating and
the reports sent back by the browser-automation runner.

Safety rules enforced here (not only in the UI):
  * ``submit`` needs status ``ready`` AND an explicit ``approved=True``;
  * the runner can only *prepare* a form - the submit click happens when it
    later receives the ``submit`` command that ``submit()`` issues;
  * a student can only touch their own applications (views scope by profile).
"""
import hashlib
import hmac
import os
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from api.models import ApplicationField, ApplicationLog, ApplicationScreenshot, InternshipApplication, Opportunity
from api.services.answers import generate_answers
from api.services.application_sites import resolve_site
from api.services.automation import launch_runner
from api.services.candidate import build_candidate, missing_profile_fields
from api.services.matching import score_internship
from api.services.resume_source import list_resumes_in, newest_resume_in, resolve_folders

# Allowed status transitions. Same-status updates are always fine.
TRANSITIONS = {
    'draft': {'preparing', 'failed', 'withdrawn'},
    'preparing': {'needs_review', 'ready', 'failed', 'blocked', 'withdrawn'},
    'needs_review': {'ready', 'preparing', 'failed', 'blocked', 'withdrawn'},
    'ready': {'submitted', 'needs_review', 'preparing', 'failed', 'blocked', 'withdrawn'},
    'failed': {'preparing', 'withdrawn'},
    'blocked': {'preparing', 'withdrawn'},
    'submitted': set(),
    'withdrawn': {'draft'},
}

HEARTBEAT_ALIVE = timedelta(seconds=30)
PREPARING_TIMEOUT = timedelta(seconds=120)

COMMANDS = {'resume', 'apply_review', 'submit', 'cancel'}

# Statuses in which the student may edit fields / answers.
EDITABLE = {'draft', 'needs_review', 'ready', 'failed', 'blocked'}


class ApplicationError(Exception):
    """A rule violation; ``status_code`` is the HTTP status the view returns."""

    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


# --- helpers -----------------------------------------------------------------


def log(application, message, level='info'):
    return ApplicationLog.objects.create(application=application, level=level, message=message[:500])


def set_status(application, new_status, **extra):
    if new_status != application.status and new_status not in TRANSITIONS[application.status]:
        raise ApplicationError(
            f'Cannot move an application from {application.status} to {new_status}.', 409)
    application.status = new_status
    for key, value in extra.items():
        setattr(application, key, value)
    application.save()


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def verify_token(application, token):
    if not token or not application.bot_token_hash:
        return False
    return hmac.compare_digest(application.bot_token_hash, hash_token(token))


def runner_alive(application):
    beat = application.runner_heartbeat
    return bool(beat and timezone.now() - beat <= HEARTBEAT_ALIVE)


def merged_answers(application):
    answers = dict(application.generated_answers or {})
    answers.update({k: v for k, v in (application.student.application_answers or {}).items() if str(v).strip()})
    answers.update({k: v for k, v in (application.answers or {}).items() if str(v).strip()})
    return answers


# --- resume ------------------------------------------------------------------


def resume_options(profile):
    """Resumes the student can pick: their uploaded one + ranked files on disk."""
    options = []
    if profile.has_resume():
        source_name = os.path.basename(profile.resume_source_path) if profile.resume_source_path else ''
        options.append({
            'source': 'profile',
            'path': '',
            'name': source_name or os.path.basename(profile.resume.name),
        })
    for path in list_resumes_in(resolve_folders(profile)):
        options.append({'source': 'disk', 'path': path, 'name': os.path.basename(path)})
    return options


def resume_is_usable(application):
    """True only when the selected resume still exists and is still the student's own.

    A saved choice is ignored if its file is gone, or if it points at the profile
    resume but the student has since removed it - so a stale snapshot is never
    shown (or uploaded) as "the selected resume".
    """
    path = application.resume_path
    if not path or not os.path.isfile(path):
        return False
    if application.resume_source == 'profile' and not application.student.has_resume():
        return False
    return True


def select_resume(application, source=None, path=None):
    """Point the application at a resume. By default ONLY the resume the student
    uploaded to their profile is used - nothing is picked automatically from disk;
    a file from their resume folders is used only when they choose it explicitly."""
    profile = application.student
    if source is None:
        source = 'profile'

    if source == 'profile':
        if not profile.has_resume():
            raise ApplicationError('Please upload your resume in your profile.')
        try:
            resolved = profile.resume.path
        except (ValueError, NotImplementedError):
            raise ApplicationError('The stored resume file is unavailable.')
        name = os.path.basename(profile.resume_source_path) if profile.resume_source_path \
            else os.path.basename(profile.resume.name)
    elif source == 'disk':
        allowed = list_resumes_in(resolve_folders(profile), limit=50)
        if path:
            # Only files inside the student's configured resume folders.
            if os.path.normcase(os.path.abspath(path)) not in {
                    os.path.normcase(os.path.abspath(p)) for p in allowed}:
                raise ApplicationError('That file is not in your resume folders.')
            resolved = path
        else:
            resolved, _ = newest_resume_in(resolve_folders(profile))
            if not resolved:
                raise ApplicationError('No resume (.pdf/.docx) found in your resume folders.')
        name = os.path.basename(resolved)
    else:
        raise ApplicationError('source must be "profile" or "disk".')

    if not os.path.isfile(resolved):
        raise ApplicationError('The selected resume file no longer exists.')
    application.resume_source = source
    application.resume_path = resolved
    application.resume_name = name
    application.save(update_fields=['resume_source', 'resume_path', 'resume_name', 'updated_at'])
    log(application, f'Resume selected: {name}')
    return application


# --- lifecycle ---------------------------------------------------------------


def refresh_match(application):
    result = score_internship(application.student, application.internship)
    application.match_score = result['score']
    application.match_detail = result
    application.save(update_fields=['match_score', 'match_detail', 'updated_at'])
    return result


def get_or_create_application(profile, internship):
    """Return ``(application, created)``; never creates a second row for the
    same student + internship."""
    if internship.opportunity_type != 'Internship':
        raise ApplicationError('Only internships can be applied to with ScholarSync.')
    existing = InternshipApplication.objects.filter(student=profile, internship=internship).first()
    if existing:
        return existing, False
    try:
        with transaction.atomic():
            application = InternshipApplication.objects.create(
                student=profile, internship=internship,
                application_url=internship.application_link,
            )
    except IntegrityError:  # lost a race with a concurrent request
        return InternshipApplication.objects.get(student=profile, internship=internship), False
    log(application, 'Application created')
    refresh_match(application)
    try:
        select_resume(application)
    except ApplicationError as exc:
        log(application, f'No resume selected yet: {exc.message}', 'warning')
    return application, True


def prepare(application):
    """Refresh score, resume and candidate snapshot. Safe to call repeatedly."""
    if application.status == 'withdrawn':
        set_status(application, 'draft', error_message='')
        log(application, 'Application reopened')
    refresh_match(application)
    if not application.resume_path or not os.path.isfile(application.resume_path):
        try:
            select_resume(application)
        except ApplicationError as exc:
            log(application, f'No resume selected yet: {exc.message}', 'warning')
    candidate = build_candidate(application.student)
    missing = missing_profile_fields(candidate)
    log(application, 'Profile loaded' + (f' (missing: {", ".join(missing)})' if missing else ''))
    return {'candidate': candidate, 'missing_profile_fields': missing}


def start_automation(application):
    if application.status in ('submitted', 'withdrawn'):
        raise ApplicationError(f'This application is {application.status}.', 409)
    if application.status == 'preparing' and runner_alive(application):
        raise ApplicationError('Browser automation is already running.', 409)

    refresh_match(application)
    if not resume_is_usable(application):
        raise ApplicationError('Please upload your resume in your profile.')
    candidate = build_candidate(application.student)
    missing = [k for k in ('name', 'email') if not candidate.get(k)]
    if missing:
        raise ApplicationError(
            f'Complete your profile first (missing: {", ".join(missing)}).')

    # A browser that is paused on a challenge / login is still open: tell it to
    # carry on instead of opening a second window.
    if runner_alive(application):
        set_status(application, 'preparing', error_message='', pending_command='resume',
                   current_step='Resuming', progress=max(application.progress, 20))
        log(application, 'Student asked to resume the paused browser session')
        return application, False

    if application.website:   # one-click flow: compose answers from the profile/resume first
        application.generated_answers = generate_answers(application.student, application.internship)
        application.save(update_fields=['generated_answers'])
        log(application, f'Prepared {len(application.generated_answers)} answer(s) from profile and resume')

    token = secrets.token_urlsafe(32)
    set_status(
        application, 'preparing', error_message='', pending_command='', queued_at=None,
        bot_token_hash=hash_token(token), current_step='Launching browser', progress=5,
        started_at=application.started_at or timezone.now(), attempts=application.attempts + 1,
        runner_heartbeat=None, submit_requested_at=None, confirmation_message='',
    )
    log(application, 'Browser automation requested')
    try:
        launch_runner(application, token)
    except Exception as exc:  # could not spawn the process
        set_status(application, 'failed', error_message=f'Could not start the browser automation: {exc}',
                   bot_token_hash='')
        log(application, 'Could not start the browser automation', 'error')
        advance_queue(application.student)
        raise ApplicationError(application.error_message, 500)
    return application, True


def save_draft(application, answers=None):
    if application.status not in EDITABLE:
        raise ApplicationError(f'A {application.status} application cannot be edited.', 409)
    if answers is not None:
        if not isinstance(answers, dict):
            raise ApplicationError('answers must be an object.')
        cleaned = {str(k)[:40]: str(v)[:4000] for k, v in answers.items()}
        application.answers = {**(application.answers or {}), **cleaned}
        application.save(update_fields=['answers', 'updated_at'])
        log(application, 'Draft saved')
    return application


def review(application, items=None, answers=None):
    """Record the student's edits/confirmations of detected fields."""
    if application.status not in ('needs_review', 'ready'):
        raise ApplicationError('There is nothing to review yet - run the browser automation first.', 409)

    by_key = {f.key: f for f in application.fields.all()}
    for item in items or []:
        field = by_key.get(item.get('key'))
        if field is None:
            raise ApplicationError(f'Unknown field: {item.get("key")!r}')
        if item.get('value') is not None:
            field.user_value = str(item['value'])[:4000]
        field.reviewed = bool(item.get('confirmed', True))
        field.save(update_fields=['user_value', 'reviewed'])
    if answers:
        save_draft(application, answers)

    remaining = sum(1 for f in application.fields.all() if f.needs_attention)
    application.reviewed_at = timezone.now()
    new_status = 'ready' if remaining == 0 else 'needs_review'
    set_status(application, new_status, reviewed_at=application.reviewed_at,
               pending_command='apply_review' if runner_alive(application) else '')
    log(application, f'Review saved ({remaining} field(s) still need review)')
    return application


def submit(application, approved):
    """Issue the submit command. Requires explicit approval and a ready form."""
    if approved is not True:
        raise ApplicationError('Explicit approval is required to submit (approved: true).')
    if application.status != 'ready':
        raise ApplicationError('The application is not ready to submit.', 409)
    if any(f.needs_attention for f in application.fields.all()):
        raise ApplicationError('Some fields still need your review.', 409)
    if not runner_alive(application):
        raise ApplicationError(
            'The automation browser is no longer open. Run the browser automation again '
            'to re-open the form, then submit.', 409)
    application.pending_command = 'submit'
    application.submit_requested_at = timezone.now()
    application.current_step = 'Submitting application'
    application.save(update_fields=['pending_command', 'submit_requested_at', 'current_step', 'updated_at'])
    log(application, 'Student approved submission')
    return application


def mark_submitted(application):
    """The student confirms they finished the submission in the browser."""
    if application.submit_requested_at is None or application.status not in ('ready', 'failed'):
        raise ApplicationError('Only an application you approved for submission can be marked submitted.', 409)
    set_status(application, 'submitted', submitted_at=timezone.now(), error_message='',
               current_step='Submitted', progress=100)
    log(application, 'Student confirmed the application was submitted')
    return application


def cancel(application):
    if application.status in ('submitted', 'withdrawn'):
        raise ApplicationError(f'A {application.status} application cannot be cancelled.', 409)
    command = 'cancel' if runner_alive(application) else ''
    set_status(application, 'withdrawn', pending_command=command, current_step='Withdrawn', queued_at=None)
    log(application, 'Application withdrawn')
    advance_queue(application.student)
    return application


def reconcile_stale(application):
    """Fail an application whose runner vanished while it was ``preparing``."""
    if application.status != 'preparing':
        return application
    last = application.runner_heartbeat or application.started_at or application.updated_at
    if timezone.now() - last > PREPARING_TIMEOUT:
        set_status(application, 'failed', pending_command='',
                   error_message='The automation stopped responding (browser closed or could not start). '
                                 'Click Resume Application to try again.')
        log(application, 'Automation stopped responding', 'error')
        advance_queue(application.student)
    return application


# --- runner side -------------------------------------------------------------


def bot_context(application):
    """Everything the runner needs. Contains no credentials."""
    from api.services.internship_meta import describe
    meta = describe(application.internship)
    return {
        'application_id': application.pk,
        'application_url': application.application_url,
        'source': application.internship.source,
        'job_title': application.internship.title,
        'company': meta['company'],
        'candidate': build_candidate(application.student),
        'resume': {'path': application.resume_path, 'name': application.resume_name},
        'answers': merged_answers(application),
        'site': application.website,
        'attempt': application.attempts,
        'auto_submit': application.auto_submit,
        # One-click runs trust composed + student-written answers; the final
        # approval (or auto-submit setting) is the review gate for them.
        'trusted_answers': sorted(k for k, v in merged_answers(application).items() if str(v).strip())
        if application.website else [],
        'screenshot_dir': str(screenshot_dir(application)),
        'fields': [{
            'key': f.key, 'value': f.value, 'user_value': f.user_value, 'reviewed': f.reviewed,
        } for f in application.fields.all()],
        'status': application.status,
    }


def consume_command(application):
    """Return and clear the pending command; doubles as a runner heartbeat."""
    command = application.pending_command
    application.runner_heartbeat = timezone.now()
    application.pending_command = ''
    application.save(update_fields=['runner_heartbeat', 'pending_command'])
    return command


FIELD_COPY = ('field_name', 'label', 'field_type', 'mapped_to', 'question_key', 'value',
              'confidence', 'required', 'requires_review', 'filled', 'options', 'review_reason')


def _sync_fields(application, incoming):
    existing = {f.key: f for f in application.fields.all()}
    seen = set()
    for raw in incoming:
        key = str(raw.get('key') or '')[:120]
        if not key:
            continue
        seen.add(key)
        field = existing.get(key) or ApplicationField(application=application, key=key)
        for attr in FIELD_COPY:
            if attr in raw:
                setattr(field, attr, raw[attr] if raw[attr] is not None or attr == 'mapped_to' else '')
        field.value = str(field.value or '')[:4000]
        field.options = list(field.options or [])[:100]
        field.save()
    application.fields.exclude(key__in=seen).delete()


def apply_report(application, payload):
    """Apply a progress/field/result report from the runner."""
    if application.status == 'withdrawn':
        for entry in payload.get('logs') or []:
            log(application, str(entry.get('message', '')), entry.get('level', 'info'))
        return application

    application.runner_heartbeat = timezone.now()
    if payload.get('step'):
        application.current_step = str(payload['step'])[:255]
    if isinstance(payload.get('progress'), int):
        application.progress = max(0, min(100, payload['progress']))
    flags = payload.get('flags') or {}
    for flag in ('form_detected', 'resume_uploaded'):
        if flag in flags:
            setattr(application, flag, bool(flags[flag]))
    application.save()

    for entry in payload.get('logs') or []:
        level = entry.get('level') if entry.get('level') in ('info', 'warning', 'error') else 'info'
        log(application, str(entry.get('message', '')), level)

    if isinstance(payload.get('fields'), list):
        _sync_fields(application, payload['fields'])

    for shot in payload.get('screenshots') or []:
        name = os.path.basename(str(shot.get('filename', '')))
        if name and os.path.isfile(screenshot_dir(application) / name):
            ApplicationScreenshot.objects.get_or_create(
                application=application, filename=name,
                defaults={'attempt': application.attempts or 1, 'stage': str(shot.get('stage', ''))[:40]})

    result = payload.get('result') or {}
    outcome = result.get('outcome')
    if outcome in ('filled', 'applied_review'):
        attention = sum(1 for f in application.fields.all() if f.needs_attention)
        if attention:
            set_status(application, 'needs_review', progress=90, error_message='',
                       current_step='Waiting for your review')
        else:
            set_status(application, 'ready', progress=100, error_message='',
                       current_step='Ready to submit')
            if application.auto_submit and application.website and outcome == 'filled':
                application.pending_command = 'submit'
                application.submit_requested_at = timezone.now()
                application.current_step = 'Submitting application'
                application.save(update_fields=['pending_command', 'submit_requested_at', 'current_step'])
                log(application, 'Confirmation not required - submitting automatically')
    elif outcome == 'blocked':
        # The runner stops after a block, so it must not look alive (a retry starts a new one).
        set_status(application, 'blocked', progress=application.progress, pending_command='',
                   runner_heartbeat=None,
                   error_message=str(result.get('error') or 'Human/security verification required.')[:2000],
                   current_step='Blocked')
    elif outcome == 'failed':
        set_status(application, 'failed', error_message=str(result.get('error') or 'Automation failed.')[:2000],
                   current_step=application.current_step or 'Failed')
    elif outcome == 'submitted':
        set_status(application, 'submitted', submitted_at=timezone.now(), progress=100,
                   error_message='', current_step='Submitted', runner_heartbeat=None,
                   confirmation_message=str(result.get('confirmation') or 'Application submitted')[:500],
                   submission_snapshot=_snapshot(application))
    elif outcome == 'submit_unconfirmed':
        set_status(application, 'ready', current_step='Submit clicked - confirm in the browser',
                   error_message=str(result.get('error') or ''))
    if not (application.status == 'ready' and application.auto_submit and application.submit_requested_at):
        if application.status != 'preparing':
            advance_queue(application.student)
    return application


def _snapshot(application):
    """What was submitted, kept on the record: {field label: value}."""
    out = {}
    for f in application.fields.all():
        label = (f.label or f.field_name or f.key)[:120]
        if f.field_type == 'file':
            if f.filled:
                out[label] = application.resume_name
        elif f.effective_value:
            out[label] = f.effective_value
    return out


def screenshot_dir(application):
    from pathlib import Path
    path = Path(settings.MEDIA_ROOT) / 'application_screenshots' / str(application.pk)
    path.mkdir(parents=True, exist_ok=True)
    return path


# --- one-click automatic apply -------------------------------------------------


def advance_queue(profile):
    """Start the next queued application when none is currently running.

    Applications run strictly one after another; a failure to start one is
    recorded on it and the queue moves on."""
    while not profile.applications.filter(status='preparing').exists():
        nxt = profile.applications.filter(queued_at__isnull=False).order_by('queued_at', 'id').first()
        if nxt is None:
            return
        try:
            start_automation(nxt)
        except ApplicationError as exc:
            nxt.refresh_from_db()
            if nxt.status != 'failed':
                set_status(nxt, 'failed', error_message=exc.message, queued_at=None)
            nxt.queued_at = None
            nxt.save(update_fields=['queued_at'])
            log(nxt, exc.message, 'error')


def auto_apply(profile, internship_ids):
    """Queue one-click applications for a few internships (sequential).

    Returns one result per requested internship: ``{internship_id, application_id,
    result, message}`` where result is queued | already_applied | in_progress |
    unsupported | not_found."""
    if not profile.auto_apply_enabled:
        raise ApplicationError('Auto Apply is switched off in your settings.')
    if not profile.has_resume():
        raise ApplicationError('Please upload your resume in your profile.')
    ids = list(dict.fromkeys(internship_ids))
    if not ids:
        raise ApplicationError('Select at least one internship.')
    limit = settings.MAX_AUTO_APPLY_BATCH
    if len(ids) > limit:
        raise ApplicationError(f'You can auto-apply to at most {limit} internships at a time.')

    results = []
    for internship_id in ids:
        entry = {'internship_id': internship_id, 'application_id': None, 'result': '', 'message': ''}
        results.append(entry)
        opp = Opportunity.objects.filter(pk=internship_id, opportunity_type='Internship').first()
        if opp is None:
            entry.update(result='not_found', message='Internship not found.')
            continue
        site_key, cfg = resolve_site(opp.application_link)
        existing = InternshipApplication.objects.filter(student=profile, internship=opp).first()
        if existing is not None:
            entry['application_id'] = existing.pk
            if existing.status == 'submitted':
                entry.update(result='already_applied', message='Already Applied')
                continue
            if existing.status == 'preparing' or existing.queued_at:
                entry.update(result='in_progress', message='Already running or queued.')
                continue
        if site_key is None:
            entry.update(result='unsupported', message=(
                'Automatic apply is not available for this website (it is not a supported public form). '
                'Use "Apply with ScholarSync" instead.'))
            continue
        application, _ = get_or_create_application(profile, opp)
        if application.status == 'withdrawn':
            set_status(application, 'draft', error_message='')
        application.website = site_key
        application.auto_submit = not profile.require_confirmation
        application.queued_at = timezone.now()
        application.error_message = ''
        application.save(update_fields=['website', 'auto_submit', 'queued_at', 'error_message', 'updated_at'])
        log(application, f'Queued for automatic apply ({cfg["label"]})')
        entry.update(application_id=application.pk, result='queued', message='Queued')
    advance_queue(profile)
    return results


def retry(application):
    """Run a failed / blocked / needs-review application again."""
    if application.status not in ('failed', 'blocked', 'needs_review', 'withdrawn', 'draft'):
        raise ApplicationError(f'A {application.status} application cannot be retried.', 409)
    if application.status == 'withdrawn':
        set_status(application, 'draft', error_message='')
    site_key, _ = resolve_site(application.application_url)
    if site_key is None:
        raise ApplicationError('Automatic apply is not available for this website.')
    results = auto_apply(application.student, [application.internship_id])
    application.refresh_from_db()
    if results[0]['result'] not in ('queued', 'in_progress'):
        raise ApplicationError(results[0]['message'] or 'Could not retry.', 409)
    return application


# --- counts / statistics -----------------------------------------------------


def field_counts(application):
    fields = list(application.fields.all())
    needs = sum(1 for f in fields if f.needs_attention)
    completed = sum(1 for f in fields if f.filled and not f.needs_attention)
    completed += sum(1 for f in fields if not f.filled and f.reviewed and f.effective_value)
    return {'detected': len(fields), 'completed': completed, 'needs_review': needs}


def application_stats():
    from django.db.models import Count
    qs = InternshipApplication.objects
    by_status = dict(qs.values_list('status').annotate(c=Count('id')).order_by())
    by_source = dict(qs.values_list('internship__source').annotate(c=Count('id')).order_by())
    return {
        'total': qs.count(),
        'submitted': by_status.get('submitted', 0),
        'needs_review': by_status.get('needs_review', 0),
        'failed': by_status.get('failed', 0),
        'in_progress': sum(by_status.get(s, 0) for s in ('draft', 'preparing', 'ready')),
        'by_status': by_status,
        'by_source': dict(sorted(by_source.items(), key=lambda kv: -kv[1])),
    }
