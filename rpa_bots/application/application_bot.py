"""Common application-bot interface + the generic implementation.

The bot may open the page, detect/map/fill safe fields, upload the resume and
scroll through the form - but it never clicks submit on its own. ``submit()``
is only invoked by the runner when the backend relays the student's explicit
approval.

Site adapters (``adapters.py``) subclass ``ApplicationBot`` and override only
what differs (e.g. a button that opens the form).
"""
import re
import time

from selenium.common.exceptions import (
    NoSuchElementException, StaleElementReferenceException, WebDriverException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select

from .field_mapper import MappedField, _option_for, map_fields
from .form_detector import FormDetector
from .page_guard import detect_challenge, same_site, verify_page
from .resume_uploader import ResumeUploader, UploadError
from .validation import validate_form

SUBMIT_TEXT_RE = re.compile(
    r'^(submit( application)?|apply( now)?|send( application)?|finish|submit & apply|submit and apply)$', re.I)
NOT_SUBMIT_RE = re.compile(r'cancel|back|previous|save|draft|upload|browse|choose|reset|clear|login|sign', re.I)
SUCCESS_RE = re.compile(
    r'thank you|application (has been |was )?(successfully )?(submitted|received|sent)|'
    r'(successfully|have) (applied|submitted)|applied successfully|we have received your application', re.I)
ERROR_RE = re.compile(r'please fix|is required|not valid|must (have|be)|invalid|could not be (sent|submitted)', re.I)
TRUTHY = {'yes', 'true', 'checked', 'on', '1', 'y'}

SET_VALUE_JS = """
const el = arguments[0], v = arguments[1];
const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, v);
el.dispatchEvent(new Event('input', {bubbles: true}));
el.dispatchEvent(new Event('change', {bubbles: true}));
"""


class AutomationFailure(Exception):
    """A problem the student should be told about (becomes status=failed)."""


class PauseRequired(Exception):
    """CAPTCHA / bot check / login: wait for the student, never bypass."""

    def __init__(self, challenge):
        super().__init__(challenge.message)
        self.challenge = challenge


class ApplicationBot:
    site = 'generic'

    def __init__(self, driver, context, logger, report=None):
        self.driver = driver
        self.ctx = context
        self.candidate = context.get('candidate', {})
        self.answers = context.get('answers', {})
        self.logger = logger
        self._report = report or (lambda *a, **k: None)
        self.detector = FormDetector(driver)
        self.uploader = ResumeUploader(driver)
        self.form = None
        self.mapped = []
        self.resume_uploaded = False
        self.shots = []          # screenshots taken since the last report
        # One-click mode: answers the student wrote / that were composed from their
        # own profile are trusted; optional fields we cannot answer stay blank.
        self.trusted = frozenset(context.get('trusted_answers') or [])
        self.skip_optional = bool(context.get('site'))

    # -- reporting -------------------------------------------------------------

    def step(self, text, progress, fields=None, flags=None):
        shots, self.shots = self.shots, []
        self._report(step=text, progress=progress, fields=fields, flags=flags, screenshots=shots or None)

    def capture(self, stage):
        """Save a screenshot for the application record (best effort)."""
        folder = self.ctx.get('screenshot_dir')
        if not folder:
            return None
        import os
        name = f'a{self.ctx.get("attempt") or 1}_{stage}.png'
        try:
            os.makedirs(folder, exist_ok=True)
            self.driver.save_screenshot(os.path.join(folder, name))
        except Exception:
            return None
        self.shots.append({'stage': stage, 'filename': name})
        return name

    def _payloads(self, filled=None):
        out = []
        for m in self.mapped:
            p = m.to_payload()
            p['filled'] = bool(filled(m)) if filled else False
            out.append(p)
        return out

    # -- interface ---------------------------------------------------------------

    def open_application(self, application_url):
        self.logger.info('Opening application page')
        self.driver.get(application_url)
        self._wait_ready()
        self.logger.info('Application page opened')

    def verify_page(self):
        drv = self.driver
        try:
            text = drv.find_element(By.TAG_NAME, 'body').text
        except WebDriverException:
            text = ''
        ok, reason = verify_page(
            self.ctx.get('application_url', ''), drv.current_url, drv.title, text,
            self.ctx.get('job_title', ''), self.ctx.get('company', ''))
        if not ok:
            raise AutomationFailure(reason)
        self.logger.info('Page verified as the intended application')

    def check_challenge(self):
        challenge = detect_challenge(self.driver)
        if challenge:
            self.logger.warning(challenge.message)
            raise PauseRequired(challenge)

    def before_detect(self):
        """Adapter hook, e.g. click a button that *opens* (never submits) the form."""

    def detect_form(self):
        self.form = self.detector.detect()
        if not self.form.fields:
            raise AutomationFailure(
                'No application form was found on this page. The website may have changed, '
                'or this listing applies through a different flow.')
        self.logger.info(f'Form detected ({self.form.scope})')
        self.logger.info(f'{len(self.form.fields)} fields detected')
        return self.form

    def map_fields(self):
        self.mapped = map_fields(self.form.fields, self.candidate, self.answers,
                                 self.trusted, self.skip_optional)
        review = sum(1 for m in self.mapped if m.requires_review)
        self.logger.info(f'Fields mapped ({review} need review)')
        return self.mapped

    def fill_fields(self, candidate_data=None, user_values=None, only_changed=False, only=None):
        """Fill safe fields. ``user_values`` ({key: text}) are the student's own
        reviewed answers and win over anything automatic. ``only`` limits the pass to
        ``'candidate'`` (profile data) or ``'questions'`` (application questions)."""
        if candidate_data is not None:
            self.candidate = candidate_data
        user_values = user_values or {}
        filled = 0
        for m in self.mapped:
            d = m.descriptor
            if m.is_resume or d.kind == 'file':
                continue
            if (only == 'candidate' and m.question_key) or (only == 'questions' and not m.question_key):
                continue
            value = user_values.get(d.key) or m.value
            typed_by_student = bool(user_values.get(d.key))
            if not value or not (m.auto_fill or typed_by_student or m.question_key):
                continue
            try:
                if only_changed and self._current_value(m) == value:
                    continue
                self.logger.info(f'Filling {(d.label or d.placeholder or d.name or d.key)[:60]}')
                if self._fill(m, value):
                    m.value = value
                    filled += 1
            except (StaleElementReferenceException, NoSuchElementException):
                self.logger.warning('A field disappeared while filling; it will need review')
                m.requires_review = True
                m.review_reason = 'Field changed while filling'
        self.logger.info(f'{filled} fields automatically filled')
        return filled

    def upload_resume(self, resume_path):
        target = next((m for m in self.mapped if m.is_resume and m.auto_fill), None)
        if target is None:
            self.logger.info('No resume upload field detected')
            return False
        el = self.detector.element(target.descriptor)
        if self.driver.execute_script('return arguments[0].files ? arguments[0].files.length : 0;', el):
            self.resume_uploaded = True
            return True
        try:
            name = self.uploader.upload(el, resume_path)
        except UploadError as exc:
            self.logger.error(f'Resume upload failed: {exc}')
            raise AutomationFailure(f'Resume upload failed: {exc}')
        target.value = name
        self.resume_uploaded = True
        self.logger.info('Resume uploaded')
        return True

    def validate(self):
        """Check every required field really holds a value; flag the rest for review."""
        self.logger.info('Validating required fields')
        problems = validate_form(self.mapped, self._current_value)
        by_key = {m.descriptor.key: m for m in self.mapped}
        for p in problems:
            m = by_key[p['key']]
            m.requires_review = True
            m.review_reason = p['reason']
        if problems:
            self.logger.warning(f'{len(problems)} field(s) need attention: '
                                + '; '.join(f'{p["label"][:40]} ({p["reason"]})' for p in problems))
        else:
            self.logger.info('All required fields are complete')
        return problems

    def prepare_submission(self):
        """Scroll back to the top so the student starts reviewing at the form's start,
        and return a summary. Never clicks submit."""
        try:
            self.driver.execute_script('window.scrollTo(0, 0);')
        except WebDriverException:
            pass
        needing = sum(1 for m in self.mapped if m.requires_review and not self._has_value(m))
        summary = {
            'detected': len(self.mapped),
            'review': sum(1 for m in self.mapped if m.requires_review),
            'missing': needing,
        }
        self.logger.info(f'{summary["review"]} fields require review')
        return summary

    # -- orchestration -------------------------------------------------------------

    def run(self, resume=False):
        """Full preparation flow. With ``resume=True`` (after the student handled a
        CAPTCHA / login in the browser) the current page is kept when it is still
        on the application's site instead of navigating away again."""
        ctx = self.ctx
        self.logger.info('Starting application')
        self.step('Opening application page', 20)
        if resume and same_site(ctx['application_url'], self.driver.current_url):
            self.logger.info('Continuing on the current page')
        else:
            self.open_application(ctx['application_url'])
        self.step('Checking for CAPTCHA or login', 30)
        self.check_challenge()          # first: an interstitial is not a "wrong page"
        self.step('Verifying the page', 40)
        self.verify_page()
        self.capture('before_form')
        self.before_detect()
        self.check_challenge()
        self.step('Detecting application form', 55)
        self.detect_form()
        self.step('Mapping fields', 65, flags={'form_detected': True})
        self.map_fields()
        self.step('Filling fields', 75, fields=self._payloads())
        user_values = {f['key']: f['user_value'] for f in ctx.get('fields', []) if f.get('user_value')}
        self.fill_fields(user_values=user_values)
        self.step('Uploading resume', 90, fields=self._payloads(self._has_value))
        self.upload_resume((ctx.get('resume') or {}).get('path', ''))
        self.step('Validating required fields', 93)
        self.validate()
        self.capture('form_filled')
        self.step('Finalising', 95)
        self.prepare_submission()
        self.step('Waiting for your review', 95, fields=self._payloads(self._has_value),
                  flags={'form_detected': True, 'resume_uploaded': self.resume_uploaded})
        return {'outcome': 'filled'}

    def apply_review(self, field_rows):
        """Push the student's reviewed answers into the live form."""
        self.step('Applying your reviewed answers', 92)
        self.detect_form()
        self.map_fields()
        user_values = {f['key']: f['user_value'] for f in field_rows if f.get('user_value')}
        self.fill_fields(user_values=user_values, only_changed=True)
        self.upload_resume(self.ctx.get('resume', {}).get('path', ''))
        self.validate()
        self.capture('form_filled')
        self.step('Waiting for your approval', 98, fields=self._payloads(self._has_value),
                  flags={'form_detected': True, 'resume_uploaded': self.resume_uploaded})
        return {'outcome': 'applied_review'}

    def submit(self):
        """Click the site's submit button. Called only after explicit approval."""
        self.detect_form()   # refresh element tags + buttons
        self.map_fields()
        problems = validate_form(self.mapped, self._current_value)
        if problems:       # never submit an incomplete form
            msg = 'Not submitted - required fields are incomplete: ' + ', '.join(p['label'][:40] for p in problems)
            self.logger.error(msg)
            return {'outcome': 'failed', 'error': msg}
        button = self._find_submit_button()
        self.step('Submitting application', 98)
        self.logger.info('Submitting application' + (' (confirmation not required)' if self.ctx.get('auto_submit') else ' (student approved)'))
        url_before = self.driver.current_url
        form_el = None
        try:
            form_el = self.driver.find_element(By.CSS_SELECTOR, '[data-ss-idx="0"]')
        except WebDriverException:
            pass
        self.driver.execute_script('arguments[0].scrollIntoView({block:"center"});', button)
        button.click()

        end = time.time() + 12
        while time.time() < end:
            time.sleep(0.8)
            try:
                text = self.driver.find_element(By.TAG_NAME, 'body').text
            except WebDriverException:
                return {'outcome': 'submit_unconfirmed',
                        'error': 'The page closed after submitting - please confirm in your browser.'}
            if SUCCESS_RE.search(text[:5000]):
                self.logger.info('Application submitted successfully')
                line = next((ln.strip() for ln in text.splitlines() if SUCCESS_RE.search(ln)), 'Application submitted')
                self.capture('submission_result')
                self.step('Submitted', 100)
                return {'outcome': 'submitted', 'confirmation': line[:300]}
            if ERROR_RE.search(text[:3000]):
                line = next((ln.strip() for ln in text.splitlines() if ERROR_RE.search(ln)), 'validation error')
                msg = f'The website rejected the submission: {line[:200]}'
                self.logger.error(msg)
                self.capture('error')
                return {'outcome': 'failed', 'error': msg}
            gone = False
            if form_el is not None:
                try:
                    form_el.is_displayed()
                except StaleElementReferenceException:
                    gone = True
            if gone and self.driver.current_url != url_before:
                self.logger.info('Form was replaced after submit (assumed success)')
                return {'outcome': 'submit_unconfirmed',
                        'error': 'Submit was clicked and the page changed, but no confirmation message '
                                 'was found. Please check the browser and mark it submitted if it went through.'}
        invalid = self.driver.execute_script('return document.querySelectorAll(":invalid").length;')
        if invalid:
            msg = f'The website rejected the submission: {invalid} field(s) are invalid or incomplete.'
            self.logger.error(msg)
            return {'outcome': 'failed', 'error': msg}
        return {'outcome': 'submit_unconfirmed',
                'error': 'Submit was clicked but the website showed no confirmation. '
                         'Please check the browser window.'}

    # -- internals -------------------------------------------------------------------

    def _wait_ready(self, timeout=15):
        end = time.time() + timeout
        while time.time() < end:
            try:
                if self.driver.execute_script('return document.readyState') == 'complete':
                    return
            except WebDriverException:
                return
            time.sleep(0.3)

    def _find_submit_button(self):
        buttons = self.form.buttons if self.form else []
        candidates = [b for b in buttons
                      if not NOT_SUBMIT_RE.search(b['text'])
                      and (b['type'] == 'submit' or SUBMIT_TEXT_RE.match(b['text']))]
        exact = [b for b in candidates if SUBMIT_TEXT_RE.match(b['text'])] or candidates
        if len(exact) != 1:
            raise AutomationFailure(
                'Could not tell which button submits the application '
                f'({len(exact)} candidates). Please submit it manually in the browser.')
        return self.driver.find_element(By.CSS_SELECTOR, f'[data-ss-btn="{exact[0]["idx"]}"]')

    def _fill(self, m, value):
        d = m.descriptor
        el = self.detector.element(d)
        self.driver.execute_script('arguments[0].scrollIntoView({block:"center"});', el)
        kind = d.kind
        if kind == 'select':
            option = _option_for(value, d.options)
            if not option:
                return False
            Select(el).select_by_visible_text(option)
            return True
        if kind == 'radio':
            want = str(value).strip().lower()
            for i, label in enumerate(d.options):
                if label.strip().lower() == want:
                    radio = self.detector.element(d, i)
                    self.driver.execute_script('arguments[0].click();', radio)
                    return True
            return False
        if kind == 'checkbox':
            want = str(value).strip().lower() in TRUTHY
            if el.is_selected() != want:
                self.driver.execute_script('arguments[0].click();', el)
            return True
        el.clear()
        el.send_keys(value)
        if (el.get_attribute('value') or '').strip() != str(value).strip():
            self.driver.execute_script(SET_VALUE_JS, el, value)  # React-style controlled inputs
        return (el.get_attribute('value') or '').strip() == str(value).strip()

    def _current_value(self, m):
        d = m.descriptor
        try:
            el = self.detector.element(d)
            if d.kind == 'file':
                n = self.driver.execute_script('return arguments[0].files ? arguments[0].files.length : 0;', el)
                return 'file' if n else ''
            if d.kind == 'select':
                return Select(el).first_selected_option.text.strip() if el.get_attribute('value') else ''
            if d.kind == 'radio':
                for i, label in enumerate(d.options):
                    if self.detector.element(d, i).is_selected():
                        return label
                return ''
            if d.kind == 'checkbox':
                return 'yes' if el.is_selected() else ''
            return (el.get_attribute('value') or '').strip()
        except WebDriverException:
            return ''

    def _has_value(self, m):
        return bool(self._current_value(m))
