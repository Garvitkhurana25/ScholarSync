"""Robot Framework keywords for the application bot.

A thin layer over the same ``ApplicationBot`` / ``Runner`` the Python runner uses,
so there is a single implementation of the automation. Used by
``rpa_bots/auto_apply.robot``. Keyword names (Robot ignores case/underscores):

    Start Application Session   Open Application Page   Detect Application Form
    Fill Student Information    Upload Resume            Fill Application Questions
    Validate Form               Capture Screenshot       Submit Application
    Verify Submission           Save Application Result  Wait For Commands
    Close Application Session

Every phase goes through ``Runner.attempt``: a failure is reported to the
backend (FAILED / BLOCKED), the remaining keywords become no-ops, and the Robot
run continues instead of crashing - the next queued application is unaffected.
"""
import os

from robot.api.deco import keyword, library

from .adapters import bot_for
from .application_logger import ApplicationLogger
from .backend_client import BackendClient
from .browser_manager import BrowserManager
from .runner import Runner


@library(scope='TEST', auto_keywords=False)
class ApplicationKeywords:
    def __init__(self):
        self.runner = None
        self.bot = None
        self.stopped = False
        self.submit_result = None

    # -- helpers ---------------------------------------------------------------------

    def _step(self, fn):
        """Run one phase; after a FAILED / BLOCKED outcome later phases are skipped."""
        if self.stopped or self.runner is None:
            return None
        # Only outcome dicts are results; phases like fill_fields return counts etc.
        result = self.runner.attempt(lambda: (lambda out: out if isinstance(out, dict) else None)(fn()))
        if result and result.get('outcome') in ('failed', 'blocked'):
            self.stopped = True
        return result

    # -- keywords --------------------------------------------------------------------

    @keyword('Start Application Session')
    def start_application_session(self, application_id):
        client = BackendClient.from_env(int(application_id))
        headless = os.environ.get('SCHOLARSYNC_BOT_HEADLESS') == '1'
        self.runner = Runner(client, BrowserManager(headless=headless), ApplicationLogger())
        self.runner.ctx = client.context()
        self.runner.report(step='Launching browser', progress=10)
        self.runner.browser.start()
        self.runner.logger.info('Browser launched')
        self.bot = bot_for(self.runner.ctx)(
            self.runner.browser.driver, self.runner.ctx, self.runner.logger, report=self.runner.report)
        self.runner.bot = self.bot
        self.stopped = False

    @keyword('Open Application Page')
    def open_application_page(self):
        def phase():
            bot = self.bot
            bot.logger.info('Starting application')
            bot.step('Opening application page', 20)
            bot.open_application(bot.ctx['application_url'])
            bot.check_challenge()          # CAPTCHA / login -> BLOCKED, never bypassed
            bot.verify_page()
            bot.capture('before_form')
            bot.before_detect()
        self._step(phase)

    @keyword('Detect Application Form')
    def detect_application_form(self):
        def phase():
            self.bot.step('Detecting application form', 55)
            self.bot.detect_form()
            self.bot.map_fields()
            self.bot.step('Mapping fields', 65, fields=self.bot._payloads(), flags={'form_detected': True})
        self._step(phase)

    @keyword('Fill Student Information')
    def fill_student_information(self):
        self._step(lambda: self.bot.fill_fields(only='candidate'))

    @keyword('Upload Resume')
    def upload_resume(self):
        self._step(lambda: self.bot.upload_resume((self.bot.ctx.get('resume') or {}).get('path', '')))

    @keyword('Fill Application Questions')
    def fill_application_questions(self):
        values = {f['key']: f['user_value'] for f in self.bot.ctx.get('fields', []) if f.get('user_value')}
        self._step(lambda: self.bot.fill_fields(only='questions', user_values=values))

    @keyword('Validate Form')
    def validate_form(self):
        self._step(lambda: self.bot.validate())

    @keyword('Capture Screenshot')
    def capture_screenshot(self, stage):
        if self.bot is not None:
            self.bot.capture(stage)

    @keyword('Save Application Result')
    def save_application_result(self):
        """Report the filled form (the backend decides READY / NEEDS_REVIEW and auto-submit)."""
        def phase():
            self.bot.step('Waiting for your review', 95, fields=self.bot._payloads(self.bot._has_value),
                          flags={'form_detected': True, 'resume_uploaded': self.bot.resume_uploaded})
            return {'outcome': 'filled'}
        self._step(phase)

    @keyword('Submit Application')
    def submit_application(self):
        """Only call after approval (or when confirmation is switched off)."""
        self.submit_result = self._step(lambda: self.bot.submit())

    @keyword('Verify Submission')
    def verify_submission(self):
        outcome = (self.submit_result or {}).get('outcome')
        if outcome != 'submitted':
            raise AssertionError(f'Submission was not confirmed ({outcome or "not attempted"})')

    @keyword('Wait For Commands')
    def wait_for_commands(self):
        """Stay alive for review / submit / cancel commands from the dashboard."""
        if self.runner is not None and not self.runner.finished:
            self.runner.loop()

    @keyword('Close Application Session')
    def close_application_session(self):
        if self.runner is not None:
            self.runner.browser.close()
