"""Cleaning and storage of scraped opportunity records.

The RPA bots send raw records; this module is the authoritative place that
normalizes them (text, URLs, dates), deduplicates on ``application_link`` and
writes new rows plus a ``BotRun`` telemetry record.
"""
from datetime import datetime

from django.utils import timezone

from api.models import BotRun, Opportunity


# Formats tried, in order, when parsing a deadline string.
DATE_FORMATS = (
    '%Y-%m-%d',
    '%d-%m-%Y',
    '%d/%m/%Y',
    '%m/%d/%Y',
    '%d %b %Y',
    '%d %B %Y',
    '%B %d, %Y',
    '%Y/%m/%d',
)


def clean_text(value):
    """Trim and collapse any internal whitespace."""
    if not value:
        return ''
    return ' '.join(str(value).split())


def clean_url(value):
    """Return a usable absolute URL, defaulting to https."""
    url = clean_text(value)
    if not url:
        return ''
    if not url.startswith(('http://', 'https://')):
        url = 'https://' + url
    return url


def parse_date(value):
    """Best-effort parse of common deadline strings; None when unparseable."""
    if not value:
        return None
    text = str(value).strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def normalize_type(value):
    """Map a raw opportunity_type value to the model choices."""
    if not value:
        return None
    v = str(value).strip().lower()
    if 'scholar' in v:
        return 'Scholarship'
    if 'intern' in v:
        return 'Internship'
    return None


def clean_record(raw):
    """Turn a raw scraped dict into a clean dict or raise ValueError."""
    if not isinstance(raw, dict):
        raise ValueError('record must be an object')

    title = clean_text(raw.get('title'))
    if not title:
        raise ValueError('missing title')

    opportunity_type = normalize_type(raw.get('opportunity_type'))
    if not opportunity_type:
        raise ValueError(f"unknown opportunity_type: {raw.get('opportunity_type')!r}")

    link = clean_url(raw.get('application_link'))
    if not link:
        raise ValueError('missing application_link')

    return {
        'title': title,
        'opportunity_type': opportunity_type,
        'description': clean_text(raw.get('description')),
        'eligibility_criteria': clean_text(raw.get('eligibility_criteria')),
        'application_link': link,
        'deadline': parse_date(raw.get('deadline')),
        'source': clean_text(raw.get('source'))[:50],
    }


def ingest_batch(source, items):
    """Clean and store a batch of raw records.

    Returns a dict with the ``BotRun`` plus the saved / duplicate / error
    lists so callers can trigger side effects (e.g. matching) afterwards.
    """
    run = BotRun.objects.create(
        source=(source or 'unknown'),
        records_found=len(items),
        status='running',
    )
    saved = []
    duplicates = []
    errors = []

    for raw in items:
        try:
            cleaned = clean_record(raw)
        except ValueError as exc:
            errors.append({'record': raw, 'error': str(exc)})
            continue

        cleaned['source'] = cleaned['source'] or source or 'unknown'
        opportunity, created = Opportunity.objects.get_or_create(
            application_link=cleaned['application_link'],
            defaults=cleaned,
        )
        if created:
            saved.append(opportunity)
        else:
            duplicates.append(opportunity)

    run.records_saved = len(saved)
    run.duplicates_skipped = len(duplicates)
    run.errors = len(errors)
    if errors and not saved:
        run.status = 'failed'
    elif errors:
        run.status = 'partial'
    else:
        run.status = 'success'
    run.finished_at = timezone.now()
    run.save()

    return {'run': run, 'saved': saved, 'duplicates': duplicates, 'errors': errors}
