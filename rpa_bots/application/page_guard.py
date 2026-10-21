"""Checks that keep the automation honest.

* ``verify_page``   - is this really the application the student picked?
* ``detect_challenge`` - CAPTCHA / bot-detection / login walls. ScholarSync
  never tries to solve or bypass these: it stops and asks the student to deal
  with them in the visible browser.
"""
import re
from dataclasses import dataclass
from urllib.parse import urlparse

from selenium.webdriver.common.by import By

CAPTCHA_FRAME_RE = re.compile(r'recaptcha|hcaptcha|captcha|turnstile|challenges\.cloudflare', re.I)
CAPTCHA_SELECTORS = ('.g-recaptcha', '.h-captcha', '[data-sitekey]', '#captcha', '.cf-turnstile')
BLOCK_TEXT_RE = re.compile(
    r'verify (that )?you are (a )?human|are you a robot|unusual traffic|checking your browser|'
    r'access denied|attention required|press (&|and) hold|security check|complete the captcha|captcha',
    re.I)
ERROR_PAGE_RE = re.compile(
    r"\b(404|page not found|no longer (available|accepting)|has (expired|been removed)|job (is )?closed|"
    r"position (has been )?filled|this (internship|job|page) (is )?(no longer|not) (available|found))\b", re.I)
LOGIN_TEXT_RE = re.compile(r'\b(sign in|log ?in|login|register to apply|create (an )?account)\b', re.I)

STOP_WORDS = {'intern', 'internship', 'the', 'and', 'for', 'with', 'at', 'in', 'of', 'a', 'an', 'pvt', 'ltd',
              'private', 'limited', 'remote', 'work', 'from', 'home', 'apply', 'job', 'jobs'}


@dataclass
class Challenge:
    kind: str       # 'captcha' | 'blocked' | 'login'
    message: str


def registrable(url):
    """Rough registrable domain (last two labels, or three for .co.in style)."""
    host = (urlparse(url).hostname or '').lower()
    parts = host.split('.')
    if len(parts) >= 3 and parts[-2] in ('co', 'com', 'org', 'net', 'ac', 'gov') and len(parts[-1]) == 2:
        return '.'.join(parts[-3:])
    return '.'.join(parts[-2:])


def same_site(url_a, url_b):
    return bool(registrable(url_a)) and registrable(url_a) == registrable(url_b)


def keywords(text):
    return {w for w in re.findall(r'[a-z0-9+#]+', (text or '').lower()) if len(w) > 2 and w not in STOP_WORDS}


def looks_like_error(text):
    return bool(ERROR_PAGE_RE.search((text or '')[:3000]))


def verify_page(expected_url, current_url, page_title, page_text, job_title='', company=''):
    """Return ``(ok, reason)``. Pure function - testable without a browser."""
    if not current_url or current_url.startswith(('about:', 'chrome-error:', 'data:')):
        return False, 'The page failed to load (network error or invalid URL).'
    if looks_like_error(f'{page_title} {page_text[:600]}'):
        return False, 'The listing looks closed, removed or not found.'
    if same_site(expected_url, current_url):
        return True, ''
    # Redirected to another host (e.g. a company ATS): only accept when the
    # page clearly talks about this job / company.
    wanted = keywords(job_title) | keywords(company)
    seen = keywords(f'{page_title} {page_text[:1500]}')
    if wanted and len(wanted & seen) >= max(1, min(2, len(wanted))):
        return True, ''
    return False, ('The page redirected to a different website that does not look like this '
                   'internship application.')


def _visible(el):
    try:
        return el.is_displayed()
    except Exception:
        return False


def detect_challenge(driver):
    """Return a ``Challenge`` when the page needs the student, else ``None``."""
    try:
        for frame in driver.find_elements(By.CSS_SELECTOR, 'iframe'):
            src = frame.get_attribute('src') or ''
            if CAPTCHA_FRAME_RE.search(src) and _visible(frame):
                return Challenge('captcha', 'A CAPTCHA was detected and requires manual interaction.')
        for selector in CAPTCHA_SELECTORS:
            if any(_visible(e) for e in driver.find_elements(By.CSS_SELECTOR, selector)):
                return Challenge('captcha', 'A CAPTCHA was detected and requires manual interaction.')
        body = driver.find_element(By.TAG_NAME, 'body').text[:2000]
        if BLOCK_TEXT_RE.search(body) and len(body) < 600:
            return Challenge('blocked', 'The website is showing a bot-detection check. '
                                        'Please complete it manually in the browser.')
        passwords = [e for e in driver.find_elements(By.CSS_SELECTOR, 'input[type=password]') if _visible(e)]
        if passwords:
            return Challenge('login', 'Login required. Please sign in manually in the browser window '
                                      '(ScholarSync never enters passwords).')
    except Exception:
        return None
    return None
