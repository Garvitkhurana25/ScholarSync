"""Browser-automation runner for one internship application.

Started by the backend (``api.services.automation.launch_runner``):

    python -m rpa_bots.application.runner --application-id 7

It opens a *visible* Chrome window, prepares the form (never submitting), then
stays alive polling the backend for the student's next command:

    resume        - continue after the student handled a CAPTCHA / login
    apply_review  - type the student's reviewed answers into the form
    submit        - click submit (only issued after explicit approval)
    cancel        - close the browser and exit

Every failure is caught and reported as ``failed`` with a readable message; the
process only exits when cancelled, finished, idle for too long, or when the
browser is closed.
"""
import argparse
import os
import sys
import time

from selenium.common.exceptions import (
    TimeoutException, UnexpectedAlertPresentException, WebDriverException,
)

from .adapters import bot_for
from .application_bot import AutomationFailure, PauseRequired
from .application_logger import ApplicationLogger
from .backend_client import BackendClient, BackendError
from .browser_manager import BrowserClosed, BrowserManager

IDLE_TIMEOUT = 45 * 60
MAX_BACKEND_ERRORS = 8


def friendly_error(exc):
    """Translate low-level exceptions into something a student can act on."""
    text = str(getattr(exc, 'msg', '') or exc)
    if isinstance(exc, TimeoutException):
        return 'The page took too long to load (network problem or the website is blocking automation).'
    if 'net::ERR' in text or 'ERR_NAME_NOT_RESOLVED' in text:
        return 'Network error: the application page could not be loaded.'
    if isinstance(exc, BrowserClosed) or any(
            s in text.lower() for s in ('no such window', 'invalid session', 'disconnected', 'target window already closed')):
        return 'The browser window was closed.'
    return f'Unexpected browser error: {text.splitlines()[0][:200] if text else type(exc).__name__}'


class Runner:
    def __init__(self, client, browser, logger=None, poll_interval=2.0, idle_timeout=IDLE_TIMEOUT, sleep=time.sleep):
        self.client = client
        self.browser = browser
        self.logger = logger or ApplicationLogger()
        self.poll_interval = poll_interval
        self.idle_timeout = idle_timeout
        self.sleep = sleep
        self.bot = None
        self.ctx = {}
        self.finished = False

    # -- reporting -----------------------------------------------------------------

    def report(self, step=None, progress=None, fields=None, flags=None, result=None, screenshots=None):
        payload = {'logs': self.logger.drain()}
        if step is not None:
            payload['step'] = step
        if progress is not None:
            payload['progress'] = progress
        if fields is not None:
            payload['fields'] = fields
        if flags:
            payload['flags'] = flags
        if screenshots:
            payload['screenshots'] = screenshots
        if result:
            payload['result'] = result
        try:
            self.client.report(payload)
        except BackendError as exc:
            print(f'report failed: {exc}', flush=True)

    # -- running one phase ---------------------------------------------------------

    def attempt(self, fn):
        """Run a bot phase; every failure becomes a ``failed`` report, never a crash."""
        for retry in (True, False):
            try:
                result = fn()
                self.report(result=result)
                return result
            except PauseRequired as exc:
                if self.ctx.get('site'):
                    # One-click mode: never wait on, or work around, a security check.
                    reason = f'Human/security verification required. {exc.challenge.message}'
                    self.logger.error(reason)
                    self._error_shot()
                    self.report(step='Blocked', result={'outcome': 'blocked', 'error': reason})
                    self.finished = True
                    return {'outcome': 'blocked'}
                self.logger.warning('Paused: waiting for you to handle the challenge in the browser')
                self.report(step='Waiting for you in the browser', result={
                    'outcome': 'failed', 'error': f'{exc.challenge.message} Complete it in the browser window, '
                                                  'then click Resume Application.'})
                return {'outcome': 'failed'}
            except AutomationFailure as exc:
                self.logger.error(str(exc))
                self._error_shot()
                self.report(result={'outcome': 'failed', 'error': str(exc)})
                return {'outcome': 'failed'}
            except UnexpectedAlertPresentException:
                try:
                    self.browser.driver.switch_to.alert.dismiss()
                    self.logger.warning('Dismissed an unexpected popup')
                except WebDriverException:
                    pass
                if not retry:
                    break
            except (WebDriverException, BrowserClosed) as exc:
                message = friendly_error(exc)
                self.logger.error(message)
                self._error_shot()
                self.report(result={'outcome': 'failed', 'error': message})
                return {'outcome': 'failed'}
            except Exception as exc:  # never let a bug kill the browser session
                self.logger.error(f'Unexpected error: {type(exc).__name__}')
                self._error_shot()
                self.report(result={'outcome': 'failed', 'error': f'Unexpected error: {exc}'})
                return {'outcome': 'failed'}
        self.report(result={'outcome': 'failed', 'error': 'An unexpected popup kept blocking the page.'})
        return {'outcome': 'failed'}

    def _error_shot(self):
        capture = getattr(self.bot, 'capture', None)
        if capture:
            try:
                capture('error')
            except Exception:
                pass
            shots, self.bot.shots = getattr(self.bot, 'shots', []), []
            if shots:
                self.report(screenshots=shots)

    # -- main loop -----------------------------------------------------------------

    def run(self):
        try:
            self.ctx = self.client.context()
        except BackendError as exc:
            print(f'Cannot reach the backend: {exc}', flush=True)
            return 2

        self.report(step='Launching browser', progress=10)
        try:
            self.browser.start()
        except Exception as exc:
            msg = f'Could not start Chrome: {str(exc).splitlines()[0][:200]}'
            self.logger.error(msg)
            self.report(result={'outcome': 'failed', 'error': msg})
            return 1
        self.logger.info('Browser launched')

        self.bot = bot_for(self.ctx)(self.browser.driver, self.ctx, self.logger, report=self.report)
        self.attempt(lambda: self.bot.run())
        self.loop()
        self.browser.close()
        return 0

    def loop(self):
        last_activity = time.time()
        backend_errors = 0
        while not self.finished:
            if not self.browser.is_alive():
                self.logger.error('The browser window was closed')
                self.report(result={'outcome': 'failed', 'error': 'The browser window was closed. '
                                                                  'Click Resume Application to reopen it.'})
                return
            try:
                command = self.client.command().get('command', '')
                backend_errors = 0
            except BackendError:
                backend_errors += 1
                if backend_errors >= MAX_BACKEND_ERRORS:
                    return
                self.sleep(self.poll_interval)
                continue

            if command:
                last_activity = time.time()
                self.handle(command)
            elif time.time() - last_activity > self.idle_timeout:
                self.logger.warning('Closing the idle browser session')
                self.report(result={'outcome': 'failed', 'error': 'The browser session timed out and was closed.'})
                return
            if not self.finished:
                self.sleep(self.poll_interval)

    def handle(self, command):
        if command == 'cancel':
            self.logger.info('Application cancelled; closing browser')
            self.report()
            self.finished = True
        elif command == 'resume':
            self.ctx = self.client.context()
            self.bot.ctx = self.ctx
            self.bot.candidate = self.ctx.get('candidate', {})
            self.bot.answers = self.ctx.get('answers', {})
            self.attempt(lambda: self.bot.run(resume=True))
        elif command == 'apply_review':
            self.ctx = self.client.context()
            self.bot.ctx = self.ctx
            self.attempt(lambda: self.bot.apply_review(self.ctx.get('fields', [])))
        elif command == 'submit':
            result = self.attempt(lambda: self.bot.submit())
            if result.get('outcome') == 'submitted':
                self.sleep(4)
                self.finished = True


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--application-id', type=int, required=True)
    parser.add_argument('--headless', action='store_true', help='testing only; the browser is visible by default')
    args = parser.parse_args(argv)
    client = BackendClient.from_env(args.application_id)
    headless = args.headless or os.environ.get('SCHOLARSYNC_BOT_HEADLESS') == '1'  # CI / smoke tests
    return Runner(client, BrowserManager(headless=headless)).run()


if __name__ == '__main__':
    sys.exit(main())
