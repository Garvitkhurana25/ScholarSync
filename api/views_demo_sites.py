"""Public demo career pages used to demonstrate one-click automatic apply.

They behave like real public application forms - no login, registration or
OTP, a real multipart POST with server-side validation, and a confirmation
page - but belong to fictional companies, so testing never sends anything to a
real employer. ``securecorp`` shows a CAPTCHA to demonstrate the BLOCKED
status. Enabled only when ``settings.ENABLE_DEMO_SITES`` is true.
"""
import hashlib
import html
import re
import time

from django.conf import settings
from django.http import Http404, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

RECEIVED = []   # most recent submissions (metadata), for tests / the demo

STYLE = """<style>
body{font-family:system-ui,sans-serif;max-width:680px;margin:2rem auto;padding:0 1rem;color:#222}
label{display:block;margin:.8rem 0 .2rem;font-weight:600}input,select,textarea{width:100%;padding:.5rem;box-sizing:border-box}
button{margin-top:1.2rem;padding:.7rem 1.4rem;background:#1b5e20;color:#fff;border:0;border-radius:4px;font-size:1rem}
.err{background:#fdecea;border:1px solid #f5a5a0;padding:.6rem;margin:1rem 0}.ok{background:#e8f5e9;padding:1rem;border:1px solid #81c784}
.hidden-file{display:none}.req:after{content:" *";color:#c00}small{color:#666}
</style>"""


def _field(kind, name, label, required=False, **attrs):
    req = ' required' if required else ''
    cls = ' class="req"' if required else ''
    extra = ''.join(f' {k.replace("_", "-")}="{html.escape(str(v))}"' for k, v in attrs.items())
    if kind == 'textarea':
        control = f'<textarea id="{name}" name="{name}" rows="4"{req}{extra}></textarea>'
    else:
        control = f'<input id="{name}" type="{kind}" name="{name}"{req}{extra}>'
    return f'<label for="{name}"{cls}>{html.escape(label)}</label>{control}' if label else control


def _select(name, label, options, required=False):
    opts = ''.join(f'<option value="{html.escape(o) if i else ""}">{html.escape(o)}</option>'
                   for i, o in enumerate(options))
    cls = ' class="req"' if required else ''
    req = ' required' if required else ''
    return f'<label for="{name}"{cls}>{html.escape(label)}</label><select id="{name}" name="{name}"{req}>{opts}</select>'


YEARS = ['Select year', '2025', '2026', '2027', '2028']

SITES = {
    # Labelled fields with clear names.
    'acme': {
        'company': 'Acme Labs', 'role': 'Python Developer Intern',
        'required': {'full_name': 'Full Name', 'email': 'Email', 'phone': 'Phone', 'college': 'College',
                     'degree': 'Degree', 'motivation': 'Why are you interested in this internship?'},
        'file_field': 'resume', 'file_required': True,
        'body': lambda: ''.join([
            _field('text', 'full_name', 'Full Name', True),
            _field('email', 'email', 'Email', True),
            _field('tel', 'phone', 'Phone', True),
            _field('text', 'college', 'College / University', True),
            _field('text', 'degree', 'Degree', True),
            _select('grad_year', 'Graduation Year', YEARS),
            _field('text', 'city', 'City'),
            _field('url', 'linkedin', 'LinkedIn Profile'),
            _field('url', 'github', 'GitHub Profile'),
            _field('file', 'resume', 'Resume (PDF or DOCX)', True),
            _field('textarea', 'motivation', 'Why are you interested in this internship?', True),
        ]),
        'submit': 'Submit Application',
    },
    # Different wording, a dropdown, a hidden styled file input.
    'northwind': {
        'company': 'Northwind Traders', 'role': 'Web Developer Intern',
        'required': {'cand_name': 'Candidate Name', 'mail': 'E-mail ID', 'mobile': 'Mobile Number',
                     'institute': 'Institute', 'qualification': 'Qualification',
                     'skills_txt': 'Key skills', 'about': 'Tell us about yourself'},
        'file_field': 'cv_file', 'file_required': True,
        'body': lambda: ''.join([
            _field('text', 'cand_name', 'Candidate Name', True),
            _field('email', 'mail', 'E-mail ID', True),
            _field('tel', 'mobile', 'Mobile Number', True),
            _field('text', 'institute', 'Institute', True),
            _select('qualification', 'Qualification', ['Select qualification', 'B.Tech', 'BCA', 'MCA', 'MBA', 'Other'], True),
            _field('text', 'yr', '', placeholder='Year of graduation'),
            _field('textarea', 'skills_txt', 'Key skills', True),
            _field('textarea', 'about', 'Tell us about yourself', True),
            _field('textarea', 'prev_exp', 'Previous experience'),
            _field('url', 'site', 'Portfolio URL'),
            _field('text', 'exp_stipend', 'Expected stipend (optional)'),
            '<label for="cv_file" class="req">Upload your CV</label>'
            '<input id="cv_file" class="hidden-file" type="file" name="cv_file" required>',
        ]),
        'submit': 'Apply Now',
    },
    # Placeholder-only fields, split names, a required Yes/No question.
    'globex': {
        'company': 'Globex Corporation', 'role': 'Backend Intern',
        'required': {'fname': 'First name', 'lname': 'Last name', 'contact_email': 'Email',
                     'contact_phone': 'Phone', 'fulltime': 'Available for a full-time internship?',
                     'why_select': 'Why should we select you?'},
        'file_field': 'resume_upload', 'file_required': True,
        'body': lambda: ''.join([
            _field('text', 'fname', '', True, placeholder='First name', aria_label='First name'),
            _field('text', 'lname', '', True, placeholder='Last name', aria_label='Last name'),
            _field('email', 'contact_email', '', True, placeholder='Email address'),
            _field('tel', 'contact_phone', '', True, placeholder='10-digit mobile number'),
            _field('text', 'loc', '', placeholder='Current city'),
            _field('text', 'uni', '', placeholder='University / College'),
            _field('text', 'course', '', placeholder='Course / Degree'),
            _field('url', 'gh', '', placeholder='GitHub profile URL'),
            _field('url', 'li', '', placeholder='LinkedIn profile URL'),
            '<fieldset><legend class="req">Are you available for a full-time internship?</legend>'
            '<label><input type="radio" name="fulltime" value="Yes" required style="width:auto"> Yes</label>'
            '<label><input type="radio" name="fulltime" value="No" style="width:auto"> No</label></fieldset>',
            _field('textarea', 'why_select', 'Why should we select you?', True),
            _field('textarea', 'skills_desc', 'Describe your skills'),
            _field('file', 'resume_upload', 'Resume', True),
        ]),
        'submit': 'Send Application',
    },
    # A human check: the bot must stop here (BLOCKED).
    'securecorp': {
        'company': 'SecureCorp', 'role': 'Security Intern', 'captcha': True,
        'required': {'full_name': 'Full Name', 'email': 'Email'},
        'file_field': 'resume', 'file_required': False,
        'body': lambda: ''.join([
            _field('text', 'full_name', 'Full Name', True),
            _field('email', 'email', 'Email', True),
            '<div class="g-recaptcha" data-sitekey="demo" style="margin:1rem 0;padding:1.5rem;border:1px solid #aaa">'
            "☐ I'm not a robot (reCAPTCHA)</div>",
        ]),
        'submit': 'Submit Application',
    },
}


def _page(site, errors=()):
    cfg = SITES[site]
    banner = ''
    if errors:
        banner = '<div class="err"><b>Please fix the following:</b><ul>' + ''.join(
            f'<li>{html.escape(e)}</li>' for e in errors) + '</ul></div>'
    return (f'<!doctype html><html><head><meta charset="utf-8"><title>{cfg["role"]} - {cfg["company"]}</title>'
            f'{STYLE}</head><body><h1>{cfg["role"]}</h1><p>{cfg["company"]} &middot; Apply below - no account needed.</p>'
            f'{banner}<form method="post" enctype="multipart/form-data" novalidate>{cfg["body"]()}'
            f'<button type="submit">{cfg["submit"]}</button></form></body></html>')


def _validate(site, post, files):
    cfg = SITES[site]
    errors = []
    for name, label in cfg['required'].items():
        if not str(post.get(name, '')).strip():
            errors.append(f'{label} is required')
    email = post.get('email') or post.get('mail') or post.get('contact_email') or ''
    if email and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email):
        errors.append('Email address is not valid')
    phone = re.sub(r'\D', '', post.get('phone') or post.get('mobile') or post.get('contact_phone') or '')
    if (post.get('phone') or post.get('mobile') or post.get('contact_phone')) and len(phone) < 10:
        errors.append('Phone number must have at least 10 digits')
    upload = files.get(cfg['file_field'])
    if cfg['file_required'] and (upload is None or not upload.size):
        errors.append('Resume is required')
    if cfg.get('captcha'):
        errors.append('Human verification (CAPTCHA) was not completed')
    return errors, upload


@csrf_exempt
def demo_site_view(request, name):
    if not settings.ENABLE_DEMO_SITES or name not in SITES:
        raise Http404()
    if request.method != 'POST':
        return HttpResponse(_page(name))

    errors, upload = _validate(name, request.POST, request.FILES)
    if errors:
        return HttpResponse(_page(name, errors), status=200)
    reference = 'DEMO-' + hashlib.sha1(f'{name}{time.time()}'.encode()).hexdigest()[:8].upper()
    RECEIVED.append({
        'site': name, 'reference': reference, 'received_at': time.time(),
        'fields': {k: v for k, v in request.POST.items()},
        'file': {'name': upload.name, 'size': upload.size} if upload else None,
    })
    del RECEIVED[:-20]
    cfg = SITES[name]
    return HttpResponse(
        f'<!doctype html><html><head><meta charset="utf-8"><title>Application received</title>{STYLE}</head><body>'
        f'<div class="ok"><h1>Thank you for applying!</h1>'
        f'<p>Your application for {html.escape(cfg["role"])} at {html.escape(cfg["company"])} has been received.</p>'
        f'<p>Reference: <b>{reference}</b></p></div></body></html>')


def demo_received_view(request):
    """Recent demo submissions (loopback only) - proof the form really arrived."""
    if not settings.ENABLE_DEMO_SITES or request.META.get('REMOTE_ADDR') not in ('127.0.0.1', '::1'):
        raise Http404()
    return JsonResponse({'received': RECEIVED})
