"""Map detected form fields to candidate data - conservatively.

Pure Python (no Selenium) so it can be unit-tested against plain dicts.

Every field is classified into one of:
  * ``candidate.<x>``  - factual profile data we may fill automatically
                         (name, email, phone, university, degree, skills, ...);
  * ``question``       - needs the student (why hire you, stipend, relocation,
                         availability, notice period, experience, consent, ...);
  * unmapped           - unknown; optional unknown fields are left alone,
                         required unknown ones are flagged for review.

A field is only auto-filled when it maps to a candidate value with confidence
>= ``AUTO_FILL_THRESHOLD`` and the profile actually has a value. Anything
consequential (consent checkboxes, yes/no, salary, relocation, demographics,
free-text motivation) is *never* invented: it is flagged "Needs Review" and is
pre-filled only with an answer the student already wrote themselves.
"""
import re
from dataclasses import dataclass, field

AUTO_FILL_THRESHOLD = 0.75

# Confidence contributed by the signal that identified the field.
SIGNAL_WEIGHTS = {
    'type': 0.98,
    'urltype': 0.5,   # type=url alone is only a weak hint (could be github, linkedin, ...)
    'label': 0.95,
    'aria': 0.92,
    'name': 0.90,
    'id': 0.90,
    'placeholder': 0.80,
    'nearby': 0.60,
    'nearby_short': 0.80,   # a short text right before the control acts as its label
}

FILL_TYPES = {'text', 'email', 'tel', 'url', 'number', 'textarea', 'search', ''}


@dataclass
class FieldDescriptor:
    """A form control as seen on the page (built by ``form_detector``)."""
    key: str = ''
    tag: str = 'input'
    input_type: str = 'text'
    name: str = ''
    id: str = ''
    label: str = ''
    placeholder: str = ''
    aria_label: str = ''
    nearby_text: str = ''
    required: bool = False
    options: list = field(default_factory=list)
    visible: bool = True
    idx: int = -1
    group_idxs: list = field(default_factory=list)  # radio groups

    @classmethod
    def from_dict(cls, data):
        known = {k: data[k] for k in cls.__dataclass_fields__ if k in data}
        return cls(**known)

    @property
    def kind(self):
        """text | email | tel | url | number | textarea | select | radio | checkbox | file"""
        if self.tag == 'textarea':
            return 'textarea'
        if self.tag == 'select':
            return 'select'
        return (self.input_type or 'text').lower()


@dataclass
class MappedField:
    descriptor: FieldDescriptor
    mapped_to: str = None          # 'candidate.email' or None
    question_key: str = ''         # e.g. 'why_hire'
    value: str = ''                # what would be typed
    confidence: float = 0.0
    requires_review: bool = False
    review_reason: str = ''
    auto_fill: bool = False        # bot may type this without the student
    is_resume: bool = False

    def to_payload(self):
        d = self.descriptor
        return {
            'key': d.key,
            'field_name': d.name or d.id,
            'label': (d.label or d.aria_label or d.placeholder or d.name or d.id)[:300],
            'field_type': d.kind,
            'mapped_to': self.mapped_to,
            'question_key': self.question_key,
            'value': self.value,
            'confidence': round(self.confidence, 2),
            'required': d.required,
            'requires_review': self.requires_review,
            'options': list(d.options or [])[:100],
            'review_reason': self.review_reason,
        }


# --- text normalisation -------------------------------------------------------


def normalize(text):
    """'candidate_email' / 'candidateEmail' / 'Email-ID' -> 'candidate email' etc."""
    text = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', str(text or ''))
    text = re.sub(r'[^A-Za-z0-9]+', ' ', text).lower()
    return ' '.join(text.split())


# --- rules ---------------------------------------------------------------------
# (target, regex over the normalised text). Order matters: first hit wins per
# signal, so consent / sensitive / question rules run before candidate rules.

# kind -> review reason shown to the student
QUESTION_RULES = [
    ('consent', r'\b(agree|terms|conditions|consent|privacy|declaration|acknowledge|authori[sz]e|'
                r'subscribe|newsletter|i confirm|i certify|accept)\b',
     'Terms / consent must be accepted by you'),
    ('sensitive', r'\b(gender|sex|race|ethnic\w*|religion|caste|disabilit\w*|veteran|marital|date of birth|dob|'
                  r'aadhaar|aadhar|pan card|passport|visa|work authori[sz]ation|nationality|'
                  r'salary history|current ctc|current salary|criminal|convicted)\b',
     'Sensitive personal question'),
    ('expected_stipend', r'\b(stipend|salary|ctc|compensation|expected pay|remuneration|package)\b',
     'Compensation expectations are your decision'),
    ('notice_period', r'\bnotice( period)?\b', 'Notice period is your decision'),
    ('relocation', r'\b(relocat\w*|willing to (move|travel|shift|work from office)|work from office|on ?site)\b',
     'Relocation is your decision'),
    ('previous_experience', r'\b(previous|prior|relevant|past) (work )?experience|describe your experience|'
                            r'experience summary', 'Experience claims must come from you'),
    ('years_experience', r'\b(years? of (work )?experience|experience in years|total experience|how many years|'
                         r'work experience)\b', 'Experience claims must come from you'),
    ('why_hire', r'\bwhy (should|do|would) (we|you|i) .*\b(hire|select|choose|consider)\b|\bwhy .*(hire|select|choose) (you|me)\b',
     'Free-text answer must come from you'),
    ('why_join', r'\bwhy (do you want|are you interested|would you like|did you apply|join)\b|'
                 r'\b(motivation|what excites|interest in (the )?(role|company|internship))\b',
     'Free-text answer must come from you'),
    ('cover_letter', r'\b(cover letter|about yourself|tell us about|introduce yourself|statement of purpose|'
                     r'additional (information|comments|details)|anything else|message to (the )?(hiring|recruiter))\b',
     'Free-text answer must come from you'),
    ('availability', r'\b(availab\w*|start date|joining date|join date|when can you|full ?time|part ?time|'
                     r'hours (per|a) (week|day)|duration|commit\w*)\b', 'Availability is your decision'),
]

CANDIDATE_RULES = [
    ('candidate.email', r'\b(e ?mail|mail id|email address|email id)\b'),
    ('candidate.phone', r'\b(phone|mobile|contact (number|no)|contact num|cell|telephone|whats ?app|tel)\b'),
    ('candidate.github', r'\bgit ?hub\b'),
    ('candidate.linkedin', r'\blinked ?in\b'),
    ('candidate.portfolio', r'\b(portfolio|personal (website|site|url)|website|web site|web page|blog)\b'),
    ('candidate.first_name', r'\b(first name|given name|fname|forename)\b'),
    ('candidate.last_name', r'\b(last name|surname|family name|lname)\b'),
    ('candidate.university', r'\b(university|college|institute|institution|school)\b'),
    ('candidate.degree', r'\b(degree|qualification|field of study|major|branch|programme|program|course)\b'),
    ('candidate.graduation_year', r'\b(graduation|passing year|pass(ing)? out|batch|year of (graduation|passing)|'
                                  r'expected graduation|graduating)\b'),
    ('candidate.location', r'\b(city|current location|location|town|residence|residing|place of residence)\b'),
    ('candidate.skills', r'\b(skills?|technologies|tech stack|key skills|technical skills)\b'),
    # Generic name last, guarded against other kinds of "name".
    ('candidate.name', r'\b(full name|your name|candidate name|applicant name|name)\b'),
]

NOT_A_PERSON_NAME = re.compile(
    r'\b(company|organi[sz]ation|employer|school|college|university|institute|institution|father|mother|'
    r'guardian|parent|spouse|referr\w*|reference|user ?name|project|team|manager|supervisor|hr|'
    r'bank|account|degree|course|skill|file|document)\b')

RESUME_RE = re.compile(r'\b(resume|cv|curriculum vitae|curriculum)\b')
OTHER_FILE_RE = re.compile(
    r'\b(cover letter|photo|image|picture|certificate|marksheet|mark sheet|transcript|id proof|signature|'
    r'portfolio|sample|video|passport|aadhaar|aadhar|pan)\b')
GENERIC_FILE_RE = re.compile(r'\b(file|upload|attachment|attach|document|browse|choose)\b')

# Question kinds that, with a saved answer from the student, are pre-filled
# (still flagged for review).
ANSWER_KEYS = {'why_hire', 'why_join', 'cover_letter', 'expected_stipend', 'availability',
               'relocation', 'notice_period', 'years_experience', 'previous_experience'}


def _signals(desc):
    """Ordered (source, normalised text) pairs for a descriptor."""
    out = []
    if desc.kind in ('email', 'tel'):
        out.append(('type', {'email': 'email', 'tel': 'phone'}[desc.kind]))
    elif desc.kind == 'url':
        out.append(('urltype', 'website'))
    for source, text in (('label', desc.label), ('aria', desc.aria_label), ('name', desc.name),
                         ('id', desc.id), ('placeholder', desc.placeholder),
                         ('nearby', (desc.nearby_text or '')[:120])):
        norm = normalize(text)
        if norm:
            if source == 'nearby' and len(text) <= 60:
                source = 'nearby_short'
            out.append((source, norm))
    return out


def _classify(source, text):
    """First matching rule for one signal: ('question'|'candidate', target, reason)."""
    for key, pattern, reason in QUESTION_RULES:
        if re.search(pattern, text):
            return 'question', key, reason
    for target, pattern in CANDIDATE_RULES:
        if re.search(pattern, text):
            if target == 'candidate.name' and NOT_A_PERSON_NAME.search(text):
                continue
            return 'candidate', target, ''
    return None


def classify_field(desc):
    """Return ``(category, target, reason, confidence)`` for a descriptor.

    category: 'candidate' | 'question' | 'file' | None.
    """
    if desc.kind == 'file':
        text = ' '.join(t for _, t in _signals(desc))
        if RESUME_RE.search(text):
            return 'file', 'candidate.resume', '', 0.95
        if OTHER_FILE_RE.search(text):
            return 'file', None, 'Not a resume upload - needs your file', 0.3
        return 'file', 'candidate.resume', '', 0.8 if GENERIC_FILE_RE.search(text) or not text else 0.7

    hits = []
    for source, text in _signals(desc):
        found = _classify(source, text)
        if found:
            hits.append((source, *found))
    if not hits:
        return None, None, '', 0.0

    # Highest-weight signal decides; supporting signals add a little, and a
    # strongly conflicting signal subtracts.
    hits.sort(key=lambda h: -SIGNAL_WEIGHTS[h[0]])
    top = hits[0]
    agree = [h for h in hits if (h[1], h[2]) == (top[1], top[2])]
    conflict = [h for h in hits if (h[1], h[2]) != (top[1], top[2]) and SIGNAL_WEIGHTS[h[0]] >= 0.8]
    confidence = SIGNAL_WEIGHTS[top[0]] + 0.03 * (len(agree) - 1) - (0.25 if conflict else 0)
    return top[1], top[2], top[3], max(0.0, min(0.99, confidence))


def _option_for(value, options):
    """Pick the option matching ``value`` (exact, then containment); else ''."""
    v = str(value or '').strip().lower()
    if not v:
        return ''
    for opt in options:
        if opt.strip().lower() == v:
            return opt
    for opt in options:
        o = opt.strip().lower()
        if o and (v in o or o in v) and 'select' not in o:
            return opt
    return ''


def candidate_value(candidate, target):
    key = target.split('.', 1)[1]
    value = candidate.get(key, '')
    if isinstance(value, (list, tuple)):
        return ', '.join(str(v) for v in value)
    return str(value or '')


def map_field(desc, candidate, answers=None, trusted=frozenset(), skip_optional=False):
    """Classify one field and decide whether it may be auto-filled.

    ``trusted`` - answer keys (student-written or composed from the student's
    own profile/resume) that may be typed without a per-field review; the final
    approval / auto-submit setting covers them. Consent, sensitive and unknown
    required fields are never trusted.
    ``skip_optional`` - leave optional fields we cannot answer blank instead of
    asking for review (one-click mode).
    """
    answers = answers or {}
    category, target, reason, confidence = classify_field(desc)
    result = MappedField(descriptor=desc, confidence=confidence)

    if category == 'file':
        result.mapped_to = target
        result.is_resume = target == 'candidate.resume'
        if result.is_resume and confidence >= AUTO_FILL_THRESHOLD:
            result.auto_fill = True
        else:
            result.requires_review = True
            result.review_reason = reason or 'Unsure which document this upload expects'
        return result

    if category == 'question':
        result.question_key = target
        # Mapping confidence: nothing in the candidate data answers this, so it
        # stays low even though we are sure what kind of question it is.
        result.confidence = min(confidence, 0.3)
        result.requires_review = True
        result.review_reason = reason
        saved = str(answers.get(target) or '').strip()
        if saved and target in ANSWER_KEYS and desc.kind in FILL_TYPES:
            result.value = saved  # the student's own words
        elif saved and target in ANSWER_KEYS and desc.kind in ('select', 'radio'):
            result.value = _option_for(saved, desc.options)   # only if it names one of the options
        if result.value and target in trusted:
            result.auto_fill = True
            result.requires_review = False
            result.review_reason = ''
            result.confidence = max(result.confidence, 0.8)
        elif skip_optional and not desc.required and not result.value:
            result.requires_review = False       # optional and not ours to answer: leave blank
            result.review_reason = ''
        return result

    if category == 'candidate':
        result.mapped_to = target
        value = candidate_value(candidate, target)
        if desc.kind in ('checkbox', 'radio'):
            result.requires_review = True
            result.review_reason = 'Choice fields are not filled automatically'
            return result
        if desc.kind == 'select':
            chosen = _option_for(value, desc.options)
            if chosen and confidence >= AUTO_FILL_THRESHOLD:
                result.value = chosen
                result.auto_fill = True
            else:
                result.requires_review = True
                result.review_reason = ('No matching option for your profile value' if value
                                        else 'Not in your profile')
            return result
        if not value:
            result.requires_review = not (skip_optional and not desc.required)
            result.review_reason = 'Not in your profile' if result.requires_review else ''
            return result
        result.value = value
        if confidence >= AUTO_FILL_THRESHOLD and desc.kind in FILL_TYPES:
            result.auto_fill = True
        else:
            result.requires_review = True
            result.review_reason = 'Low confidence about what this field asks'
        return result

    # Unknown field.
    if desc.kind in ('checkbox', 'radio', 'select'):
        result.requires_review = True
        result.review_reason = 'Choice question - answer may have consequences'
    elif desc.required:
        result.requires_review = True
        result.review_reason = 'Required field could not be identified'
        result.confidence = min(confidence, 0.2) or 0.2
    # optional + unknown: left untouched, no review needed
    return result


def map_fields(descriptors, candidate, answers=None, trusted=frozenset(), skip_optional=False):
    return [map_field(d, candidate, answers, trusted, skip_optional) for d in descriptors]
