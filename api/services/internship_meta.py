"""Structured internship details derived from an ``Opportunity``.

``Opportunity`` only stores title / description / eligibility text (scrapers
write e.g. ``"Internship at ACME — Stipend: ₹10,000 /month"``). Rather than
change the schema and the ingest pipeline, the details the UI needs are parsed
from that text here. Anything that cannot be found is returned as ``''`` /
``[]`` - values are never invented.
"""
import re

from api.services.resume import extract_skills

COMPANY_RE = re.compile(r'Internship at\s+(.+?)(?:\s+[—–-]\s+Stipend:|$)', re.I)
STIPEND_RE = re.compile(r'Stipend:\s*(.+?)(?:\s+[—–]\s+|$)', re.I)
DURATION_RE = re.compile(r'(\d+\s*(?:-|to)?\s*\d*\s*(?:months?|weeks?))', re.I)
LOCATION_RE = re.compile(
    r'\b(?:Location|Based in|Based at)\s*[:\-]\s*([A-Za-z][A-Za-z ,/]+?)(?:[.;|]|\s{2,}|$)', re.I)
REMOTE_RE = re.compile(r'\b(remote|work from home|wfh)\b', re.I)
HYBRID_RE = re.compile(r'\bhybrid\b', re.I)
ONSITE_RE = re.compile(r'\b(on-?site|in-?office|office)\b', re.I)

# Common Indian cities seen on the supported sites, used when no explicit
# "Location:" label is present.
CITIES = (
    'Ahmedabad', 'Bengaluru', 'Bangalore', 'Mumbai', 'Delhi', 'New Delhi', 'Pune',
    'Hyderabad', 'Chennai', 'Kolkata', 'Gurgaon', 'Gurugram', 'Noida', 'Jaipur',
    'Surat', 'Vadodara', 'Indore', 'Bhopal', 'Chandigarh', 'Kochi', 'Lucknow',
)

UPPER = {'sql', 'aws', 'api', 'html', 'css', 'nlp', 'llm', 'oop', 'gcp', 'ios', 'php', 'c', 'c++', 'c#', 'rest'}

# Skills whose canonical casing is not simple Title Case. Each form normalises
# back to the lower-case key used by the matcher (non-alphanumerics -> space).
CASING = {
    'postgresql': 'PostgreSQL', 'mysql': 'MySQL', 'mongodb': 'MongoDB', 'sqlite': 'SQLite',
    'javascript': 'JavaScript', 'typescript': 'TypeScript', 'fastapi': 'FastAPI',
    'tensorflow': 'TensorFlow', 'pytorch': 'PyTorch', 'powershell': 'PowerShell',
    'github actions': 'GitHub Actions', 'power bi': 'Power BI', 'ci cd': 'CI/CD',
    'scikit learn': 'scikit-learn', 'restful api': 'RESTful API',
}


def display_skill(skill):
    s = str(skill).strip()
    low = s.lower()
    if low in CASING:
        return CASING[low]
    if low in UPPER:
        return s.upper()
    return s.title() if s.islower() else s


def _text(opportunity):
    return ' '.join(filter(None, [
        opportunity.title, opportunity.description, opportunity.eligibility_criteria]))


def required_skills(opportunity):
    """Technical skills mentioned in the listing (lower-case, sorted)."""
    technical, _ = extract_skills(_text(opportunity))
    return technical


def describe(opportunity):
    text = _text(opportunity)
    description = opportunity.description or ''

    company = ''
    m = COMPANY_RE.search(description)
    if m and not re.match(r'^listing from', m.group(1), re.I):
        company = m.group(1).strip()

    stipend = ''
    m = STIPEND_RE.search(description)
    if m:
        stipend = m.group(1).strip()

    duration = ''
    m = DURATION_RE.search(text)
    if m:
        duration = ' '.join(m.group(1).split())

    work_mode = ''
    if HYBRID_RE.search(text):
        work_mode = 'Hybrid'
    elif REMOTE_RE.search(text):
        work_mode = 'Remote'
    elif ONSITE_RE.search(text):
        work_mode = 'On-site'

    location = ''
    m = LOCATION_RE.search(text)
    if m:
        location = m.group(1).strip(' ,')
    else:
        for city in CITIES:
            if re.search(rf'\b{city}\b', text, re.I):
                location = city
                break

    return {
        'id': opportunity.pk,
        'title': opportunity.title,
        'company': company,
        'location': location,
        'work_mode': work_mode,
        'stipend': stipend,
        'duration': duration,
        'skills': [display_skill(s) for s in required_skills(opportunity)],
        'source': opportunity.source,
        'description': description,
        'eligibility': opportunity.eligibility_criteria or '',
        'application_url': opportunity.application_link,
        'posted_at': opportunity.date_scraped.isoformat() if opportunity.date_scraped else None,
        'deadline': opportunity.deadline.isoformat() if opportunity.deadline else None,
    }
