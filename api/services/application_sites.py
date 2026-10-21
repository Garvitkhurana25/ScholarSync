"""Which websites support one-click "Apply Automatically".

Only public application forms (no login, registration, OTP or CAPTCHA) are
listed in ``settings.SUPPORTED_APPLICATION_SITES``. Anything else keeps the
review-first workspace flow.
"""
import re

from django.conf import settings


def sites():
    """Enabled sites, honouring ENABLE_DEMO_SITES for the bundled demo pages."""
    out = {}
    for key, cfg in settings.SUPPORTED_APPLICATION_SITES.items():
        if not cfg.get('enabled'):
            continue
        if 'demo' in cfg.get('label', '').lower() and not settings.ENABLE_DEMO_SITES:
            continue
        out[key] = cfg
    return out


def resolve_site(url):
    """``(key, config)`` for a supported application URL, else ``(None, None)``."""
    for key, cfg in sites().items():
        if re.match(cfg['url_pattern'], url or '', re.I):
            return key, cfg
    return None, None


def site_label(key):
    cfg = settings.SUPPORTED_APPLICATION_SITES.get(key) or {}
    return cfg.get('label', key or '')
