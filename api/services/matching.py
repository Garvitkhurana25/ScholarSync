"""Smart matching: which student profiles match a given opportunity.

Matching is deliberately simple and explainable:
  * the opportunity's type must be in the student's preferred types, and
  * at least ``MATCH_MIN_KEYWORDS`` of the student's skill keywords must
    appear (substring) in the opportunity's title/description/eligibility.
"""
import logging
import re
import threading

from django.conf import settings
from django.db import connections
from django.utils import timezone

from api.models import Notification, Opportunity, StudentProfile
from api.services.notifications import send_notification_email

logger = logging.getLogger(__name__)

# Number of keyword hits required for a match.
MATCH_MIN_KEYWORDS = 1


def skill_keywords(profile):
    """Split a profile's free-text skills into lowercase keyword strings."""
    raw = profile.skills or ''
    keywords = []
    for part in re.split(r'[,;|\n]+', raw):
        part = part.strip().lower()
        if part:
            keywords.append(part)
    return keywords


def profile_keywords(profile):
    """Combined keyword source: typed skills plus resume-derived keywords.

    ``resume_keywords`` is a structured dict (skills + section keywords) for
    new uploads, or a flat list for legacy rows; both are flattened here.
    """
    stored = profile.resume_keywords or []
    if isinstance(stored, dict):
        stored = [item for values in stored.values() for item in (values or [])]
    resume_terms = {str(k).strip().lower() for k in stored if str(k).strip()}
    return set(skill_keywords(profile)) | resume_terms


def matches(profile, opportunity):
    """Return True when an opportunity fits a profile."""
    preferred = profile.preferred_type_list()  # lowercased by the model
    if preferred and opportunity.opportunity_type.lower() not in preferred:
        return False

    keywords = profile_keywords(profile)
    if not keywords:
        return False

    haystack = ' '.join(filter(None, [
        opportunity.title,
        opportunity.description,
        opportunity.eligibility_criteria,
    ])).lower()

    hits = sum(1 for kw in keywords if kw in haystack)
    return hits >= MATCH_MIN_KEYWORDS


def create_and_send(profile, opportunity, force=False):
    """Create a Notification (deduplicated) and send the email once.

    When ``force`` is True (resume (re)upload), re-alert even if the pair
    already has a notification: reset it to unread, bump its timestamp and
    send the email again - so every resume update produces a fresh alert.
    """
    notification, created = Notification.objects.get_or_create(
        student=profile,
        opportunity=opportunity,
        defaults={'channel': 'both'},
    )
    if created or force:
        if force and not created:
            notification.is_read = False
            notification.sent_at = timezone.now()
            notification.save(update_fields=['is_read', 'sent_at'])
        send_notification_email(profile, opportunity, notification)
    return notification


def match_new_opportunity(opportunity):
    """Called after a new opportunity is saved: alert every matching profile."""
    for profile in StudentProfile.objects.filter(is_active=True):
        if matches(profile, opportunity):
            create_and_send(profile, opportunity)


def match_student(profile, force=False, sync=False):
    """Called after a profile changes: scan existing active opportunities.

    Only genuinely new (student, opportunity) pairs get an alert + email; pairs
    that were already notified are left exactly as they are (a read alert stays
    read). ``force=True`` re-alerts every match anyway (not used by the app).

    ``sync=True`` (resume re-run) also clears alerts that are no longer
    required - opportunities that stopped matching or are no longer active - so
    the student sees only current alerts.
    """
    opportunities = Opportunity.objects.filter(status='active', is_active=True)
    matched_ids = []
    for opportunity in opportunities:
        if matches(profile, opportunity):
            matched_ids.append(opportunity.pk)
            create_and_send(profile, opportunity, force=force)
    if sync:
        profile.notifications.exclude(opportunity_id__in=matched_ids).delete()


# --- Resume-to-internship compatibility -------------------------------------

# Without listed skills we can only judge by raw keyword overlap.
KEYWORD_BASE = 40
KEYWORD_STEP = 15
KEYWORD_CAP = 95
WEAK_CREDIT = 0.5


def _norm_skill(value):
    return re.sub(r'[^a-z0-9+#. ]', ' ', str(value).lower()).strip()


def score_internship(profile, opportunity):
    """Compatibility between a profile/resume and an internship (backend-only).

    * When the listing names technical skills (``internship_meta``), score is
      skill coverage: each required skill the student has counts 1, a skill that
      only appears somewhere in the resume text counts as *weak* (0.5), and a
      missing one counts 0.
    * Otherwise it falls back to the existing keyword-overlap rule used for
      alerts: ``40 + 15 per keyword hit`` (capped at 95), 0 for no overlap.

    Returns ``{'score', 'basis', 'matched', 'weak', 'missing', 'required'}``.
    """
    from api.services.candidate import candidate_skills
    from api.services.internship_meta import display_skill, required_skills

    required = required_skills(opportunity)
    have = {_norm_skill(s) for s in candidate_skills(profile)} | profile_keywords(profile)
    resume_text = (profile.resume_text or '').lower()

    if required:
        matched, weak, missing = [], [], []
        for skill in required:
            if _norm_skill(skill) in have:
                matched.append(skill)
            elif resume_text and re.search(rf'\b{re.escape(skill)}\b', resume_text):
                weak.append(skill)
            else:
                missing.append(skill)
        points = len(matched) + WEAK_CREDIT * len(weak)
        score = round(100 * points / len(required))
        basis = 'skills'
        shown = [[display_skill(s) for s in group] for group in (matched, weak, missing, required)]
    else:
        haystack = ' '.join(filter(None, [
            opportunity.title, opportunity.description, opportunity.eligibility_criteria])).lower()
        hits = sorted(k for k in profile_keywords(profile) if k in haystack)
        score = min(KEYWORD_CAP, KEYWORD_BASE + KEYWORD_STEP * len(hits)) if hits else 0
        basis = 'keywords'
        shown = [[display_skill(h) for h in hits][:8], [], [], []]

    return {
        'score': int(score),
        'basis': basis,
        'matched': shown[0],
        'weak': shown[1],
        'missing': shown[2],
        'required': shown[3],
    }


# --- Background matching -----------------------------------------------------
# Matching a profile against hundreds of opportunities sends one alert email per
# match. Done inside a web request that takes minutes (and made the resume bot
# time out), so views hand it to a worker thread and return immediately.

_running = set()
_running_lock = threading.Lock()


def match_student_background(profile, force=False, sync=False):
    """Run ``match_student`` without blocking the caller.

    Runs inline when ``settings.MATCH_ASYNC`` is false (tests, management
    commands). A profile that is already being matched is not started twice.
    """
    if not getattr(settings, 'MATCH_ASYNC', False):
        match_student(profile, force=force, sync=sync)
        return None

    profile_id = profile.pk
    with _running_lock:
        if profile_id in _running:
            return None
        _running.add(profile_id)

    def work():
        try:
            match_student(StudentProfile.objects.get(pk=profile_id), force=force, sync=sync)
        except Exception:  # never let a worker thread die silently
            logger.exception('Background matching failed for profile %s', profile_id)
        finally:
            with _running_lock:
                _running.discard(profile_id)
            connections.close_all()

    thread = threading.Thread(target=work, name=f'match-profile-{profile_id}', daemon=True)
    thread.start()
    return thread
