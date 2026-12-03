"""Admin export (Excel / PDF): permissions, content, minimisation and safety."""
import io

from django.contrib.auth.models import User
from django.test import Client, TestCase
from openpyxl import load_workbook
from pypdf import PdfReader

from api.models import (
    ApplicationField, BotRun, EmailSettings, InternshipApplication, Notification, Opportunity, StudentProfile,
)

# Values that must NEVER appear in an export.
SECRETS = ['secret.student@pii.example', '+91 99999 11111', 'SECRETRESUMETEXT', 'SECRETANSWER',
           'smtp-password-123', 'TOKENHASH0123456789', 'FIELDVALUEXYZ', 'LONGDESCRIPTIONXYZ',
           'https://github.com/secret-student']


class ExportTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('boss', 'boss@example.com', 'pw-12345678', is_staff=True)
        self.user = User.objects.create_user('asha', SECRETS[0], 'pw-12345678')
        self.profile = StudentProfile.objects.create(
            user=self.user, full_name='Asha Secret', phone=SECRETS[1], resume_text=SECRETS[2],
            application_answers={'why_hire': SECRETS[3]}, github=SECRETS[8])
        EmailSettings.objects.create(enabled=True, username='mailer', password=SECRETS[4])
        self.opp = Opportunity.objects.create(
            title='Python Intern', opportunity_type='Internship', description=SECRETS[7], source='demo',
            application_link='https://example.com/apply/1')
        self.evil = Opportunity.objects.create(
            title='=HYPERLINK("http://evil.example","click")', opportunity_type='Internship',
            description='x', source='demo', application_link='https://example.com/apply/2')
        Notification.objects.create(student=self.profile, opportunity=self.opp)
        BotRun.objects.create(source='indeed', records_found=10, records_saved=4, duplicates_skipped=6, status='success')
        app = InternshipApplication.objects.create(
            student=self.profile, internship=self.opp, application_url=self.opp.application_link,
            status='submitted', match_score=72, bot_token_hash=SECRETS[5], confirmation_message='Thank you!',
            website='acme_careers')
        ApplicationField.objects.create(application=app, key='email', label='Email', value=SECRETS[6], user_value=SECRETS[6])
        self.client = Client()
        self.client.force_login(self.staff)

    def get(self, **params):
        return self.client.get('/api/admin/export/', params)

    def workbook(self, **params):
        res = self.get(fmt='xlsx', **params)
        self.assertEqual(res.status_code, 200)
        return load_workbook(io.BytesIO(res.content))

    def all_cells(self, wb):
        return [str(c.value) for ws in wb for row in ws.iter_rows() for c in row if c.value is not None]

    # -- access -------------------------------------------------------------------
    def test_only_staff_can_export(self):
        self.assertEqual(Client().get('/api/admin/export/?fmt=xlsx').status_code, 403)
        student = Client()
        student.force_login(self.user)
        self.assertEqual(student.get('/api/admin/export/?fmt=xlsx').status_code, 403)
        self.assertEqual(student.get('/api/admin/export/?options=1').status_code, 403)

    def test_options_list_formats_and_sections(self):
        data = self.client.get('/api/admin/export/?options=1').json()
        self.assertEqual([f['id'] for f in data['formats']], ['xlsx', 'pdf'])
        self.assertEqual([s['id'] for s in data['sections']],
                         ['summary', 'opportunities', 'bot_runs', 'applications', 'users'])

    # -- Excel ----------------------------------------------------------------------
    def test_excel_has_one_sheet_per_section_with_headers_and_data(self):
        res = self.get(fmt='xlsx')
        self.assertEqual(res['Content-Type'], 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        self.assertRegex(res['Content-Disposition'], r'attachment; filename="scholarsync_export_\d{8}_\d{4}\.xlsx"')
        wb = load_workbook(io.BytesIO(res.content))
        self.assertEqual(wb.sheetnames, ['Summary', 'Opportunities', 'Bot Runs', 'Applications', 'Users'])
        opp = wb['Opportunities']
        self.assertEqual([c.value for c in opp[1]],
                         ['ID', 'Title', 'Type', 'Source', 'Status', 'Active', 'Deadline', 'Collected on', 'Application link'])
        self.assertIn('Python Intern', [r[1].value for r in opp.iter_rows(min_row=2)])
        runs = wb['Bot Runs']
        self.assertEqual([c.value for c in runs[2]][1:7], ['indeed', 'success', 10, 4, 6, 0])
        summary = dict((r[0].value, r[1].value) for r in wb['Summary'].iter_rows(min_row=2))
        self.assertEqual(summary['Opportunities - total'], 2)
        self.assertEqual(summary['Applications - submitted'], 1)

    def test_applications_are_anonymised(self):
        sheet = self.workbook(sections='applications')['Applications']
        row = [c.value for c in sheet[2]]
        self.assertEqual(row[1], f'Student #{self.profile.pk}')
        self.assertEqual((row[2], row[4], row[5], row[9]), ('Python Intern', 'submitted', 72, 'Thank you!'))
        self.assertNotIn('Student', [c.value for c in sheet[1]][2:])        # no name column

    def test_users_sheet_has_no_contact_details(self):
        sheet = self.workbook(sections='users')['Users']
        headers = [c.value for c in sheet[1]]
        self.assertEqual(headers, ['ID', 'Username', 'Role', 'Active', 'Joined', 'Last login',
                                   'Resume uploaded', 'Applications', 'Alerts'])
        rows = {r[1].value: [c.value for c in r] for r in sheet.iter_rows(min_row=2)}
        self.assertEqual(rows['boss'][2], 'Staff')
        self.assertEqual((rows['asha'][2], rows['asha'][7], rows['asha'][8]), ('Student', 1, 1))

    def test_spreadsheet_formula_injection_is_neutralised(self):
        sheet = self.workbook(sections='opportunities')['Opportunities']
        titles = [r[1] for r in sheet.iter_rows(min_row=2)]
        evil = next(c for c in titles if 'HYPERLINK' in str(c.value))
        self.assertTrue(str(evil.value).startswith("'="))
        self.assertNotEqual(evil.data_type, 'f')

    # -- PDF -------------------------------------------------------------------------
    def test_pdf_is_a_real_pdf_with_the_data(self):
        res = self.get(fmt='pdf')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'application/pdf')
        self.assertTrue(res.content.startswith(b'%PDF'))
        self.assertRegex(res['Content-Disposition'], r'filename="scholarsync_export_\d{8}_\d{4}\.pdf"')
        text = '\n'.join(p.extract_text() for p in PdfReader(io.BytesIO(res.content)).pages)
        for expected in ('ScholarSync - Data Export', 'Summary', 'Opportunities', 'Bot Runs', 'Applications',
                         'Users', 'Python Intern', 'indeed', f'Student #{self.profile.pk}', 'boss'):
            self.assertIn(expected, text)

    # -- minimisation -------------------------------------------------------------------
    def test_secrets_and_personal_data_never_appear_in_either_format(self):
        xlsx_text = '\n'.join(self.all_cells(self.workbook()))
        pdf_text = '\n'.join(p.extract_text() for p in PdfReader(io.BytesIO(self.get(fmt='pdf').content)).pages)
        for secret in SECRETS + ['Asha Secret', 'mailer']:
            self.assertNotIn(secret, xlsx_text, secret)
            self.assertNotIn(secret, pdf_text, secret)

    # -- choices -------------------------------------------------------------------------
    def test_only_the_chosen_sections_are_exported(self):
        wb = self.workbook(sections='opportunities,bot_runs')
        self.assertEqual(wb.sheetnames, ['Opportunities', 'Bot Runs'])

    def test_invalid_requests_are_rejected(self):
        self.assertEqual(self.get().status_code, 400)                           # no format
        self.assertEqual(self.get(fmt='csv').status_code, 400)               # unsupported format
        res = self.get(fmt='xlsx', sections='opportunities,passwords')       # unknown section
        self.assertEqual(res.status_code, 400)
        self.assertIn('passwords', res.json()['error'])

    def test_empty_database_sections_still_export(self):
        Opportunity.objects.all().delete()
        BotRun.objects.all().delete()
        wb = self.workbook(sections='opportunities,bot_runs')
        self.assertEqual(wb['Opportunities'].max_row, 1)                        # header only
        self.assertEqual(self.get(fmt='pdf', sections='opportunities,bot_runs').status_code, 200)
