"""Tests for internship matching + the resume-based application workflow."""
import os
import shutil
import tempfile
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from api.models import (
    ApplicationField, ApplicationLog, InternshipApplication, Opportunity, StudentProfile,
)
from api.serializers import serialize_application
from api.services import applications as svc
from api.services.candidate import build_candidate
from api.services.internship_meta import describe
from api.services.matching import score_internship
from api.services.resume_source import list_resumes_in

MEDIA = tempfile.mkdtemp(prefix='ss_media_')


def make_internship(title='Python Django Intern', description='Internship at ABC Technologies — Stipend: ₹10,000 /month. '
                    'Ahmedabad. Skills: Python, Django, PostgreSQL, Docker.', link=None, source='internshala', **kw):
    link = link or f'https://internshala.com/internship/{Opportunity.objects.count() + 1}'
    return Opportunity.objects.create(
        title=title, opportunity_type=kw.pop('opportunity_type', 'Internship'), description=description,
        application_link=link, source=source, **kw)


@override_settings(MEDIA_ROOT=MEDIA)
class AppTestCase(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def make_student(self, username='asha', email='asha@example.com', resume=True, **profile):
        user = User.objects.create_user(username, email, 'pw-12345678')
        p = StudentProfile.objects.create(
            user=user, full_name=profile.pop('full_name', 'Asha Patel'), institution='GLS University',
            course='MCA', skills=profile.pop('skills', 'python, django, react'),
            preferred_opportunity_types='Internship', phone='9876543210', location='Ahmedabad',
            graduation_year='2026', **profile)
        if resume:
            p.resume.save('Asha_Resume.pdf', SimpleUploadedFile('Asha_Resume.pdf', b'%PDF-1.4 resume'), save=False)
            p.resume_text = 'python django react sql git'
            p.save()
        return user, p

    def login(self, user):
        client = Client()
        client.force_login(user)
        return client

    def api(self, client, method, path, data=None):
        kwargs = {'content_type': 'application/json'}
        if data is not None:
            import json
            kwargs['data'] = json.dumps(data)
        return getattr(client, method)(f'/api{path}' if path.endswith('/') else f'/api{path}/', **kwargs)

    def bot(self, application, token='tok-123'):
        application.bot_token_hash = svc.hash_token(token)
        application.save()
        return {'HTTP_X_BOT_TOKEN': token, 'REMOTE_ADDR': '127.0.0.1'}


class MatchScoreTests(AppTestCase):
    def test_skill_coverage_with_matched_and_missing(self):
        _, profile = self.make_student(skills='python, django, react')
        profile.resume_text = ''
        profile.save()
        result = score_internship(profile, make_internship())
        self.assertEqual(result['basis'], 'skills')
        self.assertEqual(result['required'], ['Django', 'Docker', 'PostgreSQL', 'Python'])
        self.assertEqual(result['matched'], ['Django', 'Python'])
        self.assertEqual(result['missing'], ['Docker', 'PostgreSQL'])
        self.assertEqual(result['score'], 50)

    def test_resume_only_mention_counts_as_weak_half_credit(self):
        _, profile = self.make_student(skills='python, django')
        profile.resume_text = 'worked with docker in a small project'
        profile.save()
        result = score_internship(profile, make_internship())
        self.assertEqual(result['weak'], ['Docker'])
        self.assertEqual(result['missing'], ['PostgreSQL'])
        self.assertEqual(result['score'], round(100 * 2.5 / 4))

    def test_keyword_fallback_when_listing_names_no_skills(self):
        _, profile = self.make_student(skills='marketing')
        opp = make_internship(title='Marketing Intern', description='Internship at XYZ')
        result = score_internship(profile, opp)
        self.assertEqual(result['basis'], 'keywords')
        self.assertEqual(result['score'], 55)
        other = make_internship(title='Chef', description='Cook things', link='https://x.com/chef')
        self.assertEqual(score_internship(profile, other)['score'], 0)

    def test_describe_extracts_listing_details(self):
        meta = describe(make_internship())
        self.assertEqual(meta['company'], 'ABC Technologies')
        self.assertEqual(meta['location'], 'Ahmedabad')
        self.assertIn('10,000', meta['stipend'])
        self.assertEqual(meta['source'], 'internshala')


class InternshipEndpointTests(AppTestCase):
    def test_requires_login(self):
        self.assertEqual(Client().get('/api/internships/matches/').status_code, 403)

    def test_matches_are_relevant_scored_sorted_and_internship_only(self):
        user, _ = self.make_student(skills='python, django')
        strong = make_internship(link='https://internshala.com/a')
        make_internship(title='Cooking Intern', description='Internship at Kitchen. Knife skills.',
                        link='https://internshala.com/b')
        make_internship(title='Python Scholarship', description='python', opportunity_type='Scholarship',
                        link='https://internshala.com/c')
        res = self.api(self.login(user), 'get', '/internships/matches/')
        self.assertEqual(res.status_code, 200)
        items = res.json()
        self.assertEqual([i['id'] for i in items], [strong.pk])
        item = items[0]
        for key in ('title', 'company', 'location', 'work_mode', 'stipend', 'duration', 'skills', 'source',
                    'posted_at', 'deadline', 'application_url'):
            self.assertIn(key, item)
        self.assertEqual(item['match']['score'], 50)
        self.assertIsNone(item['application'])

    def test_detail_includes_candidate_and_application_reference(self):
        user, profile = self.make_student()
        opp = make_internship()
        client = self.login(user)
        self.api(client, 'post', '/applications/', {'internship_id': opp.pk})
        data = self.api(client, 'get', f'/internships/{opp.pk}/').json()
        self.assertEqual(data['candidate']['email'], 'asha@example.com')
        self.assertEqual(data['application']['status'], 'draft')
        self.assertEqual(data['missing_profile_fields'], [])


class ApplicationCreationTests(AppTestCase):
    def test_create_associates_student_internship_resume_and_score(self):
        user, profile = self.make_student()
        opp = make_internship()
        res = self.api(self.login(user), 'post', '/applications/', {'internship_id': opp.pk})
        self.assertEqual(res.status_code, 201)
        data = res.json()
        self.assertEqual(data['status'], 'draft')
        self.assertFalse(data['already_exists'])
        self.assertEqual(data['resume']['source'], 'profile')
        self.assertIn('Asha_Resume', data['resume']['name'])
        self.assertEqual(data['match_score'], 50)
        application = InternshipApplication.objects.get()
        self.assertEqual((application.student, application.internship), (profile, opp))
        self.assertEqual(application.application_url, opp.application_link)
        self.assertTrue(os.path.isfile(application.resume_path))
        self.assertTrue(ApplicationLog.objects.filter(application=application, message='Application created').exists())

    def test_duplicate_returns_existing_application(self):
        user, _ = self.make_student()
        opp = make_internship()
        client = self.login(user)
        first = self.api(client, 'post', '/applications/', {'internship_id': opp.pk}).json()
        second = self.api(client, 'post', '/applications/', {'internship_id': opp.pk})
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.json()['already_exists'])
        self.assertEqual(second.json()['id'], first['id'])
        self.assertEqual(InternshipApplication.objects.count(), 1)

    def test_database_enforces_one_application_per_student_and_internship(self):
        from django.db import IntegrityError, transaction
        _, profile = self.make_student()
        opp = make_internship()
        InternshipApplication.objects.create(student=profile, internship=opp, application_url=opp.application_link)
        with self.assertRaises(IntegrityError), transaction.atomic():
            InternshipApplication.objects.create(student=profile, internship=opp, application_url=opp.application_link)

    def test_validation(self):
        user, _ = self.make_student()
        client = self.login(user)
        self.assertEqual(self.api(client, 'post', '/applications/', {}).status_code, 400)
        self.assertEqual(self.api(client, 'post', '/applications/', {'internship_id': 'x'}).status_code, 400)
        self.assertEqual(self.api(client, 'post', '/applications/', {'internship_id': 9999}).status_code, 404)
        scholarship = make_internship(opportunity_type='Scholarship', link='https://x.com/s')
        self.assertEqual(self.api(client, 'post', '/applications/', {'internship_id': scholarship.pk}).status_code, 400)

    def test_permissions_students_only_see_their_own(self):
        owner, _ = self.make_student('owner', 'o@example.com')
        other, _ = self.make_student('other', 'x@example.com')
        opp = make_internship()
        app_id = self.api(self.login(owner), 'post', '/applications/', {'internship_id': opp.pk}).json()['id']
        intruder = self.login(other)
        self.assertEqual(self.api(intruder, 'get', f'/applications/{app_id}/').status_code, 404)
        for action in ('prepare', 'start-automation', 'review', 'submit', 'cancel'):
            self.assertEqual(self.api(intruder, 'post', f'/applications/{app_id}/{action}/').status_code, 404, action)
        self.assertEqual(self.api(intruder, 'get', '/applications/').json(), [])
        self.assertEqual(Client().get('/api/applications/').status_code, 403)

    def test_payload_never_exposes_secrets_or_paths(self):
        user, _ = self.make_student()
        client = self.login(user)
        app_id = self.api(client, 'post', '/applications/', {'internship_id': make_internship().pk}).json()['id']
        application = InternshipApplication.objects.get(pk=app_id)
        application.bot_token_hash = svc.hash_token('secret-token')
        application.save()
        body = self.api(client, 'get', f'/applications/{app_id}/').content.decode()
        self.assertNotIn(application.bot_token_hash, body)
        self.assertNotIn('bot_token', body)
        self.assertNotIn(application.resume_path, body)
        self.assertNotIn('password', body.lower())


class StatusTransitionTests(AppTestCase):
    def setUp(self):
        _, self.profile = self.make_student()
        self.app = svc.get_or_create_application(self.profile, make_internship())[0]

    def test_valid_and_invalid_transitions(self):
        svc.set_status(self.app, 'preparing')
        svc.set_status(self.app, 'needs_review')
        svc.set_status(self.app, 'ready')
        svc.set_status(self.app, 'submitted')
        for target in ('draft', 'preparing', 'failed', 'withdrawn'):
            with self.assertRaises(svc.ApplicationError, msg=target):
                svc.set_status(self.app, target)

    def test_draft_cannot_jump_to_ready_or_submitted(self):
        for target in ('ready', 'submitted', 'needs_review', 'blocked'):
            with self.assertRaises(svc.ApplicationError):
                svc.set_status(self.app, target)

    def test_cancel_withdraws_but_not_a_submitted_application(self):
        svc.cancel(self.app)
        self.assertEqual(self.app.status, 'withdrawn')
        self.app.status = 'submitted'
        with self.assertRaises(svc.ApplicationError):
            svc.cancel(self.app)

    def test_withdrawn_can_be_reopened_via_prepare(self):
        svc.cancel(self.app)
        svc.prepare(self.app)
        self.assertEqual(self.app.status, 'draft')


class ResumeAssociationTests(AppTestCase):
    def test_defaults_to_profile_resume(self):
        _, profile = self.make_student()
        app = svc.get_or_create_application(profile, make_internship())[0]
        self.assertEqual(app.resume_source, 'profile')
        self.assertEqual(app.resume_path, profile.resume.path)

    def test_no_profile_resume_means_no_resume_is_selected(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        with open(os.path.join(folder, 'Asha_CV.pdf'), 'wb') as fh:
            fh.write(b'x')
        _, profile = self.make_student(resume=False, resume_folder=folder)   # a good resume sits in the folder
        app = svc.get_or_create_application(profile, make_internship())[0]
        self.assertEqual((app.resume_source, app.resume_path, app.resume_name), ('', '', ''))
        data = serialize_application(app)
        self.assertFalse(data['resume']['selected'])
        with self.assertRaises(svc.ApplicationError) as ctx:
            svc.start_automation(app)
        self.assertEqual(ctx.exception.message, 'Please upload your resume in your profile.')

    def test_disk_resume_is_used_only_when_the_student_chooses_it(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        for name in ('certificate_python.pdf', 'Asha_CV.pdf', 'notes.pdf'):
            with open(os.path.join(folder, name), 'wb') as fh:
                fh.write(b'x')
        _, profile = self.make_student(resume=False, resume_folder=folder)
        app = svc.get_or_create_application(profile, make_internship())[0]
        self.assertEqual(app.resume_path, '')                       # nothing picked automatically
        svc.select_resume(app, 'disk')                              # the student chooses a file from their folders
        self.assertEqual((app.resume_source, app.resume_name), ('disk', 'Asha_CV.pdf'))

    def test_ranking_prefers_resume_names_and_avoids_certificates(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        names = ['marksheet_certificate.pdf', 'document.pdf', 'my_cv.docx', 'Resume_final.pdf']
        for name in names:
            with open(os.path.join(folder, name), 'wb') as fh:
                fh.write(b'x')
        ranked = [os.path.basename(p) for p in list_resumes_in([folder])]
        self.assertEqual(set(ranked[:2]), {'my_cv.docx', 'Resume_final.pdf'})
        self.assertEqual(ranked[-1], 'marksheet_certificate.pdf')

    def test_change_resume_only_within_configured_folders(self):
        folder = tempfile.mkdtemp()
        outside = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        self.addCleanup(shutil.rmtree, outside, True)
        mine = os.path.join(folder, 'Other_Resume.pdf')
        stranger = os.path.join(outside, 'passwords.pdf')
        for path in (mine, stranger):
            with open(path, 'wb') as fh:
                fh.write(b'x')
        user, profile = self.make_student(resume_folder=folder)
        client = self.login(user)
        app_id = self.api(client, 'post', '/applications/', {'internship_id': make_internship().pk}).json()['id']

        options = self.api(client, 'get', f'/applications/{app_id}/resume/').json()['options']
        self.assertEqual({o['source'] for o in options}, {'profile', 'disk'})

        ok = self.api(client, 'put', f'/applications/{app_id}/resume/', {'source': 'disk', 'path': mine})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()['resume']['name'], 'Other_Resume.pdf')
        bad = self.api(client, 'put', f'/applications/{app_id}/resume/', {'source': 'disk', 'path': stranger})
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(InternshipApplication.objects.get().resume_path, mine)
        self.assertEqual(client.get(f'/api/applications/{app_id}/resume/file/').status_code, 200)

    def test_candidate_comes_from_profile_not_hardcoded(self):
        _, profile = self.make_student(github='https://github.com/asha', full_name='Asha Patel')
        profile.resume_keywords = {'technical_skills': ['sql', 'git'], 'experience_keywords': ['flask']}
        profile.save()
        c = build_candidate(profile)
        self.assertEqual((c['name'], c['first_name'], c['last_name']), ('Asha Patel', 'Asha', 'Patel'))
        self.assertEqual((c['email'], c['phone'], c['university'], c['degree']),
                         ('asha@example.com', '9876543210', 'GLS University', 'MCA'))
        self.assertEqual(c['skills'], ['Python', 'Django', 'React', 'SQL', 'Git'])
        self.assertEqual((c['github'], c['linkedin'], c['experience']), ('https://github.com/asha', '', ['flask']))


class AutomationLifecycleTests(AppTestCase):
    def setUp(self):
        self.user, self.profile = self.make_student()
        self.client = self.login(self.user)
        self.opp = make_internship()
        self.app_id = self.api(self.client, 'post', '/applications/', {'internship_id': self.opp.pk}).json()['id']
        self.url = f'/applications/{self.app_id}'

    def application(self):
        return InternshipApplication.objects.get(pk=self.app_id)

    def start(self):
        with mock.patch.object(svc, 'launch_runner') as launch:
            res = self.api(self.client, 'post', f'{self.url}/start-automation/')
        return res, launch

    def alive(self, application=None):
        application = application or self.application()
        application.runner_heartbeat = timezone.now()
        application.save()
        return application

    def report(self, payload, token='tok-123'):
        headers = self.bot(self.application(), token)
        return Client().post(f'/api/bot/applications/{self.app_id}/report/', data=payload,
                             content_type='application/json', **headers)

    FIELDS = [
        {'key': 'email', 'field_name': 'email', 'label': 'Email', 'field_type': 'email',
         'mapped_to': 'candidate.email', 'value': 'asha@example.com', 'confidence': 0.99,
         'required': True, 'requires_review': False, 'filled': True},
        {'key': 'resume', 'field_name': 'resume', 'label': 'Resume', 'field_type': 'file',
         'mapped_to': 'candidate.resume', 'value': 'Asha_Resume.pdf', 'confidence': 0.95, 'filled': True},
        {'key': 'expected_ctc', 'field_name': 'expected_ctc', 'label': 'Expected CTC', 'field_type': 'text',
         'mapped_to': None, 'value': '', 'confidence': 0.21, 'requires_review': True, 'filled': False,
         'question_key': 'expected_stipend', 'review_reason': 'Compensation expectations are your decision'},
    ]

    def test_start_sets_preparing_and_launches_runner_with_hashed_token(self):
        res, launch = self.start()
        self.assertEqual(res.status_code, 202)
        self.assertEqual(res.json()['status'], 'preparing')
        launch.assert_called_once()
        _, raw_token = launch.call_args[0]
        application = self.application()
        self.assertNotEqual(application.bot_token_hash, raw_token)
        self.assertTrue(svc.verify_token(application, raw_token))
        self.assertIsNotNone(application.started_at)
        self.assertNotIn(raw_token, res.content.decode())

    def test_start_requires_resume_and_basic_profile(self):
        self.profile.resume.delete(save=True)
        app = self.application()
        app.resume_path = ''
        app.save()
        res, launch = self.start()
        self.assertEqual(res.status_code, 400)
        launch.assert_not_called()
        self.assertEqual(self.application().status, 'draft')

    def test_start_blocked_without_email(self):
        self.user.email = ''
        self.user.save()
        res, launch = self.start()
        self.assertEqual(res.status_code, 400)
        self.assertIn('email', res.json()['error'])
        launch.assert_not_called()

    def test_cannot_start_twice_while_running(self):
        self.start()
        self.alive()
        res, launch = self.start()
        self.assertEqual(res.status_code, 409)
        launch.assert_not_called()

    def test_runner_launch_failure_marks_failed(self):
        with mock.patch.object(svc, 'launch_runner', side_effect=OSError('no python')):
            res = self.api(self.client, 'post', f'{self.url}/start-automation/')
        self.assertEqual(res.status_code, 500)
        self.assertEqual(self.application().status, 'failed')
        self.assertIn('no python', self.application().error_message)

    def test_report_with_review_fields_gives_needs_review(self):
        self.start()
        res = self.report({'step': 'Waiting', 'progress': 95, 'fields': self.FIELDS,
                           'flags': {'form_detected': True, 'resume_uploaded': True},
                           'logs': [{'level': 'info', 'message': '3 fields detected'}],
                           'result': {'outcome': 'filled'}})
        self.assertEqual(res.status_code, 200)
        application = self.application()
        self.assertEqual(application.status, 'needs_review')
        self.assertTrue(application.form_detected and application.resume_uploaded)
        data = self.api(self.client, 'get', self.url).json()
        self.assertEqual(data['counts'], {'detected': 3, 'completed': 2, 'needs_review': 1})
        ctc = next(f for f in data['fields'] if f['key'] == 'expected_ctc')
        self.assertTrue(ctc['needs_attention'])
        self.assertIsNone(ctc['mapped_to'])
        self.assertIn('3 fields detected', [entry['message'] for entry in data['logs']])

    def test_report_with_everything_safe_gives_ready(self):
        self.start()
        safe = [dict(f, requires_review=False, filled=True) for f in self.FIELDS]
        self.report({'fields': safe, 'result': {'outcome': 'filled'}})
        self.assertEqual(self.application().status, 'ready')

    def test_failure_report_stores_error_and_does_not_crash(self):
        self.start()
        self.report({'result': {'outcome': 'failed',
                                'error': 'A CAPTCHA was detected and requires manual interaction.'}})
        application = self.application()
        self.assertEqual(application.status, 'failed')
        self.assertIn('CAPTCHA', application.error_message)

    def test_resume_command_restarts_paused_live_browser_without_new_process(self):
        self.start()
        self.report({'result': {'outcome': 'failed', 'error': 'CAPTCHA'}})
        self.alive()
        res, launch = self.start()
        self.assertEqual(res.status_code, 202)
        launch.assert_not_called()
        application = self.application()
        self.assertEqual((application.status, application.pending_command), ('preparing', 'resume'))
        headers = self.bot(application)
        command = Client().get(f'/api/bot/applications/{self.app_id}/command/', **headers).json()
        self.assertEqual(command['command'], 'resume')
        again = Client().get(f'/api/bot/applications/{self.app_id}/command/', **headers).json()
        self.assertEqual(again['command'], '')   # consumed

    def test_stale_preparing_application_is_failed(self):
        self.start()
        InternshipApplication.objects.filter(pk=self.app_id).update(
            runner_heartbeat=timezone.now() - timedelta(minutes=10))
        data = self.api(self.client, 'get', self.url).json()
        self.assertEqual(data['status'], 'failed')
        self.assertIn('stopped responding', data['error_message'])


class ReviewAndSubmitTests(AppTestCase):
    """Approval gating: nothing is submitted without review + explicit approval."""

    def setUp(self):
        self.user, self.profile = self.make_student()
        self.client = self.login(self.user)
        self.app_id = self.api(self.client, 'post', '/applications/',
                               {'internship_id': make_internship().pk}).json()['id']
        self.url = f'/applications/{self.app_id}'
        application = InternshipApplication.objects.get(pk=self.app_id)
        svc.set_status(application, 'preparing')
        for raw in AutomationLifecycleTests.FIELDS:
            ApplicationField.objects.create(application=application, **{
                k: v for k, v in raw.items()})
        svc.set_status(application, 'needs_review', form_detected=True)

    def application(self):
        return InternshipApplication.objects.get(pk=self.app_id)

    def make_alive(self):
        InternshipApplication.objects.filter(pk=self.app_id).update(runner_heartbeat=timezone.now())

    def test_cannot_submit_while_fields_need_review(self):
        self.make_alive()
        res = self.api(self.client, 'post', f'{self.url}/submit/', {'approved': True})
        self.assertEqual(res.status_code, 409)
        self.assertEqual(self.application().pending_command, '')

    def test_review_resolves_fields_and_marks_ready(self):
        res = self.api(self.client, 'post', f'{self.url}/review/', {
            'fields': [{'key': 'expected_ctc', 'value': '10000', 'confirmed': True}]})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['status'], 'ready')
        field = ApplicationField.objects.get(key='expected_ctc')
        self.assertEqual((field.user_value, field.reviewed), ('10000', True))
        self.assertIsNotNone(self.application().reviewed_at)

    def test_unconfirmed_edit_keeps_needs_review(self):
        res = self.api(self.client, 'post', f'{self.url}/review/', {
            'fields': [{'key': 'expected_ctc', 'value': '10000', 'confirmed': False}]})
        self.assertEqual(res.json()['status'], 'needs_review')

    def test_review_rejects_unknown_fields_and_wrong_state(self):
        bad = self.api(self.client, 'post', f'{self.url}/review/', {'fields': [{'key': 'nope', 'value': 'x'}]})
        self.assertEqual(bad.status_code, 400)
        InternshipApplication.objects.filter(pk=self.app_id).update(status='draft')
        self.assertEqual(self.api(self.client, 'post', f'{self.url}/review/', {'fields': []}).status_code, 409)

    def test_submit_needs_explicit_approval_ready_status_and_live_browser(self):
        self.api(self.client, 'post', f'{self.url}/review/', {
            'fields': [{'key': 'expected_ctc', 'value': '10000'}]})
        self.make_alive()
        for body in ({}, {'approved': False}, {'approved': 'yes'}, {'approved': 1}):
            res = self.api(self.client, 'post', f'{self.url}/submit/', body)
            self.assertEqual(res.status_code, 400, body)
        self.assertEqual(self.application().pending_command, '')

        InternshipApplication.objects.filter(pk=self.app_id).update(runner_heartbeat=None)
        self.assertEqual(self.api(self.client, 'post', f'{self.url}/submit/', {'approved': True}).status_code, 409)

        self.make_alive()
        ok = self.api(self.client, 'post', f'{self.url}/submit/', {'approved': True})
        self.assertEqual(ok.status_code, 202)
        application = self.application()
        self.assertEqual(application.pending_command, 'submit')
        self.assertIsNotNone(application.submit_requested_at)
        self.assertEqual(application.status, 'ready')   # only the runner can mark it submitted
        self.assertTrue(application.logs.filter(message='Student approved submission').exists())

    def test_runner_reports_submitted_after_approval(self):
        self.api(self.client, 'post', f'{self.url}/review/', {'fields': [{'key': 'expected_ctc', 'value': '1'}]})
        self.make_alive()
        self.api(self.client, 'post', f'{self.url}/submit/', {'approved': True})
        application = self.application()
        headers = {'HTTP_X_BOT_TOKEN': 't', 'REMOTE_ADDR': '127.0.0.1'}
        application.bot_token_hash = svc.hash_token('t')
        application.save()
        Client().post(f'/api/bot/applications/{self.app_id}/report/', data={'result': {'outcome': 'submitted'}},
                      content_type='application/json', **headers)
        application = self.application()
        self.assertEqual(application.status, 'submitted')
        self.assertIsNotNone(application.submitted_at)

    def test_mark_submitted_only_after_approval(self):
        self.assertEqual(self.api(self.client, 'post', f'{self.url}/mark-submitted/').status_code, 409)
        self.api(self.client, 'post', f'{self.url}/review/', {'fields': [{'key': 'expected_ctc', 'value': '1'}]})
        self.make_alive()
        self.api(self.client, 'post', f'{self.url}/submit/', {'approved': True})
        self.assertEqual(self.api(self.client, 'post', f'{self.url}/mark-submitted/').status_code, 200)
        self.assertEqual(self.application().status, 'submitted')

    def test_cancel_endpoint(self):
        res = self.api(self.client, 'post', f'{self.url}/cancel/')
        self.assertEqual(res.json()['status'], 'withdrawn')

    def test_draft_answers_are_saved_and_given_to_the_bot(self):
        InternshipApplication.objects.filter(pk=self.app_id).update(status='draft')
        res = self.api(self.client, 'patch', self.url, {'answers': {'why_hire': 'I learn fast.'}})
        self.assertEqual(res.json()['answers']['why_hire'], 'I learn fast.')
        self.assertEqual(svc.bot_context(self.application())['answers']['why_hire'], 'I learn fast.')


class BotEndpointSecurityTests(AppTestCase):
    def setUp(self):
        _, self.profile = self.make_student()
        self.app = svc.get_or_create_application(self.profile, make_internship())[0]
        self.base = f'/api/bot/applications/{self.app.pk}'

    def test_rejects_missing_wrong_token_and_non_loopback(self):
        self.bot(self.app, 'right')
        client = Client()
        self.assertEqual(client.get(f'{self.base}/context/', REMOTE_ADDR='127.0.0.1').status_code, 403)
        self.assertEqual(client.get(f'{self.base}/context/', HTTP_X_BOT_TOKEN='wrong', REMOTE_ADDR='127.0.0.1').status_code, 403)
        self.assertEqual(client.get(f'{self.base}/context/', HTTP_X_BOT_TOKEN='right', REMOTE_ADDR='10.0.0.5').status_code, 403)
        self.assertEqual(client.post(f'{self.base}/report/', data={}, content_type='application/json',
                                     HTTP_X_BOT_TOKEN='wrong', REMOTE_ADDR='127.0.0.1').status_code, 403)

    def test_no_token_stored_means_nobody_gets_in(self):
        self.assertEqual(Client().get(f'{self.base}/context/', HTTP_X_BOT_TOKEN='', REMOTE_ADDR='127.0.0.1').status_code, 403)

    def test_student_session_cannot_use_bot_endpoints(self):
        user = self.profile.user
        client = self.login(user)
        self.assertEqual(client.get(f'{self.base}/context/', REMOTE_ADDR='127.0.0.1').status_code, 403)

    def test_context_has_candidate_and_resume_but_no_credentials(self):
        headers = self.bot(self.app, 'right')
        data = Client().get(f'{self.base}/context/', **headers).json()
        self.assertEqual(data['candidate']['email'], 'asha@example.com')
        self.assertEqual(data['resume']['path'], self.app.resume_path)
        text = str(data).lower()
        for secret in ('password', 'sessionid', 'bot_token', 'smtp'):
            self.assertNotIn(secret, text)

    def test_report_after_withdrawal_only_appends_logs(self):
        headers = self.bot(self.app, 'right')
        svc.cancel(self.app)
        res = Client().post(f'{self.base}/report/', data={
            'logs': [{'level': 'info', 'message': 'late'}], 'result': {'outcome': 'filled'}},
            content_type='application/json', **headers)
        self.assertEqual(res.status_code, 200)
        self.app.refresh_from_db()
        self.assertEqual(self.app.status, 'withdrawn')


class ProfileFieldsTests(AppTestCase):
    def test_profile_accepts_application_fields(self):
        user, _ = self.make_student()
        res = self.api(self.login(user), 'put', '/profile/', {
            'phone': '9000000000', 'github': 'https://github.com/asha', 'graduation_year': '2027',
            'application_answers': {'why_hire': 'Because.'}})
        self.assertEqual(res.status_code, 200)
        profile = StudentProfile.objects.get(user=user)
        self.assertEqual((profile.phone, profile.graduation_year), ('9000000000', '2027'))
        self.assertEqual(profile.application_answers, {'why_hire': 'Because.'})


class AdminApplicationTests(AppTestCase):
    def setUp(self):
        self.staff = User.objects.create_user('boss', 'boss@example.com', 'pw-12345678', is_staff=True)
        user, self.profile = self.make_student()
        self.app = svc.get_or_create_application(self.profile, make_internship())[0]
        svc.set_status(self.app, 'preparing')
        svc.set_status(self.app, 'failed', error_message='A CAPTCHA was detected')
        ApplicationField.objects.create(application=self.app, key='email', label='Email', value='asha@example.com',
                                        mapped_to='candidate.email', filled=True)
        svc.log(self.app, 'Form detected')

    def test_non_staff_forbidden(self):
        user = User.objects.get(username='asha')
        client = self.login(user)
        self.assertEqual(client.get('/api/admin/applications/').status_code, 403)
        self.assertEqual(client.get(f'/api/admin/applications/{self.app.pk}/logs/').status_code, 403)

    def test_statistics_sources_and_failures(self):
        other_user, other = self.make_student('b', 'b@example.com')
        done = svc.get_or_create_application(other, make_internship(source='indeed', link='https://indeed.com/1'))[0]
        done.status = 'submitted'
        done.save()
        data = self.api(self.login(self.staff), 'get', '/admin/applications/').json()
        self.assertEqual((data['total'], data['submitted'], data['failed'], data['needs_review']), (2, 1, 1, 0))
        self.assertEqual(data['by_source'], {'internshala': 1, 'indeed': 1})
        self.assertEqual(data['failures'][0]['error_message'], 'A CAPTCHA was detected')

    def test_admin_views_expose_no_candidate_data(self):
        client = self.login(self.staff)
        body = (client.get('/api/admin/applications/').content
                + client.get(f'/api/admin/applications/{self.app.pk}/logs/').content).decode()
        for private in ('asha@example.com', 'Asha Patel', '9876543210', 'asha'):
            self.assertNotIn(private, body)
        logs = client.get(f'/api/admin/applications/{self.app.pk}/logs/').json()
        self.assertIn('Form detected', [entry['message'] for entry in logs['logs']])
        self.assertEqual(logs['fields'][0]['mapped_to'], 'candidate.email')
        self.assertNotIn('value', logs['fields'][0])


class StaleResumeTests(AppTestCase):
    def test_a_saved_resume_that_is_gone_or_no_longer_the_students_is_not_shown_as_selected(self):
        user, profile = self.make_student()
        app = svc.get_or_create_application(profile, make_internship())[0]
        self.assertTrue(svc.resume_is_usable(app))
        self.assertTrue(serialize_application(app)['resume']['selected'])

        profile.resume.delete(save=True)                # the student removed their resume
        app.refresh_from_db()
        self.assertFalse(svc.resume_is_usable(app))
        self.assertFalse(serialize_application(app)['resume']['selected'])
        with self.assertRaises(svc.ApplicationError) as ctx:
            svc.start_automation(app)
        self.assertEqual(ctx.exception.message, 'Please upload your resume in your profile.')

    def test_missing_file_is_not_usable(self):
        user, profile = self.make_student()
        app = svc.get_or_create_application(profile, make_internship())[0]
        app.resume_source, app.resume_path = 'disk', os.path.join(tempfile.gettempdir(), 'nope-123.pdf')
        self.assertFalse(svc.resume_is_usable(app))
