"""Profile details extracted from the resume + the fetch-bot config fix."""
import json
import shutil
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings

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
