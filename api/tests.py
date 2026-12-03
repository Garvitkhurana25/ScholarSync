import os
import shutil
import tempfile
from datetime import date
from io import BytesIO
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from requests.exceptions import RequestException

from api.models import BotRun, EmailSettings, Notification, Opportunity, StudentProfile
from api.services import email as email_service
from api.services.ingest import clean_record, ingest_batch, parse_date
from api.services.matching import match_new_opportunity, match_student, matches
from api.services.resume import (
    extract_resume_keywords,
    extract_skills,
    extract_text,
    preprocess_text,
    resume_keywords,
    split_sections,
)
from api.services.resume_source import newest_resume_in

LOCMEM = 'django.core.mail.backends.locmem.EmailBackend'


class IngestTests(TestCase):
    def test_parse_date_formats(self):
        self.assertEqual(parse_date('2026-12-31'), date(2026, 12, 31))
        self.assertEqual(parse_date('31-12-2026'), date(2026, 12, 31))
        self.assertEqual(parse_date('31 Dec 2026'), date(2026, 12, 31))
        self.assertEqual(parse_date('31 December 2026'), date(2026, 12, 31))
        self.assertIsNone(parse_date('not a date'))
        self.assertIsNone(parse_date(''))

    def test_clean_record_normalizes(self):
        cleaned = clean_record({
            'title': '  Data   Science   Internship  ',
            'opportunity_type': 'intern',
            'application_link': 'example.com/job/1',
            'deadline': '31 Dec 2026',
            'description': '  A  description  ',
        })
        self.assertEqual(cleaned['title'], 'Data Science Internship')
        self.assertEqual(cleaned['opportunity_type'], 'Internship')
        self.assertEqual(cleaned['application_link'], 'https://example.com/job/1')
        self.assertEqual(cleaned['deadline'], date(2026, 12, 31))

    def test_clean_record_invalid(self):
        with self.assertRaises(ValueError):
            clean_record({'title': '', 'opportunity_type': 'Internship', 'application_link': 'x'})
        with self.assertRaises(ValueError):
            clean_record({'title': 'T', 'opportunity_type': 'bogus', 'application_link': 'x'})

    def test_ingest_dedup_and_counts(self):
        items = [
            {'title': 'A', 'opportunity_type': 'Internship', 'application_link': 'http://x/1'},
            {'title': 'A', 'opportunity_type': 'Internship', 'application_link': 'http://x/1'},
            {'title': '', 'opportunity_type': 'Internship', 'application_link': 'http://x/bad'},
        ]
        result = ingest_batch('test', items)
        self.assertEqual(result['run'].records_found, 3)
        self.assertEqual(result['run'].records_saved, 1)
        self.assertEqual(result['run'].duplicates_skipped, 1)
        self.assertEqual(result['run'].errors, 1)
        self.assertEqual(result['run'].status, 'partial')
        self.assertEqual(Opportunity.objects.count(), 1)
        self.assertEqual(Opportunity.objects.get().source, 'test')

    def test_ingest_full_failure(self):
        result = ingest_batch('test', [{'title': '', 'opportunity_type': 'Internship', 'application_link': ''}])
        self.assertEqual(result['run'].status, 'failed')
        self.assertEqual(BotRun.objects.count(), 1)


class MatchingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('student', 'student@example.com', 'pass12345')
        self.profile = StudentProfile.objects.create(
            user=self.user,
            full_name='Student',
            skills='data science, marketing',
            preferred_opportunity_types='Internship',
        )
        self.opp = Opportunity.objects.create(
            title='Data Science Internship',
            opportunity_type='Internship',
            description='Work with Python and pandas.',
            application_link='http://x/opp1',
        )

    def test_matches_by_keyword_and_type(self):
        self.assertTrue(matches(self.profile, self.opp))

    def test_type_mismatch_does_not_match(self):
        self.opp.opportunity_type = 'Scholarship'
        self.opp.save()
        self.assertFalse(matches(self.profile, self.opp))

    def test_no_keyword_overlap_does_not_match(self):
        self.profile.skills = 'architecture'
        self.profile.save()
        self.assertFalse(matches(self.profile, self.opp))

    def test_multiple_word_keyword_matches(self):
        self.profile.skills = 'data science'
        self.profile.save()
        self.assertTrue(matches(self.profile, self.opp))

    @override_settings(EMAIL_BACKEND=LOCMEM)
    def test_match_creates_notification_and_email_once(self):
        match_new_opportunity(self.opp)
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, '[ScholarSync] New Internship matches your profile')
        self.assertIn('Data Science Internship', mail.outbox[0].body)
        self.assertIn('student@example.com', mail.outbox[0].to)
        # Email must carry the real apply link: plain-text fallback + clickable HTML.
        self.assertIn('http://x/opp1', mail.outbox[0].body)
        html = next((c for c, m in mail.outbox[0].alternatives if m == 'text/html'), None)
        self.assertIsNotNone(html)
        self.assertIn('href="http://x/opp1"', html)
        self.assertIn('>Apply here</a>', html)

        # Re-running the same opportunity must not duplicate notifications.
        match_new_opportunity(self.opp)
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(EMAIL_BACKEND=LOCMEM)
    def test_match_student_scans_existing(self):
        match_student(self.profile)
        self.assertEqual(Notification.objects.count(), 1)

    @override_settings(EMAIL_BACKEND=LOCMEM)
    def test_resume_keywords_drive_matching(self):
        # Empty typed skills/preferences, but stored resume keywords include 'django'.
        self.profile.skills = ''
        self.profile.preferred_opportunity_types = ''
        self.profile.resume_keywords = ['django', 'rest', 'apis']
        self.profile.save()
        opp = Opportunity.objects.create(
            title='Django Backend Intern',
            opportunity_type='Internship',
            description='Build rest APIs with Django.',
            application_link='http://x/dj1',
        )
        match_new_opportunity(opp)
        self.assertEqual(Notification.objects.count(), 1)


class ResumeTests(TestCase):
    @staticmethod
    def make_docx(text='Python Data Science Internship marketing analytics'):
        from docx import Document
        doc = Document()
        doc.add_paragraph(text)
        buf = BytesIO()
        doc.save(buf)
        return SimpleUploadedFile(
            'resume.docx',
            buf.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        )

    def test_extract_text_docx(self):
        text = extract_text(self.make_docx())
        self.assertIn('Python Data Science', text)

    def test_resume_keywords_preprocessed(self):
        keywords = resume_keywords(preprocess_text('I am a data scientist working on python projects.'))
        self.assertIn('python', keywords)
        self.assertNotIn('i', keywords)
        self.assertNotIn('am', keywords)

    @override_settings(EMAIL_BACKEND=LOCMEM)
    def test_upload_endpoint_extracts_and_matches(self):
        opp = Opportunity.objects.create(
            title='Python Intern', opportunity_type='Internship',
            description='python scripting', application_link='http://x/p2')
        user = User.objects.create_user('resumer', 'r@r.com', 'secret123')
        profile = StudentProfile.objects.create(user=user, full_name='Resumer')
        client = Client()
        client.force_login(user)

        resp = client.post('/api/profile/resume/', {'resume': self.make_docx('python analyst')},
                           format='multipart')
        self.assertEqual(resp.status_code, 200)
        profile.refresh_from_db()
        self.assertTrue(profile.has_resume())
        self.assertIn('python', profile.resume_text)
        self.assertIn('python', profile.resume_keywords['technical_skills'])
        self.assertEqual(Notification.objects.count(), 1)

    def _reupload_setup(self):
        opp = Opportunity.objects.create(
            title='Python Intern', opportunity_type='Internship',
            description='python scripting', application_link='http://x/rr1')
        user = User.objects.create_user('reuploader', 'r@r.com', 'secret123')
        StudentProfile.objects.create(user=user, full_name='RU')
        client = Client()
        client.force_login(user)
        client.post('/api/profile/resume/', {'resume': self.make_docx('python analyst')}, format='multipart')
        return opp, client

    @override_settings(EMAIL_BACKEND=LOCMEM)
    def test_resume_rerun_does_not_realert_or_unread_old_matches(self):
        """Re-running the resume alerts/emails only NEW matches; an alert the
        student already read stays read and is not emailed again."""
        opp, client = self._reupload_setup()
        note = Notification.objects.get()
        self.assertFalse(note.is_read)
        self.assertEqual(len(mail.outbox), 1)
        client.post(f'/api/notifications/{note.pk}/read/', content_type='application/json')
        sent_at = Notification.objects.get().sent_at

        client.post('/api/profile/resume/', {'resume': self.make_docx('python analyst v2')}, format='multipart')
        note.refresh_from_db()
        self.assertEqual(Notification.objects.count(), 1)
        self.assertTrue(note.is_read)                 # not resurrected as unread
        self.assertEqual(note.sent_at, sent_at)       # not bumped
        self.assertEqual(len(mail.outbox), 1)         # not emailed again

    @override_settings(EMAIL_BACKEND=LOCMEM)
    def test_resume_rerun_alerts_only_the_new_match(self):
        opp, client = self._reupload_setup()
        old = Notification.objects.get()
        client.post(f'/api/notifications/{old.pk}/read/', content_type='application/json')
        new_opp = Opportunity.objects.create(
            title='Python Data Intern', opportunity_type='Internship',
            description='python pandas', application_link='http://x/rr2')

        client.post('/api/profile/resume/', {'resume': self.make_docx('python analyst')}, format='multipart')
        self.assertEqual(Notification.objects.count(), 2)
        self.assertTrue(Notification.objects.get(opportunity=opp).is_read)
        fresh = Notification.objects.get(opportunity=new_opp)
        self.assertFalse(fresh.is_read)
        self.assertEqual(len(mail.outbox), 2)         # one email for the one new match
        self.assertIn('Python Data Intern', mail.outbox[1].body)

    @override_settings(EMAIL_BACKEND=LOCMEM)
    def test_resume_rerun_clears_alerts_that_no_longer_apply(self):
        opp, client = self._reupload_setup()
        self.assertEqual(Notification.objects.count(), 1)
        # A different resume that no longer matches the opportunity -> the old alert goes away.
        client.post('/api/profile/resume/', {'resume': self.make_docx('cooking baking pastry')}, format='multipart')
        self.assertEqual(Notification.objects.count(), 0)

    @override_settings(EMAIL_BACKEND=LOCMEM)
    def test_resume_rerun_clears_alerts_for_expired_opportunities(self):
        opp, client = self._reupload_setup()
        Opportunity.objects.filter(pk=opp.pk).update(status='expired')
        client.post('/api/profile/resume/', {'resume': self.make_docx('python analyst')}, format='multipart')
        self.assertEqual(Notification.objects.count(), 0)

    @override_settings(EMAIL_BACKEND=LOCMEM)
    def test_profile_edit_does_not_clear_alerts(self):
        """Only a resume re-run syncs; ordinary profile edits never delete alerts."""
        opp, client = self._reupload_setup()
        client.put('/api/profile/', {'full_name': 'Renamed', 'skills': 'cooking'}, content_type='application/json')
        self.assertEqual(Notification.objects.count(), 1)

    @override_settings(EMAIL_BACKEND=LOCMEM)
    def test_editing_resume_keywords_triggers_match(self):
        opp = Opportunity.objects.create(
            title='React Frontend Intern', opportunity_type='Internship',
            description='build react components', application_link='http://x/r1')
        user = User.objects.create_user('taggy', 't@r.com', 'secret123')
        StudentProfile.objects.create(user=user, full_name='Taggy')
        client = Client()
        client.force_login(user)

        resp = client.put('/api/profile/', {'resume_keywords': ['react', 'frontend']},
                          content_type='application/json')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Notification.objects.count(), 1)

    def test_upload_rejects_bad_extension(self):
        user = User.objects.create_user('bad', 'bad@r.com', 'secret123')
        StudentProfile.objects.create(user=user)
        client = Client()
        client.force_login(user)
        bad = SimpleUploadedFile('resume.txt', b'not a resume', content_type='text/plain')
        resp = client.post('/api/profile/resume/', {'resume': bad}, format='multipart')
        self.assertEqual(resp.status_code, 400)


class PortalTests(TestCase):
    def test_register_login_me_flow(self):
        client = Client()
        resp = client.post('/api/register/', {'username': 'alice', 'email': 'a@b.com', 'password': 'secret123'},
                           content_type='application/json')
        self.assertEqual(resp.status_code, 201)
        resp = client.post('/api/login/', {'username': 'alice', 'password': 'secret123'},
                           content_type='application/json')
        self.assertEqual(resp.status_code, 200)
        resp = client.get('/api/me/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['username'], 'alice')
        self.assertEqual(resp.data['profile']['full_name'], 'alice')
        # Logged out afterwards.
        client.post('/api/logout/', content_type='application/json')
        resp = client.get('/api/me/')
        self.assertEqual(resp.status_code, 403)

    def test_profile_update_triggers_match(self):
        opp = Opportunity.objects.create(
            title='Python Intern', opportunity_type='Internship',
            description='python scripting', application_link='http://x/p1')
        user = User.objects.create_user('bob', 'b@b.com', 'secret123')
        StudentProfile.objects.create(user=user, full_name='Bob')
        client = Client()
        client.force_login(user)
        with override_settings(EMAIL_BACKEND=LOCMEM):
            resp = client.put('/api/profile/',
                              {'skills': 'python, data', 'preferred_opportunity_types': 'Internship'},
                              content_type='application/json')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Notification.objects.count(), 1)
        # Invalid preference values are rejected.
        resp = client.put('/api/profile/', {'skills': 'x'}, content_type='application/json')
        self.assertEqual(resp.status_code, 200)

    def test_profile_updates_email(self):
        user = User.objects.create_user('emailer', 'old@example.com', 'secret123')
        StudentProfile.objects.create(user=user)
        client = Client()
        client.force_login(user)
        resp = client.put('/api/profile/', {'email': 'new@example.com'}, content_type='application/json')
        self.assertEqual(resp.status_code, 200)
        user.refresh_from_db()
        self.assertEqual(user.email, 'new@example.com')
        self.assertEqual(resp.data['email'], 'new@example.com')

    def test_mark_all_notifications_read(self):
        user = User.objects.create_user('reader', 'r@r.com', 'secret123')
        profile = StudentProfile.objects.create(user=user)
        opp = Opportunity.objects.create(title='T', opportunity_type='Internship',
                                         description='d', application_link='http://x/r1')
        other = Opportunity.objects.create(title='U', opportunity_type='Internship',
                                           description='d', application_link='http://x/r2')
        n1 = Notification.objects.create(student=profile, opportunity=opp, is_read=False)
        n2 = Notification.objects.create(student=profile, opportunity=other, is_read=True)
        client = Client()
        client.force_login(user)
        resp = client.post('/api/notifications/read-all/', content_type='application/json')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['updated'], 1)
        n1.refresh_from_db()
        n2.refresh_from_db()
        self.assertTrue(n1.is_read)
        self.assertTrue(n2.is_read)
        # Idempotent: nothing left unread, so the next call updates nothing.
        resp = client.post('/api/notifications/read-all/', content_type='application/json')
        self.assertEqual(resp.data['updated'], 0)

    def test_mark_all_notifications_read_requires_auth(self):
        client = Client()
        resp = client.post('/api/notifications/read-all/', content_type='application/json')
        self.assertEqual(resp.status_code, 403)


class IngestEndpointTests(TestCase):
    def test_ingest_endpoint_saves_and_reports(self):
        client = Client()
        resp = client.post('/api/ingest/', {
            'source': 'test',
            'items': [
                {'title': 'X Intern', 'opportunity_type': 'Internship', 'application_link': 'http://x/1'},
            ],
        }, content_type='application/json')
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data['records_saved'], 1)
        self.assertEqual(BotRun.objects.count(), 1)

    def test_ingest_endpoint_rejects_empty(self):
        client = Client()
        resp = client.post('/api/ingest/', {'source': 'test', 'items': []}, content_type='application/json')
        self.assertEqual(resp.status_code, 400)


class AdminApiTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('staff', is_staff=True)
        self.regular = User.objects.create_user('regular')

    def test_non_staff_forbidden(self):
        client = Client()
        client.force_login(self.regular)
        self.assertEqual(client.get('/api/admin/stats/').status_code, 403)
        self.assertEqual(client.get('/api/admin/bot-runs/').status_code, 403)
        self.assertEqual(client.get('/api/admin/users/').status_code, 403)
        self.assertEqual(client.get('/api/admin/notifications/').status_code, 403)

    def test_stats_and_bot_runs_round_trip(self):
        Opportunity.objects.create(title='T', opportunity_type='Internship',
                                   description='d', application_link='http://x/a', source='indeed')
        BotRun.objects.create(source='indeed', records_found=2, records_saved=1, status='success')
        client = Client()
        client.force_login(self.staff)
        stats = client.get('/api/admin/stats/')
        self.assertEqual(stats.status_code, 200)
        self.assertEqual(stats.data['opportunities_total'], 1)
        self.assertEqual(stats.data['opportunities_by_source']['indeed'], 1)
        runs = client.get('/api/admin/bot-runs/')
        self.assertEqual(runs.data[0]['source'], 'indeed')

    def test_opportunity_review_patch(self):
        opp = Opportunity.objects.create(title='T', opportunity_type='Internship',
                                         description='d', application_link='http://x/b', source='linkedin')
        client = Client()
        client.force_login(self.staff)
        resp = client.patch(f'/api/admin/opportunities/{opp.pk}/',
                            {'is_active': False}, content_type='application/json')
        self.assertEqual(resp.status_code, 200)
        opp.refresh_from_db()
        self.assertFalse(opp.is_active)

    def test_opportunity_list_filters_by_type(self):
        """The SPA sends `type`; it must map to the `opportunity_type` field."""
        opp = Opportunity.objects.create(title='T', opportunity_type='Internship',
                                         description='d', application_link='http://x/b1', source='linkedin')
        client = Client()
        client.force_login(self.staff)
        resp = client.get('/api/admin/opportunities/?type=Internship')
        self.assertEqual(resp.status_code, 200)
        self.assertIn(opp.pk, {o['id'] for o in resp.data})
        resp = client.get('/api/admin/opportunities/?type=Scholarship')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data, [])

    def test_users_list_and_toggle(self):
        client = Client()
        client.force_login(self.staff)
        resp = client.get('/api/admin/users/')
        self.assertEqual(resp.status_code, 200)
        self.assertIn('regular', {u['username'] for u in resp.data})
        resp = client.patch(f'/api/admin/users/{self.regular.pk}/',
                            {'is_active': False}, content_type='application/json')
        self.assertEqual(resp.status_code, 200)
        self.regular.refresh_from_db()
        self.assertFalse(self.regular.is_active)

    def test_user_email_patch(self):
        client = Client()
        client.force_login(self.staff)
        resp = client.patch(f'/api/admin/users/{self.regular.pk}/',
                            {'email': 'priya@real.com'}, content_type='application/json')
        self.assertEqual(resp.status_code, 200)
        self.regular.refresh_from_db()
        self.assertEqual(self.regular.email, 'priya@real.com')

    def test_superuser_email_locked(self):
        admin = User.objects.create_user('boss', is_staff=True, is_superuser=True)
        client = Client()
        client.force_login(self.staff)
        resp = client.patch(f'/api/admin/users/{admin.pk}/',
                            {'email': 'hacked@example.com'}, content_type='application/json')
        self.assertEqual(resp.status_code, 400)
        admin.refresh_from_db()
        self.assertEqual(admin.email, '')

    def test_notifications_list_and_filter(self):
        profile = StudentProfile.objects.create(user=self.regular, skills='python')
        opp = Opportunity.objects.create(title='Python Intern', opportunity_type='Internship',
                                         description='needs python', application_link='http://x/c')
        other = Opportunity.objects.create(title='Data Science', opportunity_type='Internship',
                                           description='needs python', application_link='http://x/d')
        sent = Notification.objects.create(student=profile, opportunity=opp,
                                           channel='both', email_sent=True)
        unsent = Notification.objects.create(student=profile, opportunity=other,
                                             channel='both', email_sent=False)
        client = Client()
        client.force_login(self.staff)

        all_rows = client.get('/api/admin/notifications/')
        self.assertEqual(all_rows.status_code, 200)
        by_id = {r['id']: r for r in all_rows.data}
        self.assertEqual(by_id[sent.pk]['student_email'], '')
        self.assertEqual(by_id[unsent.pk]['email_sent'], False)

        unsent_rows = client.get('/api/admin/notifications/?email_sent=0')
        self.assertEqual([r['id'] for r in unsent_rows.data], [unsent.pk])
        sent_rows = client.get('/api/admin/notifications/?email_sent=1')
        self.assertEqual([r['id'] for r in sent_rows.data], [sent.pk])

    @mock.patch('api.views_admin.email_service.send_test_email', return_value='EmailBackend')
    def test_settings_round_trip_and_test_email(self, mock_send):
        client = Client()
        client.force_login(self.staff)
        resp = client.put('/api/admin/settings/', {
            'enabled': True, 'host': 'smtp.gmail.com', 'port': 587, 'use_tls': True,
            'username': 'me@gmail.com', 'password': 'pw', 'from_email': 'me@gmail.com',
        }, content_type='application/json')
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data['has_password'])
        self.assertEqual(resp.data['password'], '')  # never echoed back
        test = client.post('/api/admin/settings/test-email/', {'to': 'x@y.com'},
                           content_type='application/json')
        self.assertEqual(test.status_code, 200)
        self.assertEqual(test.data['backend'], 'EmailBackend')
        mock_send.assert_called_once_with('x@y.com')


class EmailSettingsTests(TestCase):
    def test_load_none_when_missing(self):
        self.assertIsNone(EmailSettings.load())

    def test_connection_uses_smtp_when_enabled(self):
        EmailSettings.objects.create(enabled=True, host='smtp.gmail.com', port=587,
                                     use_tls=True, username='me@gmail.com', password='pw')
        conn = email_service.get_email_connection()
        self.assertTrue(conn.__class__.__module__.endswith('smtp'))

    def test_connection_falls_back_when_not_enabled(self):
        with override_settings(EMAIL_BACKEND=LOCMEM):
            conn = email_service.get_email_connection()
        self.assertTrue(conn.__class__.__module__.endswith('locmem'))

    def test_notification_email_via_configured_backend(self):
        student = User.objects.create_user('s1', email='s1@example.com')
        profile = StudentProfile.objects.create(user=student, skills='python')
        opp = Opportunity.objects.create(title='Python Intern', opportunity_type='Internship',
                                         description='needs python', application_link='http://x/c')
        with override_settings(EMAIL_BACKEND=LOCMEM):
            match_new_opportunity(opp)
        note = Notification.objects.get(student=profile, opportunity=opp)
        self.assertTrue(note.email_sent)
        self.assertEqual(len(mail.outbox), 1)


class RunBotsCommandTests(TestCase):
    @mock.patch('api.management.commands.run_bots.subprocess.run')
    @mock.patch('api.management.commands.run_bots.subprocess.Popen')
    @mock.patch('api.management.commands.run_bots.requests.get')
    def test_runs_all_suites_then_housekeeping(self, mock_get, mock_popen, mock_run):
        from io import StringIO
        mock_get.return_value.status_code = 200  # API already reachable
        mock_run.return_value.returncode = 0
        call_command('run_bots', stdout=StringIO(), stderr=StringIO())
        scripts = [next(a for a in c.args[0] if str(a).endswith('.robot')) for c in mock_run.call_args_list]
        self.assertEqual(len(scripts), 7)  # 6 sources + housekeeping
        self.assertTrue(str(scripts[0]).endswith('internshala_internships.robot'))
        self.assertTrue(str(scripts[-1]).endswith('housekeeping.robot'))
        mock_popen.assert_not_called()

    @mock.patch('api.management.commands.run_bots.time.sleep')
    @mock.patch('api.management.commands.run_bots.subprocess.run')
    @mock.patch('api.management.commands.run_bots.subprocess.Popen')
    @mock.patch('api.management.commands.run_bots.requests.get')
    def test_bootstraps_server_when_api_down(self, mock_get, mock_popen, mock_run, mock_sleep):
        from io import StringIO
        mock_get.side_effect = [RequestException('down'), mock.Mock(status_code=200)]
        mock_popen.return_value = mock.Mock()
        mock_run.return_value.returncode = 0
        call_command('run_bots', stdout=StringIO(), stderr=StringIO())
        mock_popen.assert_called_once()
        mock_popen.return_value.terminate.assert_called_once()


class ResumeInsightsTests(TestCase):
    SAMPLE = """\
Priya Sharma
Data analyst with Python and SQL experience.

SUMMARY
Data analyst skilled in python, sql, machine learning and data visualization.

TECHNICAL SKILLS
Python, SQL, Pandas, Machine Learning, Tableau

PROJECTS
Built a sales dashboard with Tableau. Analysed customer churn using pandas and machine learning models.

EXPERIENCE
Worked as a data analyst at a startup. Built dashboards and improved revenue analysis.

EDUCATION
B.Tech Computer Science, 2025
"""

    def test_section_detection(self):
        sections = split_sections(self.SAMPLE)
        self.assertIsNotNone(sections)
        for name in ('summary', 'skills', 'projects', 'experience', 'education'):
            self.assertIn(name, sections)
        self.assertNotIn('b.tech', sections['summary'].lower())

    def test_skill_classification(self):
        technical, soft = extract_skills(self.SAMPLE)
        for skill in ('python', 'sql', 'tableau', 'machine learning'):
            self.assertIn(skill, technical)
        self.assertNotIn('dashboard', technical)
        _, soft = extract_skills('Great communication and leadership skills.')
        self.assertIn('communication', soft)
        self.assertIn('leadership', soft)

    def test_structured_output(self):
        result = extract_resume_keywords(self.SAMPLE)
        self.assertEqual(sorted(result),
                         ['experience_keywords', 'projects_keywords', 'soft_skills',
                          'summary_keywords', 'technical_skills'])
        self.assertIn('python', result['technical_skills'])
        self.assertIn('churn', result['projects_keywords'])
        self.assertIn('analyst', result['experience_keywords'])

    def test_fallback_when_no_sections(self):
        result = extract_resume_keywords('python analyst with no headers anywhere')
        self.assertIn('python', result['technical_skills'])
        self.assertTrue(result['summary_keywords'])

    @override_settings(EMAIL_BACKEND=LOCMEM)
    def test_structured_dict_drives_matching(self):
        student = User.objects.create_user('struct', 's@e.com')
        profile = StudentProfile.objects.create(
            user=student,
            preferred_opportunity_types='Internship',
            resume_keywords={
                'technical_skills': ['python'],
                'soft_skills': [],
                'summary_keywords': ['analyst'],
                'projects_keywords': [],
                'experience_keywords': [],
            },
        )
        opp = Opportunity.objects.create(
            title='Python Analyst Intern', opportunity_type='Internship',
            description='python analyst work', application_link='http://x/struct1')
        match_new_opportunity(opp)
        self.assertEqual(
            Notification.objects.filter(student=profile, opportunity=opp).count(), 1)


class ResumePickTests(TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def _make(self, name, mtime):
        path = os.path.join(self.dir, name)
        Path(path).write_text('x')
        os.utime(path, (mtime, mtime))
        return path

    def test_prefers_resume_named_over_newer_certificate(self):
        self._make('Certificate Of Completion.pdf', 300.0)
        resume = self._make('My Resume.pdf', 100.0)
        path, _ = newest_resume_in([self.dir])
        self.assertEqual(path, resume)

    def test_drops_certificates_then_takes_newest_other_file(self):
        self._make('Coursera Machine Learning Certificate.pdf', 300.0)
        notes = self._make('Interview Notes.pdf', 200.0)
        path, _ = newest_resume_in([self.dir])
        self.assertEqual(path, notes)

    def test_falls_back_to_newest_when_only_certificates(self):
        cert = self._make('Coursera Certificate.pdf', 300.0)
        path, _ = newest_resume_in([self.dir])
        self.assertEqual(path, cert)

    def test_detects_cv_token_in_filename(self):
        resume = self._make('Priya_CV_2025.pdf', 100.0)
        self._make('Invoice.pdf', 300.0)
        path, _ = newest_resume_in([self.dir])
        self.assertEqual(path, resume)

    def test_returns_none_for_empty_folder(self):
        path, modified = newest_resume_in([self.dir])
        self.assertIsNone(path)
        self.assertIsNone(modified)
