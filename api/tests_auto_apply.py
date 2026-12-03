"""One-click "Apply Automatically": site support, queue, auto-submit, retry,
blocked status, answers, screenshots and the bundled demo pages."""
import os
import shutil
import tempfile
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from api.models import ApplicationField, ApplicationScreenshot, InternshipApplication, Opportunity, StudentProfile
from api.services import applications as svc
from api.services.answers import generate_answers
from api.services.application_sites import resolve_site
from api.views_demo_sites import RECEIVED

MEDIA = tempfile.mkdtemp(prefix='ss_media_auto_')
BASE = 'http://127.0.0.1:8000'


def demo(slug, title='Python Developer Intern'):
    n = Opportunity.objects.count()
    return Opportunity.objects.create(
        title=title, opportunity_type='Internship', source='demo',
        description='Internship at Acme Labs — Stipend: 8000. Python, Django, SQL.',
        application_link=f'{BASE}/demo-sites/{slug}/' + (f'?n={n}' if n else ''))


@override_settings(MEDIA_ROOT=MEDIA)
class AutoApplyCase(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.user = User.objects.create_user('asha', 'asha@example.com', 'pw-12345678')
        self.profile = StudentProfile.objects.create(
            user=self.user, full_name='Asha Patel', institution='GLS University', course='MCA',
            skills='python, django', preferred_opportunity_types='Internship', phone='9876543210',
            graduation_year='2026', location='Ahmedabad')
        self.profile.resume.save('r.pdf', SimpleUploadedFile('r.pdf', b'%PDF-1.4 x'), save=True)
        self.client = Client()
        self.client.force_login(self.user)

    def post(self, path, data=None):
        import json
        return self.client.post(f'/api{path}', data=json.dumps(data or {}), content_type='application/json')

    def start(self, ids):
        with mock.patch.object(svc, 'launch_runner') as launch:
            res = self.post('/applications/start/', {'internship_ids': ids})
        return res, launch


class SupportedSitesTests(AutoApplyCase):
    def test_only_public_demo_forms_are_supported(self):
        self.assertEqual(resolve_site(f'{BASE}/demo-sites/acme/')[0], 'acme_careers')
        self.assertEqual(resolve_site('http://localhost:8765/demo-sites/globex/')[0], 'globex_interns')
        for url in ('https://internshala.com/internship/detail/x', 'https://www.linkedin.com/jobs/1',
                    'https://evil.example/demo-sites/acme/', f'{BASE}/demo-sites/unknown/'):
            self.assertEqual(resolve_site(url), (None, None), url)

    def test_disabled_site_is_not_supported(self):
        cfg = {k: dict(v) for k, v in __import__('django.conf').conf.settings.SUPPORTED_APPLICATION_SITES.items()}
        cfg['acme_careers']['enabled'] = False
        with override_settings(SUPPORTED_APPLICATION_SITES=cfg):
            self.assertIsNone(resolve_site(f'{BASE}/demo-sites/acme/')[0])

    def test_matches_flag_auto_apply_support(self):
        a, other = demo('acme'), Opportunity.objects.create(
            title='Python Intern', opportunity_type='Internship', description='python',
            application_link='https://internshala.com/x', source='internshala')
        items = {i['id']: i for i in self.client.get('/api/internships/matches/?all=1').json()}
        self.assertTrue(items[a.pk]['auto_apply']['supported'])
        self.assertFalse(items[other.pk]['auto_apply']['supported'])


class StartTests(AutoApplyCase):
    def test_one_click_creates_application_and_starts_the_runner(self):
        opp = demo('acme')
        res, launch = self.start([opp.pk])
        self.assertEqual(res.status_code, 202)
        self.assertEqual(res.json()['results'][0]['result'], 'queued')
        launch.assert_called_once()
        app = InternshipApplication.objects.get()
        self.assertEqual((app.status, app.website, app.attempts), ('preparing', 'acme_careers', 1))
        self.assertIsNone(app.queued_at)
        self.assertTrue(app.generated_answers)         # answers stored before the form is touched

    def test_batch_runs_sequentially(self):
        opps = [demo('acme'), demo('northwind', 'Web Intern'), demo('globex', 'Backend Intern')]
        res, launch = self.start([o.pk for o in opps])
        self.assertEqual([r['result'] for r in res.json()['results']], ['queued'] * 3)
        self.assertEqual(launch.call_count, 1)          # only the first runs now
        apps = InternshipApplication.objects.order_by('queued_at', 'id')
        self.assertEqual([a.status for a in apps], ['preparing', 'draft', 'draft'])
        self.assertEqual([bool(a.queued_at) for a in apps], [False, True, True])

        # The first finishes -> the next starts.
        first = apps[0]
        first.bot_token_hash = svc.hash_token('t')
        first.status = 'ready'          # a form is submitted from "ready"
        first.save()
        with mock.patch.object(svc, 'launch_runner') as launch2:
            svc.apply_report(first, {'result': {'outcome': 'submitted', 'confirmation': 'Thank you!'}})
        self.assertEqual(launch2.call_count, 1)
        first.refresh_from_db()
        self.assertEqual((first.status, first.confirmation_message), ('submitted', 'Thank you!'))
        self.assertEqual(InternshipApplication.objects.filter(status='preparing').count(), 1)

    def test_batch_size_is_limited(self):
        ids = [demo('acme', f'Intern {i}').pk for i in range(4)]
        res, launch = self.start(ids)
        self.assertEqual(res.status_code, 400)
        self.assertIn('at most 3', res.json()['error'])
        launch.assert_not_called()
        self.assertEqual(InternshipApplication.objects.count(), 0)

    def test_unsupported_site_is_refused_without_creating_anything(self):
        opp = Opportunity.objects.create(title='X', opportunity_type='Internship', description='d',
                                         application_link='https://internshala.com/x', source='internshala')
        res, launch = self.start([opp.pk])
        self.assertEqual(res.json()['results'][0]['result'], 'unsupported')
        launch.assert_not_called()
        self.assertEqual(InternshipApplication.objects.count(), 0)

    def test_duplicate_submitted_application_is_not_repeated(self):
        opp = demo('acme')
        app, _ = svc.get_or_create_application(self.profile, opp)
        InternshipApplication.objects.filter(pk=app.pk).update(status='submitted')
        res, launch = self.start([opp.pk])
        self.assertEqual(res.json()['results'][0]['result'], 'already_applied')
        launch.assert_not_called()
        self.assertEqual(InternshipApplication.objects.count(), 1)

    def test_running_application_is_not_started_twice(self):
        opp = demo('acme')
        self.start([opp.pk])
        res, launch = self.start([opp.pk])
        self.assertEqual(res.json()['results'][0]['result'], 'in_progress')
        launch.assert_not_called()

    def test_auto_apply_switch_off_blocks_start(self):
        StudentProfile.objects.filter(pk=self.profile.pk).update(auto_apply_enabled=False)
        res, launch = self.start([demo('acme').pk])
        self.assertEqual(res.status_code, 400)
        self.assertIn('switched off', res.json()['error'])
        launch.assert_not_called()

    def test_validation_and_auth(self):
        self.assertEqual(self.post('/applications/start/', {'internship_ids': []}).status_code, 400)
        self.assertEqual(self.post('/applications/start/', {'internship_ids': ['x']}).status_code, 400)
        self.assertEqual(Client().post('/api/applications/start/').status_code, 403)

    def test_settings_are_saved_on_the_profile(self):
        import json
        res = self.client.put('/api/profile/', data=json.dumps({'require_confirmation': False, 'auto_apply_enabled': True}),
                              content_type='application/json')
        self.assertEqual(res.status_code, 200)
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.require_confirmation)


class AutoSubmitTests(AutoApplyCase):
    def running(self, require_confirmation):
        StudentProfile.objects.filter(pk=self.profile.pk).update(require_confirmation=require_confirmation)
        self.profile.refresh_from_db()
        self.start([demo('acme').pk])
        app = InternshipApplication.objects.get()
        app.bot_token_hash = svc.hash_token('t')
        app.save()
        return app

    FIELD = {'key': 'email', 'label': 'Email', 'field_type': 'email', 'mapped_to': 'candidate.email',
             'value': 'asha@example.com', 'confidence': 0.99, 'filled': True, 'requires_review': False}

    def test_confirmation_off_submits_by_itself_when_the_form_is_complete(self):
        app = self.running(require_confirmation=False)
        self.assertTrue(app.auto_submit)
        svc.apply_report(app, {'fields': [self.FIELD], 'result': {'outcome': 'filled'}})
        app.refresh_from_db()
        self.assertEqual((app.status, app.pending_command), ('ready', 'submit'))
        self.assertIsNotNone(app.submit_requested_at)

    def test_confirmation_on_waits_for_the_student(self):
        app = self.running(require_confirmation=True)
        self.assertFalse(app.auto_submit)
        svc.apply_report(app, {'fields': [self.FIELD], 'result': {'outcome': 'filled'}})
        app.refresh_from_db()
        self.assertEqual((app.status, app.pending_command), ('ready', ''))

    def test_incomplete_form_is_never_auto_submitted(self):
        app = self.running(require_confirmation=False)
        bad = dict(self.FIELD, key='stipend', label='Expected stipend', mapped_to=None, requires_review=True,
                   filled=False, value='')
        svc.apply_report(app, {'fields': [self.FIELD, bad], 'result': {'outcome': 'filled'}})
        app.refresh_from_db()
        self.assertEqual((app.status, app.pending_command), ('needs_review', ''))

    def test_submitted_record_keeps_what_was_submitted(self):
        app = self.running(require_confirmation=False)
        ApplicationField.objects.create(application=app, key='email', label='Email', field_type='email',
                                        value='asha@example.com', filled=True)
        ApplicationField.objects.create(application=app, key='resume', label='Resume', field_type='file', filled=True)
        app.resume_name = 'resume.pdf'
        app.status = 'ready'
        app.save()
        svc.apply_report(app, {'result': {'outcome': 'submitted', 'confirmation': 'Application received'}})
        app.refresh_from_db()
        self.assertEqual(app.submission_snapshot, {'Email': 'asha@example.com', 'Resume': 'resume.pdf'})
        self.assertEqual(app.confirmation_message, 'Application received')


class BlockedRetryTests(AutoApplyCase):
    def test_blocked_status_and_retry(self):
        self.start([demo('securecorp', 'Security Intern').pk])
        app = InternshipApplication.objects.get()
        svc.apply_report(app, {'result': {'outcome': 'blocked', 'error': 'Human/security verification required.'}})
        app.refresh_from_db()
        self.assertEqual(app.status, 'blocked')
        self.assertIn('security verification', app.error_message)

        with mock.patch.object(svc, 'launch_runner') as launch:
            res = self.post(f'/applications/{app.pk}/retry/')
        self.assertEqual(res.status_code, 202)
        launch.assert_called_once()
        app.refresh_from_db()
        self.assertEqual((app.status, app.attempts), ('preparing', 2))

    def test_retry_failed_application(self):
        self.start([demo('acme').pk])
        app = InternshipApplication.objects.get()
        svc.apply_report(app, {'result': {'outcome': 'failed', 'error': 'Submit button not found'}})
        with mock.patch.object(svc, 'launch_runner'):
            self.assertEqual(self.post(f'/applications/{app.pk}/retry/').status_code, 202)

    def test_retry_is_refused_for_submitted_and_unsupported(self):
        app, _ = svc.get_or_create_application(self.profile, demo('acme'))
        InternshipApplication.objects.filter(pk=app.pk).update(status='submitted')
        self.assertEqual(self.post(f'/applications/{app.pk}/retry/').status_code, 409)
        other = Opportunity.objects.create(title='X', opportunity_type='Internship', description='d',
                                           application_link='https://internshala.com/y')
        app2, _ = svc.get_or_create_application(self.profile, other)
        InternshipApplication.objects.filter(pk=app2.pk).update(status='failed')
        self.assertEqual(self.post(f'/applications/{app2.pk}/retry/').status_code, 400)

    def test_retry_belongs_to_the_owner(self):
        app, _ = svc.get_or_create_application(self.profile, demo('acme'))
        InternshipApplication.objects.filter(pk=app.pk).update(status='failed')
        stranger = Client()
        stranger.force_login(User.objects.create_user('b', 'b@x.com', 'pw-12345678'))
        StudentProfile.objects.create(user=User.objects.get(username='b'))
        self.assertEqual(stranger.post(f'/api/applications/{app.pk}/retry/').status_code, 404)


class ScreenshotTests(AutoApplyCase):
    def test_screenshots_are_stored_listed_and_served_to_the_owner_only(self):
        self.start([demo('acme').pk])
        app = InternshipApplication.objects.get()
        folder = svc.screenshot_dir(app)
        (folder / 'a1_form_filled.png').write_bytes(b'\x89PNG\r\n\x1a\nfake')
        svc.apply_report(app, {'screenshots': [{'stage': 'form_filled', 'filename': 'a1_form_filled.png'},
                                               {'stage': 'ghost', 'filename': 'missing.png'},
                                               {'stage': 'evil', 'filename': '../../db.sqlite3'}]})
        shots = ApplicationScreenshot.objects.filter(application=app)
        self.assertEqual([s.stage for s in shots], ['form_filled'])
        detail = self.client.get(f'/api/applications/{app.pk}/').json()
        self.assertEqual(len(detail['screenshots']), 1)
        res = self.client.get(detail['screenshots'][0]['url'])
        self.assertEqual((res.status_code, res['Content-Type']), (200, 'image/png'))
        stranger = Client()
        stranger.force_login(User.objects.create_user('c', 'c@x.com', 'pw-12345678'))
        StudentProfile.objects.create(user=User.objects.get(username='c'))
        self.assertEqual(stranger.get(detail['screenshots'][0]['url']).status_code, 404)

    def test_context_gives_the_bot_a_folder_and_trusted_answers(self):
        self.start([demo('acme').pk])
        ctx = svc.bot_context(InternshipApplication.objects.get())
        self.assertEqual((ctx['site'], ctx['attempt']), ('acme_careers', 1))
        self.assertTrue(os.path.isdir(ctx['screenshot_dir']))
        self.assertIn('why_join', ctx['trusted_answers'])


class AnswerGenerationTests(AutoApplyCase):
    def test_answers_use_only_profile_facts(self):
        opp = demo('acme')
        answers = generate_answers(self.profile, opp)
        text = ' '.join(answers.values())
        for fact in ('Asha Patel', 'MCA', 'GLS University', 'Python', 'Django', 'Python Developer Intern'):
            self.assertIn(fact, text)
        self.assertNotIn('years of experience', text.lower())
        self.assertNotIn('previous_experience', answers)      # no resume experience -> nothing invented
        self.assertNotIn('React', text)                       # skill the student did not list

    def test_empty_profile_yields_no_answers(self):
        empty = StudentProfile.objects.create(user=User.objects.create_user('e', 'e@x.com', 'pw-12345678'))
        self.assertEqual(generate_answers(empty, demo('acme')).get('why_hire', ''), '')


class DemoSiteTests(TestCase):
    def setUp(self):
        RECEIVED.clear()

    def test_pages_render_without_login(self):
        for slug in ('acme', 'northwind', 'globex', 'securecorp'):
            res = self.client.get(f'/demo-sites/{slug}/')
            self.assertEqual(res.status_code, 200, slug)
            self.assertIn(b'<form', res.content)
            self.assertNotIn(b'type="password"', res.content)
        self.assertEqual(self.client.get('/demo-sites/nope/').status_code, 404)
        self.assertIn(b'g-recaptcha', self.client.get('/demo-sites/securecorp/').content)

    def test_server_side_validation_rejects_incomplete_forms(self):
        res = self.client.post('/demo-sites/acme/', {'full_name': 'A', 'email': 'bad', 'phone': '123'})
        self.assertIn(b'Please fix', res.content)
        self.assertNotIn(b'Thank you', res.content)
        self.assertEqual(RECEIVED, [])

    def test_valid_submission_with_resume_is_received(self):
        data = {'full_name': 'Asha', 'email': 'a@b.co', 'phone': '9876543210', 'college': 'GLS', 'degree': 'MCA',
                'motivation': 'Because', 'resume': SimpleUploadedFile('cv.pdf', b'%PDF')}
        res = self.client.post('/demo-sites/acme/', data)
        self.assertIn(b'Thank you for applying', res.content)
        self.assertEqual(RECEIVED[-1]['file'], {'name': 'cv.pdf', 'size': 4})

    @override_settings(ENABLE_DEMO_SITES=False)
    def test_disabled_outside_development(self):
        self.assertEqual(self.client.get('/demo-sites/acme/').status_code, 404)


class ResumeRequiredTests(AutoApplyCase):
    def test_one_click_is_refused_without_a_profile_resume(self):
        self.profile.resume.delete(save=True)
        res, launch = self.start([demo('acme').pk])
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()['error'], 'Please upload your resume in your profile.')
        launch.assert_not_called()
        self.assertEqual(InternshipApplication.objects.count(), 0)
