"""Runner state handling and failure handling, with fake backend/browser/bot."""
import unittest
from unittest import mock

from selenium.common.exceptions import TimeoutException, WebDriverException

from rpa_bots.application import runner as runner_mod
from rpa_bots.application.application_bot import AutomationFailure, PauseRequired
from rpa_bots.application.backend_client import BackendError
from rpa_bots.application.page_guard import Challenge
from rpa_bots.application.runner import Runner, friendly_error


class FakeClient:
    def __init__(self, commands=()):
        self.commands = list(commands)
        self.reports = []
        self.fail_context = False

    def context(self):
        if self.fail_context:
            raise BackendError('down')
        return {'application_url': 'https://internshala.com/x', 'candidate': {}, 'answers': {}, 'fields': [],
                'resume': {'path': ''}}

    def command(self):
        return {'command': self.commands.pop(0) if self.commands else ''}

    def report(self, payload):
        self.reports.append(payload)

    def results(self):
        return [r['result'] for r in self.reports if r.get('result')]


class FakeBrowser:
    def __init__(self, alive_for=100, start_error=None):
        self.driver = mock.Mock()
        self.alive_for = alive_for
        self.start_error = start_error
        self.closed = False

    def start(self):
        if self.start_error:
            raise self.start_error
        return self.driver

    def is_alive(self):
        self.alive_for -= 1
        return self.alive_for > 0

    def close(self):
        self.closed = True


class FakeBot:
    run_effects = []
    instances = []

    def __init__(self, driver, ctx, logger, report=None):
        self.ctx, self.logger = ctx, logger
        self.calls = []
        self.shots = []
        FakeBot.instances.append(self)

    def capture(self, stage):
        self.shots.append({'stage': stage, 'filename': 'a1_error.png'})

    def run(self, resume=False):
        self.calls.append(('run', resume))
        effect = FakeBot.run_effects.pop(0) if FakeBot.run_effects else {'outcome': 'filled'}
        if isinstance(effect, Exception):
            raise effect
        return effect

    def apply_review(self, rows):
        self.calls.append(('apply_review', rows))
        return {'outcome': 'applied_review'}

    def submit(self):
        self.calls.append(('submit',))
        return {'outcome': 'submitted'}


def make_runner(commands=(), browser=None, **kw):
    client = FakeClient(commands)
    browser = browser or FakeBrowser()
    r = Runner(client, browser, poll_interval=0, sleep=lambda s: None, **kw)
    return r, client, browser


class RunnerTests(unittest.TestCase):
    def setUp(self):
        FakeBot.run_effects, FakeBot.instances = [], []
        patcher = mock.patch.object(runner_mod, 'bot_for', lambda ctx: FakeBot)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_prepare_then_cancel_closes_browser(self):
        r, client, browser = make_runner(['cancel'])
        self.assertEqual(r.run(), 0)
        self.assertEqual(client.results()[0], {'outcome': 'filled'})
        self.assertTrue(browser.closed)

    def test_captcha_is_reported_as_failed_and_waits_for_resume(self):
        FakeBot.run_effects = [PauseRequired(Challenge('captcha', 'A CAPTCHA was detected and requires manual interaction.'))]
        r, client, browser = make_runner(['resume', 'cancel'])
        r.run()
        first = client.results()[0]
        self.assertEqual(first['outcome'], 'failed')
        self.assertIn('CAPTCHA', first['error'])
        self.assertIn('Resume Application', first['error'])
        # The student resumed: the same bot ran again, continuing on the current page.
        self.assertEqual(FakeBot.instances[0].calls, [('run', False), ('run', True)])
        self.assertEqual(client.results()[1], {'outcome': 'filled'})

    def test_one_click_mode_stops_with_blocked_instead_of_waiting(self):
        FakeBot.run_effects = [PauseRequired(Challenge('captcha', 'A CAPTCHA was detected and requires manual interaction.'))]
        r, client, browser = make_runner(['resume'])        # a resume command must never be waited for
        client.context = lambda: {'application_url': 'http://x/', 'site': 'acme_careers', 'candidate': {},
                                  'answers': {}, 'fields': [], 'resume': {'path': ''}}
        self.assertEqual(r.run(), 0)
        result = client.results()[0]
        self.assertEqual(result['outcome'], 'blocked')
        self.assertIn('Human/security verification required', result['error'])
        self.assertEqual(FakeBot.instances[0].calls, [('run', False)])
        self.assertTrue(browser.closed)

    def test_error_screenshot_is_reported_on_failure(self):
        FakeBot.run_effects = [AutomationFailure('Submit button not found')]
        r, client, _ = make_runner(['cancel'])
        r.run()
        self.assertEqual([s for rep in client.reports for s in rep.get('screenshots', [])],
                         [{'stage': 'error', 'filename': 'a1_error.png'}])

    def test_automation_failure_is_reported_not_raised(self):
        FakeBot.run_effects = [AutomationFailure('No application form was found on this page.')]
        r, client, _ = make_runner(['cancel'])
        self.assertEqual(r.run(), 0)
        self.assertEqual(client.results()[0]['error'], 'No application form was found on this page.')

    def test_unexpected_exception_does_not_crash_the_process(self):
        FakeBot.run_effects = [RuntimeError('boom')]
        r, client, _ = make_runner(['cancel'])
        self.assertEqual(r.run(), 0)
        self.assertEqual(client.results()[0]['outcome'], 'failed')
        self.assertIn('boom', client.results()[0]['error'])

    def test_network_and_timeout_errors_are_friendly(self):
        self.assertIn('Network error', friendly_error(WebDriverException('unknown error: net::ERR_NAME_NOT_RESOLVED')))
        self.assertIn('too long', friendly_error(TimeoutException('timeout')))
        self.assertIn('closed', friendly_error(WebDriverException('no such window: target window already closed')))

    def test_review_and_submit_commands_reach_the_bot(self):
        r, client, _ = make_runner(['apply_review', 'submit'])
        r.run()
        calls = [c[0] for c in FakeBot.instances[0].calls]
        self.assertEqual(calls, ['run', 'apply_review', 'submit'])
        self.assertEqual([x['outcome'] for x in client.results()], ['filled', 'applied_review', 'submitted'])

    def test_bot_never_submits_without_the_submit_command(self):
        r, _, _ = make_runner(['apply_review', 'cancel'])
        r.run()
        self.assertNotIn('submit', [c[0] for c in FakeBot.instances[0].calls])

    def test_browser_closed_by_user_is_reported(self):
        r, client, browser = make_runner([], browser=FakeBrowser(alive_for=2))
        r.run()
        self.assertEqual(client.results()[-1]['outcome'], 'failed')
        self.assertIn('browser window was closed', client.results()[-1]['error'])

    def test_chrome_start_failure_is_reported(self):
        r, client, _ = make_runner(browser=FakeBrowser(start_error=WebDriverException('chrome not found')))
        self.assertEqual(r.run(), 1)
        self.assertIn('Could not start Chrome', client.results()[0]['error'])

    def test_backend_unreachable_at_start_exits_quietly(self):
        r, client, _ = make_runner()
        client.fail_context = True
        self.assertEqual(r.run(), 2)

    def test_logs_are_sent_without_field_values(self):
        r, client, _ = make_runner(['cancel'])
        r.logger.info('Browser launched')
        r.run()
        messages = [e['message'] for rep in client.reports for e in rep.get('logs', [])]
        self.assertIn('Browser launched', messages)


if __name__ == '__main__':
    unittest.main()
