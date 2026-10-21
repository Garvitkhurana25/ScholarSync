"""Unit tests for field mapping and page guards (no browser needed)."""
import unittest

from rpa_bots.application.field_mapper import (
    AUTO_FILL_THRESHOLD, FieldDescriptor, map_field, normalize,
)
from rpa_bots.application.page_guard import same_site, verify_page

CANDIDATE = {
    'name': 'Garvit Khurana', 'first_name': 'Garvit', 'last_name': 'Khurana',
    'email': 'student@example.com', 'phone': '9876543210', 'location': 'Ahmedabad',
    'university': 'GLS University', 'degree': 'MCA', 'graduation_year': '2026',
    'skills': ['Python', 'Django', 'React'],
    'github': 'https://github.com/x', 'linkedin': 'https://linkedin.com/in/x', 'portfolio': '',
}


def field(**kw):
    kw.setdefault('tag', 'input')
    kw.setdefault('input_type', 'text')
    return FieldDescriptor(**kw)


class NormalizeTests(unittest.TestCase):
    def test_normalizes_naming_styles(self):
        self.assertEqual(normalize('candidateEmail'), 'candidate email')
        self.assertEqual(normalize('your_email'), 'your email')
        self.assertEqual(normalize('Email-ID'), 'email id')


class EmailPhoneAliasTests(unittest.TestCase):
    def test_email_aliases_map_to_candidate_email(self):
        for name in ('email', 'candidate_email', 'emailAddress', 'your_email', 'email-id'):
            m = map_field(field(name=name), CANDIDATE)
            self.assertEqual(m.mapped_to, 'candidate.email', name)
            self.assertTrue(m.auto_fill, name)
            self.assertEqual(m.value, 'student@example.com')
            self.assertGreaterEqual(m.confidence, AUTO_FILL_THRESHOLD)

    def test_phone_aliases_map_to_candidate_phone(self):
        for name in ('phone', 'mobile', 'contact_number', 'phone_number'):
            m = map_field(field(name=name), CANDIDATE)
            self.assertEqual(m.mapped_to, 'candidate.phone', name)
            self.assertEqual(m.value, '9876543210')

    def test_input_type_alone_identifies_email_and_phone(self):
        self.assertEqual(map_field(field(input_type='email', name='x1'), CANDIDATE).mapped_to, 'candidate.email')
        self.assertEqual(map_field(field(input_type='tel', name='x2'), CANDIDATE).mapped_to, 'candidate.phone')

    def test_label_placeholder_and_aria_are_used(self):
        self.assertEqual(map_field(field(label='GitHub profile', input_type='url'), CANDIDATE).mapped_to,
                         'candidate.github')
        self.assertEqual(map_field(field(placeholder='Your LinkedIn URL'), CANDIDATE).mapped_to,
                         'candidate.linkedin')
        self.assertEqual(map_field(field(aria_label='University / College'), CANDIDATE).mapped_to,
                         'candidate.university')

    def test_conflicting_signals_lower_confidence_and_force_review(self):
        m = map_field(field(label='Phone', placeholder='Enter your email'), CANDIDATE)
        self.assertLess(m.confidence, AUTO_FILL_THRESHOLD)
        self.assertTrue(m.requires_review)
        self.assertFalse(m.auto_fill)


class NamesAndProfileTests(unittest.TestCase):
    def test_person_name_variants(self):
        self.assertEqual(map_field(field(label='Full Name'), CANDIDATE).value, 'Garvit Khurana')
        self.assertEqual(map_field(field(name='first_name'), CANDIDATE).value, 'Garvit')
        self.assertEqual(map_field(field(name='lastName'), CANDIDATE).value, 'Khurana')

    def test_company_or_reference_name_is_not_the_candidate_name(self):
        for label in ('Company name', 'Referrer name', 'Username'):
            m = map_field(field(label=label), CANDIDATE)
            self.assertNotEqual(m.mapped_to, 'candidate.name', label)
            self.assertFalse(m.auto_fill, label)

    def test_missing_profile_value_needs_review_never_invented(self):
        m = map_field(field(label='Portfolio website', input_type='url'), CANDIDATE)  # portfolio is ''
        self.assertEqual(m.mapped_to, 'candidate.portfolio')
        self.assertEqual(m.value, '')
        self.assertTrue(m.requires_review)
        self.assertFalse(m.auto_fill)

    def test_skills_are_joined(self):
        m = map_field(field(tag='textarea', input_type='', label='Key skills'), CANDIDATE)
        self.assertEqual(m.value, 'Python, Django, React')

    def test_select_picks_matching_option_or_asks(self):
        ok = map_field(field(tag='select', input_type='', label='Graduation year',
                             options=['Select', '2025', '2026']), CANDIDATE)
        self.assertEqual((ok.value, ok.auto_fill), ('2026', True))
        none = map_field(field(tag='select', input_type='', label='Graduation year', options=['2030']), CANDIDATE)
        self.assertTrue(none.requires_review)
        self.assertFalse(none.auto_fill)


class QuestionTests(unittest.TestCase):
    CASES = {
        'Why should we hire you?': 'why_hire',
        'Why do you want to join our company?': 'why_join',
        'Expected stipend': 'expected_stipend',
        'Are you willing to relocate?': 'relocation',
        'Notice period': 'notice_period',
        'Years of experience': 'years_experience',
        'Are you available for a full-time internship?': 'availability',
        'Cover letter': 'cover_letter',
    }

    def test_consequential_questions_need_review_and_stay_empty(self):
        for label, key in self.CASES.items():
            m = map_field(field(tag='textarea', input_type='', label=label), CANDIDATE)
            self.assertEqual(m.question_key, key, label)
            self.assertTrue(m.requires_review, label)
            self.assertFalse(m.auto_fill, label)
            self.assertEqual(m.value, '', label)

    def test_saved_student_answer_is_prefilled_but_still_reviewed(self):
        m = map_field(field(tag='textarea', input_type='', label='Why should we hire you?'), CANDIDATE,
                      {'why_hire': 'I ship things.'})
        self.assertEqual(m.value, 'I ship things.')
        self.assertTrue(m.requires_review)

    def test_consent_and_sensitive_fields_are_never_automatic(self):
        agree = map_field(field(input_type='checkbox', label='I agree to the terms and conditions'), CANDIDATE)
        self.assertTrue(agree.requires_review)
        self.assertFalse(agree.auto_fill)
        gender = map_field(field(tag='select', input_type='', label='Gender', options=['Male', 'Female']), CANDIDATE)
        self.assertTrue(gender.requires_review)

    def test_unknown_required_flagged_unknown_optional_ignored(self):
        required = map_field(field(name='zzz', required=True), CANDIDATE)
        self.assertTrue(required.requires_review)
        self.assertLess(required.confidence, 0.3)
        optional = map_field(field(name='zzz'), CANDIDATE)
        self.assertFalse(optional.requires_review)
        self.assertFalse(optional.auto_fill)

    def test_radio_and_unknown_choice_fields_need_review(self):
        m = map_field(field(input_type='radio', name='q', label='Do you have a laptop?', options=['Yes', 'No']),
                      CANDIDATE)
        self.assertTrue(m.requires_review)

    def test_payload_shape_matches_spec(self):
        payload = map_field(field(name='expected_ctc', key='expected_ctc', label='Expected CTC'), CANDIDATE).to_payload()
        self.assertIsNone(payload['mapped_to'])
        self.assertTrue(payload['requires_review'])
        self.assertEqual(payload['field_name'], 'expected_ctc')
        self.assertIn('confidence', payload)


class FileFieldTests(unittest.TestCase):
    def test_resume_upload_detected(self):
        for kwargs in ({'name': 'resume'}, {'label': 'Upload your CV'}, {'id': 'file', 'label': 'Attach document'}):
            m = map_field(field(input_type='file', **kwargs), CANDIDATE)
            self.assertTrue(m.is_resume and m.auto_fill, kwargs)

    def test_other_uploads_are_not_the_resume(self):
        for label in ('Cover letter', 'Profile photo', 'Marksheet', 'Upload certificate'):
            m = map_field(field(input_type='file', label=label), CANDIDATE)
            self.assertFalse(m.auto_fill, label)
            self.assertTrue(m.requires_review, label)


class PageGuardTests(unittest.TestCase):
    def test_same_site(self):
        self.assertTrue(same_site('https://internshala.com/internship/detail/1', 'https://www.internshala.com/apply'))
        self.assertTrue(same_site('https://a.co.in/x', 'https://jobs.a.co.in/y'))
        self.assertFalse(same_site('https://internshala.com/x', 'https://evil.example/x'))

    def test_verify_page_accepts_same_site(self):
        ok, _ = verify_page('https://internshala.com/a', 'https://internshala.com/b', 'Apply', 'Python Intern')
        self.assertTrue(ok)

    def test_verify_page_rejects_errors_and_failed_loads(self):
        self.assertFalse(verify_page('https://x.com/a', 'chrome-error://chromewebdata/', '', '')[0])
        ok, reason = verify_page('https://x.com/a', 'https://x.com/a', '404 Page not found', 'sorry')
        self.assertFalse(ok)
        self.assertIn('closed', reason)

    def test_verify_page_redirect_needs_matching_content(self):
        args = ('https://x.com/a', 'https://ats.other.com/job')
        self.assertTrue(verify_page(*args, 'Python Django Intern at ABC', '', 'Python Django Intern', 'ABC')[0])
        self.assertFalse(verify_page(*args, 'Buy shoes', 'Great deals', 'Python Django Intern', 'ABC')[0])


if __name__ == '__main__':
    unittest.main()
