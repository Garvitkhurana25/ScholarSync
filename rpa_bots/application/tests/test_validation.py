"""Pre-submit validation and one-click mapping rules (no browser needed)."""
import unittest

from rpa_bots.application.field_mapper import FieldDescriptor, map_field
from rpa_bots.application.validation import valid_email, valid_phone, validate_form

CAND = {'email': 'a@b.co', 'phone': '9876543210', 'name': 'Asha'}


def mapped(**kw):
    kw.setdefault('tag', 'input')
    kw.setdefault('input_type', 'text')
    kw.setdefault('key', kw.get('name') or 'k')
    return map_field(FieldDescriptor(**kw), CAND)


class FormatTests(unittest.TestCase):
    def test_email(self):
        self.assertTrue(valid_email('asha@example.com'))
        for bad in ('', 'asha', 'a@b', '@x.com', 'a b@x.com'):
            self.assertFalse(valid_email(bad), bad)

    def test_phone(self):
        for ok in ('9876543210', '+91 85180 88143', '(022) 2345-6789'):
            self.assertTrue(valid_phone(ok), ok)
        for bad in ('', '12345', 'call me', '1' * 20):
            self.assertFalse(valid_phone(bad), bad)


class ValidateFormTests(unittest.TestCase):
    def reasons(self, fields, values):
        return {p['key']: p['reason'] for p in validate_form(fields, lambda m: values.get(m.descriptor.key, ''))}

    def test_required_fields_must_hold_a_value(self):
        name = mapped(name='full_name', required=True)
        why = mapped(name='why', label='Why should we hire you?', tag='textarea', input_type='', required=True)
        optional = mapped(name='city', required=False)
        out = self.reasons([name, why, optional], {'full_name': 'Asha'})
        self.assertEqual(out, {'why': 'Required field is empty'})

    def test_resume_select_checkbox_and_radio(self):
        cv = mapped(name='cv', input_type='file', label='Resume', required=True)
        sel = mapped(name='q', tag='select', input_type='', label='Qualification', required=True, options=['MCA'])
        box = mapped(name='agree', input_type='checkbox', label='I agree', required=True)
        rad = mapped(name='yn', input_type='radio', label='Available?', required=True, options=['Yes', 'No'])
        out = self.reasons([cv, sel, box, rad], {})
        self.assertEqual(out['cv'], 'Resume is required but not attached')
        self.assertIn('not been selected', out['q'])
        self.assertIn('not ticked', out['agree'])
        self.assertIn('not been selected', out['yn'])
        self.assertEqual(self.reasons([cv], {'cv': 'file'}), {})

    def test_bad_formats_are_flagged(self):
        email = mapped(name='email', input_type='email', required=True)
        phone = mapped(name='phone', input_type='tel', required=True)
        out = self.reasons([email, phone], {'email': 'nope', 'phone': '12'})
        self.assertEqual(out, {'email': 'Email address is not valid', 'phone': 'Phone number looks invalid'})
        self.assertEqual(self.reasons([email, phone], {'email': 'a@b.co', 'phone': '9876543210'}), {})


class OneClickMappingTests(unittest.TestCase):
    def test_trusted_answers_are_typed_without_review(self):
        d = FieldDescriptor(tag='textarea', input_type='', label='Tell us about yourself', key='about', required=True)
        trusted = map_field(d, CAND, {'cover_letter': 'I am Asha.'}, trusted=frozenset({'cover_letter'}))
        self.assertTrue(trusted.auto_fill and not trusted.requires_review)
        untrusted = map_field(d, CAND, {'cover_letter': 'I am Asha.'})
        self.assertTrue(untrusted.requires_review and not untrusted.auto_fill)

    def test_required_consequential_question_without_an_answer_stays_in_review(self):
        d = FieldDescriptor(tag='input', input_type='text', label='Expected stipend', key='s', required=True)
        m = map_field(d, CAND, {}, trusted=frozenset(), skip_optional=True)
        self.assertTrue(m.requires_review)

    def test_optional_unanswerable_fields_are_left_blank_in_one_click_mode(self):
        d = FieldDescriptor(tag='input', input_type='text', label='Expected stipend', key='s', required=False)
        m = map_field(d, CAND, {}, skip_optional=True)
        self.assertFalse(m.requires_review or m.auto_fill)
        self.assertTrue(map_field(d, CAND, {}).requires_review)    # review-first flow unchanged

    def test_consent_is_never_trusted(self):
        d = FieldDescriptor(tag='input', input_type='checkbox', label='I agree to the terms', key='c', required=True)
        m = map_field(d, CAND, {'cover_letter': 'x'}, trusted=frozenset({'cover_letter'}), skip_optional=True)
        self.assertTrue(m.requires_review and not m.auto_fill)

    def test_previous_experience_question(self):
        d = FieldDescriptor(tag='textarea', input_type='', label='Previous experience', key='p')
        self.assertEqual(map_field(d, CAND).question_key, 'previous_experience')


if __name__ == '__main__':
    unittest.main()
