"""Pre-submit validation of a filled application form.

Nothing is submitted unless every required field really has a value in the
live page (not just in our data) and the obvious formats are right.
"""
import re

EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


def valid_email(value):
    return bool(EMAIL_RE.match((value or '').strip()))


def valid_phone(value):
    """7-15 digits once separators and a country code prefix are ignored."""
    digits = re.sub(r'\D', '', value or '')
    return 7 <= len(digits) <= 15


def validate_form(mapped, current_value):
    """Check each field of a mapped form.

    ``mapped``        - list of MappedField
    ``current_value`` - callable(MappedField) -> what the page currently holds
                        ('' when empty; 'file' for an attached upload).

    Returns a list of ``{'key', 'label', 'reason'}`` problems (empty = OK).
    """
    problems = []
    for m in mapped:
        d = m.descriptor
        label = d.label or d.aria_label or d.placeholder or d.name or d.id or d.key
        value = current_value(m)

        if d.required and not value:
            if d.kind == 'file':
                reason = 'Resume is required but not attached'
            elif d.kind in ('select', 'radio'):
                reason = 'Required choice has not been selected'
            elif d.kind == 'checkbox':
                reason = 'Required checkbox is not ticked'
            else:
                reason = 'Required field is empty'
            problems.append({'key': d.key, 'label': label, 'reason': reason})
            continue

        if value and (d.kind == 'email' or m.mapped_to == 'candidate.email') and not valid_email(value):
            problems.append({'key': d.key, 'label': label, 'reason': 'Email address is not valid'})
        elif value and (d.kind == 'tel' or m.mapped_to == 'candidate.phone') and not valid_phone(value):
            problems.append({'key': d.key, 'label': label, 'reason': 'Phone number looks invalid'})
    return problems
