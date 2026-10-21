"""Selenium tests against local mock application forms (no live websites).

Skipped automatically when Chrome / chromedriver cannot be started.
"""
import tempfile
import unittest
from pathlib import Path

from rpa_bots.application.application_bot import AutomationFailure, PauseRequired
from rpa_bots.application.adapters import GenericApplicationBot, bot_for, InternshalaApplicationBot, \
    NaukriApplicationBot
from rpa_bots.application.application_logger import ApplicationLogger
from rpa_bots.application.browser_manager import BrowserManager
from rpa_bots.application.form_detector import FormDetector
from rpa_bots.application.page_guard import detect_challenge

FIXTURES = Path(__file__).parent / 'fixtures'
CANDIDATE = {
    'name': 'Garvit Khurana', 'first_name': 'Garvit', 'last_name': 'Khurana',
    'email': 'student@example.com', 'phone': '9876543210', 'location': 'Ahmedabad',
    'university': 'GLS University', 'degree': 'MCA', 'graduation_year': '2026',
    'skills': ['Python', 'Django'], 'github': 'https://github.com/x', 'linkedin': '', 'portfolio': '',
}


class BrowserTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manager = BrowserManager(headless=True, profile_dir=tempfile.mkdtemp(prefix='ss_test_'))
        try:
            cls.driver = cls.manager.start()
        except Exception as exc:  # no Chrome / driver available
            raise unittest.SkipTest(f'Chrome unavailable: {exc}')
        cls.resume = Path(tempfile.mkdtemp()) / 'Garvit_Resume.pdf'
        cls.resume.write_bytes(b'%PDF-1.4 test resume')

    @classmethod
    def tearDownClass(cls):
        cls.manager.close()

    def load(self, name):
        url = (FIXTURES / name).as_uri()
        self.driver.get(url)
        return url

    def context(self, url, **extra):
        return {'application_url': url, 'job_title': 'Python Django Intern', 'company': 'ABC Technologies',
                'candidate': CANDIDATE, 'answers': {}, 'fields': [],
                'resume': {'path': str(self.resume), 'name': 'Garvit_Resume.pdf'}, **extra}


class FormDetectionTests(BrowserTestCase):
    def test_detects_visible_fields_and_skips_honeypot_and_buttons(self):
        self.load('application_form.html')
        form = FormDetector(self.driver).detect()
        names = {f.name for f in form.fields}
        self.assertIn('candidate_email', names)
        self.assertIn('contact_number', names)
        self.assertNotIn('website_hp', names)          # hidden honeypot
        self.assertEqual(sum(1 for f in form.fields if f.kind == 'file'), 1)
        radios = [f for f in form.fields if f.kind == 'radio']
        self.assertEqual(len(radios), 1)               # one descriptor per group
        self.assertEqual([o.lower() for o in radios[0].options], ['yes', 'no'])
        self.assertEqual(radios[0].label, 'Are you willing to relocate?')
        labels = {f.name: f.label for f in form.fields}
        self.assertEqual(labels['applicant'], 'Full Name *')
        self.assertTrue(next(f for f in form.fields if f.name == 'applicant').required)
        self.assertTrue(any(b['text'] == 'Submit Application' for b in form.buttons))

    def test_challenge_detection(self):
        self.load('captcha_page.html')
        self.assertEqual(detect_challenge(self.driver).kind, 'captcha')
        self.load('login_page.html')
        self.assertEqual(detect_challenge(self.driver).kind, 'login')
        self.load('application_form.html')
        self.assertIsNone(detect_challenge(self.driver))


class BotFlowTests(BrowserTestCase):
    def make_bot(self, name='application_form.html', cls=GenericApplicationBot, **extra):
        url = (FIXTURES / name).as_uri()
        logger = ApplicationLogger()
        steps = []
        bot = cls(self.driver, self.context(url, **extra), logger,
                  report=lambda **kw: steps.append(kw))
        return bot, logger, steps

    def value(self, name):
        return self.driver.execute_script(
            'return (document.querySelector(arguments[0])||{}).value;', f'[name="{name}"]')

    def test_fills_safe_fields_uploads_resume_and_flags_the_rest(self):
        bot, logger, steps = self.make_bot()
        self.assertEqual(bot.run(), {'outcome': 'filled'})

        self.assertEqual(self.value('applicant'), 'Garvit Khurana')
        self.assertEqual(self.value('candidate_email'), 'student@example.com')
        self.assertEqual(self.value('contact_number'), '9876543210')
        self.assertEqual(self.value('q_uni'), 'GLS University')
        self.assertEqual(self.value('degree_program'), 'MCA')
        self.assertEqual(self.value('gradYear'), '2026')
        self.assertEqual(self.value('gh_url'), 'https://github.com/x')
        self.assertEqual(self.value('skills_text'), 'Python, Django')
        # Never invented / never automatic:
        self.assertEqual(self.value('cover_letter'), '')
        self.assertEqual(self.value('expected_ctc'), '')
        self.assertEqual(self.value('website_hp'), '')
        self.assertFalse(self.driver.find_element('name', 'agree').is_selected())
        self.assertFalse(any(r.is_selected() for r in self.driver.find_elements('name', 'relocate')))
        # Resume attached, and nothing submitted.
        self.assertTrue(bot.resume_uploaded)
        self.assertFalse(self.driver.find_element('id', 'done').is_displayed())

        by_key = {m.descriptor.key: m for m in bot.mapped}
        self.assertEqual(by_key['candidate_email'].mapped_to, 'candidate.email')
        for key in ('cover_letter', 'expected_ctc', 'relocate', 'agree'):
            self.assertTrue(by_key[key].requires_review, key)
        self.assertFalse(by_key['candidate_email'].requires_review)

        final = [s for s in steps if s.get('fields')][-1]
        filled = {f['key'] for f in final['fields'] if f['filled']}
        self.assertTrue({'candidate_email', 'contact_number', 'resume'} <= filled)
        self.assertNotIn('cover_letter', filled)
        self.assertTrue(any('fields detected' in e['message'] for e in logger.entries))

    def test_review_answers_then_explicit_submit(self):
        bot, logger, _ = self.make_bot()
        bot.run()
        rows = [{'key': 'cover_letter', 'user_value': 'Because I build things.'},
                {'key': 'relocate', 'user_value': 'No'},
                {'key': 'agree', 'user_value': 'yes'}]
        self.assertEqual(bot.apply_review(rows)['outcome'], 'applied_review')
        self.assertEqual(self.value('cover_letter'), 'Because I build things.')
        self.assertTrue(self.driver.find_element('name', 'agree').is_selected())
        selected = [r.get_attribute('value') for r in self.driver.find_elements('name', 'relocate') if r.is_selected()]
        self.assertEqual(selected, ['no'])
        # apply_review must not have submitted anything.
        self.assertFalse(self.driver.find_element('id', 'done').is_displayed())

        self.assertEqual(bot.submit()['outcome'], 'submitted')
        self.assertTrue(self.driver.find_element('id', 'done').is_displayed())

    def test_captcha_pauses_instead_of_continuing(self):
        bot, _, _ = self.make_bot('captcha_page.html')
        with self.assertRaises(PauseRequired) as ctx:
            bot.run()
        self.assertIn('CAPTCHA', str(ctx.exception))

    def test_login_wall_pauses(self):
        bot, _, _ = self.make_bot('login_page.html')
        with self.assertRaises(PauseRequired) as ctx:
            bot.run()
        self.assertIn('Login required', str(ctx.exception))

    def test_page_without_a_form_fails_clearly(self):
        bot, _, _ = self.make_bot('no_form.html')
        with self.assertRaises(AutomationFailure) as ctx:
            bot.run()
        self.assertIn('No application form', str(ctx.exception))

    def test_unrelated_page_is_rejected(self):
        bot, _, _ = self.make_bot('no_form.html', job_title='Quantum Chef', company='Nowhere Labs')
        with self.assertRaises(AutomationFailure) as ctx:
            bot.run()
        self.assertIn('does not look like', str(ctx.exception))

    def test_naukri_never_presses_one_click_apply(self):
        bot, _, _ = self.make_bot('no_form.html', cls=NaukriApplicationBot)
        with self.assertRaises(AutomationFailure) as ctx:
            bot.run()
        self.assertIn('one click', str(ctx.exception))


class AdapterSelectionTests(unittest.TestCase):
    def test_bot_for_host(self):
        self.assertIs(bot_for({'application_url': 'https://internshala.com/internship/detail/x'}),
                      InternshalaApplicationBot)
        self.assertIs(bot_for({'application_url': 'https://www.naukri.com/job-listings-x'}), NaukriApplicationBot)
        self.assertIs(bot_for({'application_url': 'https://www.linkedin.com/jobs/view/1'}), GenericApplicationBot)
        self.assertIs(bot_for({'application_url': 'https://notinternshala.com/x'}), GenericApplicationBot)


if __name__ == '__main__':
    unittest.main()


class OneClickFlowTests(BrowserTestCase):
    """Site mode: trusted answers, validation, screenshots, confirmation."""

    def make(self, name='application_form.html', **extra):
        url = (FIXTURES / name).as_uri()
        shots = Path(tempfile.mkdtemp(prefix='ss_shots_'))
        ctx = self.context(url, site='acme_careers', attempt=1, auto_submit=True, screenshot_dir=str(shots),
                           trusted_answers=['why_hire'], **extra)
        ctx['answers'] = {'why_hire': 'I build and ship Django apps.'}
        reports = []
        bot = GenericApplicationBot(self.driver, ctx, ApplicationLogger(), report=lambda **kw: reports.append(kw))
        return bot, shots, reports

    def value(self, name):
        return self.driver.execute_script('return (document.querySelector(arguments[0])||{}).value;', f'[name="{name}"]')

    def test_trusted_answer_is_typed_and_screenshots_are_saved(self):
        bot, shots, reports = self.make()
        self.assertEqual(bot.run(), {'outcome': 'filled'})
        self.assertEqual(self.value('cover_letter'), 'I build and ship Django apps.')
        by_key = {m.descriptor.key: m for m in bot.mapped}
        self.assertFalse(by_key['cover_letter'].requires_review)
        self.assertFalse(by_key['expected_ctc'].requires_review)    # optional: left blank in one-click mode
        self.assertEqual(self.value('expected_ctc'), '')
        self.assertTrue((shots / 'a1_before_form.png').is_file())
        self.assertTrue((shots / 'a1_form_filled.png').is_file())
        sent = [s for r in reports for s in (r.get('screenshots') or [])]
        self.assertEqual({s['stage'] for s in sent}, {'before_form', 'form_filled'})

    def test_required_field_that_cannot_be_filled_is_flagged_and_never_submitted(self):
        bot, _, _ = self.make()
        bot.candidate = {**CANDIDATE, 'phone': ''}          # the profile has no phone
        self.driver.get((FIXTURES / 'application_form.html').as_uri())
        self.driver.execute_script('document.querySelector("[name=contact_number]").required = true;')
        bot.detect_form()
        bot.map_fields()
        problems = bot.validate()
        self.assertIn('Phone', [p['label'] for p in problems])
        phone = next(m for m in bot.mapped if m.descriptor.name == 'contact_number')
        self.assertTrue(phone.requires_review)
        result = bot.submit()                                 # even if asked, an incomplete form is refused
        self.assertEqual(result['outcome'], 'failed')
        self.assertIn('incomplete', result['error'])
        self.assertFalse(self.driver.find_element('id', 'done').is_displayed())

    def test_submit_returns_the_confirmation_message_and_result_screenshot(self):
        bot, shots, _ = self.make()
        bot.run()
        bot.apply_review([{'key': 'relocate', 'user_value': 'No'}, {'key': 'agree', 'user_value': 'yes'}])
        result = bot.submit()
        self.assertEqual(result['outcome'], 'submitted')
        self.assertIn('Thank you', result['confirmation'])
        self.assertTrue((shots / 'a1_submission_result.png').is_file())
