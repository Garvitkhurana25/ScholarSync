"""Profile details extracted from the resume + the fetch-bot config fix."""
import json
import shutil
import tempfile
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from api.models import StudentProfile
from api.services import resume_source
from api.services.resume import apply_contact_details, extract_contact_details

SAMPLE = """Academic Details

o Master in Computer Application (MCA)
GLS University, Ahmedabad;
CGPA: 75.9
(PASSOUT YEAR - 2027)

o Bachelor in Computer Application
(BCA)
GLS University, Ahmedabad;
(PASSOUT YEAR - 2025)

o HSC (12th)
Alpha Sen. Sec. School, Shamgarh;
(PASSOUT YEAR - 2022)

Technical Skills
Python, Django

Garvit Khurana
+91 8518088143 | garvit@example.com | Ahmedabad, India | linkedin.com/in/garvit-khurana-42 |
github.com/Garvitkhurana25
"""

MEDIA = tempfile.mkdtemp(prefix='ss_media_')


class ExtractionTests(TestCase):
    def test_contact_and_education_details(self):
        d = extract_contact_details(SAMPLE)
        self.assertEqual(d['full_name'], 'Garvit Khurana')
        self.assertEqual(d['email'], 'garvit@example.com')
        self.assertEqual(d['phone'], '+91 8518088143')
        self.assertEqual(d['location'], 'Ahmedabad, India')
        self.assertEqual(d['linkedin'], 'https://www.linkedin.com/in/garvit-khurana-42')
        self.assertEqual(d['github'], 'https://github.com/Garvitkhurana25')
        self.assertEqual((d['course'], d['institution'], d['graduation_year']), ('MCA', 'GLS University', '2027'))

    def test_uses_pdf_link_targets(self):
        d = extract_contact_details('Some Person\nno contact line', ['mailto:me@x.org', 'https://github.com/me/repo'])
        self.assertEqual(d['email'], 'me@x.org')
        self.assertNotIn('github', d)   # a repo link is not a profile link

    def test_nothing_is_invented_for_empty_text(self):
        self.assertEqual(extract_contact_details(''), {})
        self.assertNotIn('phone', extract_contact_details('CGPA 75.9\nPercent 81.66\nYear 2022'))


class ApplyTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('guru', '', 'pw-12345678')
        self.profile = StudentProfile.objects.create(user=self.user, full_name='guru')

    def test_fills_blanks_including_default_name_and_email(self):
        changed = apply_contact_details(self.profile, extract_contact_details(SAMPLE))
        self.profile.refresh_from_db()
        self.user.refresh_from_db()
        self.assertEqual(self.profile.full_name, 'Garvit Khurana')
        self.assertEqual(self.profile.phone, '+91 8518088143')
        self.assertEqual(self.user.email, 'garvit@example.com')
        self.assertIn('email', changed)

    def test_keeps_values_the_student_typed_unless_overwrite(self):
        self.profile.full_name = 'G. Khurana'
        self.profile.phone = '1111111111'
        self.profile.save()
        details = extract_contact_details(SAMPLE)
        apply_contact_details(self.profile, details)
        self.assertEqual((self.profile.full_name, self.profile.phone), ('G. Khurana', '1111111111'))
        apply_contact_details(self.profile, details, overwrite=True)
        self.assertEqual(self.profile.full_name, 'Garvit Khurana')


@override_settings(MEDIA_ROOT=MEDIA)
class EndpointTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def test_autofill_endpoint_reads_the_stored_resume(self):
        from docx import Document
        import io
        doc = Document()
        for line in SAMPLE.splitlines():
            doc.add_paragraph(line)
        buf = io.BytesIO()
        doc.save(buf)
        user = User.objects.create_user('guru', '', 'pw-12345678')
        profile = StudentProfile.objects.create(user=user, full_name='guru')
        profile.resume.save('r.docx', SimpleUploadedFile('r.docx', buf.getvalue()), save=True)
        client = Client()
        client.force_login(user)
        res = client.post('/api/profile/resume/autofill/', data=json.dumps({}), content_type='application/json')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['phone'], '+91 8518088143')
        self.assertEqual(data['institution'], 'GLS University')
        self.assertEqual(data['email'], 'garvit@example.com')
        self.assertIn('full_name', data['autofilled'])

    def test_autofill_needs_a_resume(self):
        user = User.objects.create_user('x', 'x@x.com', 'pw-12345678')
        StudentProfile.objects.create(user=user)
        client = Client()
        client.force_login(user)
        res = client.post('/api/profile/resume/autofill/', data='{}', content_type='application/json')
        self.assertEqual(res.status_code, 400)


class BotConfigTests(TestCase):
    def test_config_includes_csrf_token_for_the_robot_suite(self):
        user = User.objects.create_user('b', 'b@x.com', 'pw-12345678')
        profile = StudentProfile.objects.create(user=user)
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        original = resume_source.BOT_CONFIG_PATH
        resume_source.BOT_CONFIG_PATH = resume_source.Path(tmp) / 'cfg.json'
        self.addCleanup(setattr, resume_source, 'BOT_CONFIG_PATH', original)
        config = resume_source.write_bot_config(profile, 'sess', 'csrf123')
        self.assertEqual((config['session_key'], config['csrf_token']), ('sess', 'csrf123'))
        self.assertEqual(json.loads(resume_source.BOT_CONFIG_PATH.read_text())['csrf_token'], 'csrf123')


class BackgroundMatchingTests(TestCase):
    """A resume upload must not wait for hundreds of alert emails."""

    def setUp(self):
        self.user = User.objects.create_user('m', 'm@x.com', 'pw-12345678')
        self.profile = StudentProfile.objects.create(user=self.user)

    @override_settings(MATCH_ASYNC=True)
    def test_runs_in_a_worker_thread_and_does_not_start_twice(self):
        import threading
        from api.services import matching
        release, started, calls = threading.Event(), threading.Event(), []

        def slow_match(profile, force=False, sync=False):
            calls.append(force)
            started.set()
            release.wait(5)

        with mock.patch.object(matching, 'match_student', slow_match), \
                mock.patch.object(matching, 'StudentProfile') as model:
            model.objects.get.return_value = self.profile
            thread = matching.match_student_background(self.profile, force=True)
            self.assertTrue(started.wait(5))
            self.assertTrue(thread.is_alive())                      # the caller already got control back
            self.assertIsNone(matching.match_student_background(self.profile, force=True))   # no duplicate run
            release.set()
            thread.join(5)
        self.assertEqual(calls, [True])
        self.assertNotIn(self.profile.pk, matching._running)

    @override_settings(MATCH_ASYNC=False)
    def test_runs_inline_when_async_is_off(self):
        from api.services import matching
        with mock.patch.object(matching, 'match_student') as m:
            self.assertIsNone(matching.match_student_background(self.profile, force=True))
        m.assert_called_once_with(self.profile, force=True, sync=False)


class ResumeBotViewTests(TestCase):
    """The fetch button must not report failure when the upload went through."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        with open(f'{self.folder}/Resume.pdf', 'wb') as fh:
            fh.write(b'%PDF-1.4')
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)
        self.user = User.objects.create_user('b', 'b@x.com', 'pw-12345678')
        self.profile = StudentProfile.objects.create(user=self.user, resume_folder=self.folder)
        self.client = Client()
        self.client.force_login(self.user)

    def run_bot(self, returncode, uploads):
        def fake_run(cmd, timeout=None):
            if uploads:   # what the SPA's upload endpoint does while the robot is running
                StudentProfile.objects.filter(pk=self.profile.pk).update(resume_processed_at=timezone.now())
            return mock.Mock(returncode=returncode)

        with mock.patch('api.views_portal.subprocess.run', side_effect=fake_run), \
                mock.patch.object(resume_source, 'BOT_CONFIG_PATH', resume_source.Path(self.cfg) / 'c.json'):
            return self.client.post('/api/profile/resume/run-bot/')

    def test_nonzero_exit_after_a_completed_upload_is_success(self):
        res = self.run_bot(returncode=1, uploads=True)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json()['success'])

    def test_nonzero_exit_without_an_upload_is_still_a_failure(self):
        res = self.run_bot(returncode=1, uploads=False)
        self.assertEqual(res.status_code, 400)
        self.assertIn('resume bot failed', res.json()['error'])

    def test_clean_exit_is_success(self):
        self.assertEqual(self.run_bot(returncode=0, uploads=True).status_code, 200)


class SectionHeaderTests(TestCase):
    TEXT = ("Academic Details\no Master in Computer Application (MCA)\nGLS University\nCGPA: 75.9\n\n"
            "Technical Skills\nPython, Django\n\nExperience\nSanket Wellness Internship [March 2026]\n"
            "Developed the Wellness-X platform with Django.\n\n"
            "Profile Summary\nFinal-year MCA student skilled in Python and Django. Looking for a backend role.\n\n"
            "Academic Projects\nPROJECT NAME: LEXLINK\nTools: Flutter\n")

    def test_profile_summary_and_academic_details_are_headers(self):
        from api.services.resume import split_sections
        s = split_sections(self.TEXT)
        self.assertIn('Final-year MCA student', s['summary'])
        self.assertNotIn('Final-year', s['experience'])        # no longer bleeds into experience
        self.assertIn('GLS University', s['education'])
        self.assertNotIn('CGPA', s['summary'])

    def test_composed_answers_do_not_contain_grades_or_cut_off_text(self):
        from api.models import Opportunity
        from api.services.answers import generate_answers
        user = User.objects.create_user('ans', 'a@x.com', 'pw-12345678')
        profile = StudentProfile.objects.create(user=user, full_name='Asha', skills='python')
        with mock.patch('api.services.answers._sections') as sections:
            from api.services.resume import split_sections
            sections.return_value = split_sections(self.TEXT)
            opp = Opportunity.objects.create(title='Python Intern', opportunity_type='Internship',
                                             description='python', application_link='http://x/ans')
            answers = generate_answers(profile, opp)
        self.assertIn('Final-year MCA student skilled in Python and Django.', answers['cover_letter'])
        self.assertNotIn('CGPA', ' '.join(answers.values()))
        self.assertNotIn('Profile Summary', answers['previous_experience'])
