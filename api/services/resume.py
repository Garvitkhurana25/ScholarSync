"""Resume upload handling: validate, extract text (pdf/docx), pre-process.

Supported formats:
  * .pdf  -> pypdf
  * .docx -> python-docx

``preprocess_text`` normalizes the extracted text into a form suitable for
keyword matching: whitespace is collapsed, and a conservative stop-word list
filters out the boilerplate words that appear on almost every resume.
"""
import re
from pathlib import Path

ALLOWED_EXTENSIONS = {'.pdf', '.docx'}

# Words too generic to signal a skill or field of interest.
STOPWORDS = frozenset("""
a an and are as at be by for from has have in is it its of on or that the this
to was were will with about after all also an can do each for from had has have
how i if into may more most no not now of on or other our out over so some such
than that the their them then there these they this those through to under up
use used using was were what when where which who will with within work working
worked years year experience experienced team project projects strong ability
abilities skills including including includes skills university college student
good excellent well time new one two three four five
""".split())

MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB


class ResumeError(ValueError):
    pass


def validate_file(file_obj):
    """Check extension + size; raise ResumeError on problems."""
    name = getattr(file_obj, 'name', '') or ''
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ResumeError('Only .pdf and .docx files are supported.')
    if file_obj.size > MAX_FILE_SIZE:
        raise ResumeError('Resume must be smaller than 5 MB.')


def extract_text(file_obj):
    """Return the raw text of a pdf/docx upload."""
    name = getattr(file_obj, 'name', '') or ''
    ext = Path(name).suffix.lower()

    if ext == '.pdf':
        from pypdf import PdfReader
        reader = PdfReader(file_obj)
        pages = (page.extract_text() or '' for page in reader.pages)
        return '\n'.join(pages)

    if ext == '.docx':
        from docx import Document
        document = Document(file_obj)
        return '\n'.join(paragraph.text for paragraph in document.paragraphs)

    raise ResumeError('Only .pdf and .docx files are supported.')


def preprocess_text(text):
    """Collapse whitespace and strip URLs/emails; keep it case-insensitive-safe."""
    text = re.sub(r'https?://\S+|www\.\S+|\S+@\S+', ' ', text or '')
    text = re.sub(r'[^\w\s@+-]', ' ', text)  # drop most punctuation
    return ' '.join(text.split())


def resume_keywords(text):
    """Significant terms extracted from resume text (flat, whole-document).

    Used as the building block for section keyword extraction. Only word-like
    tokens of length >= 3 that are not stop words are kept (lower-cased).
    """
    terms = set()
    for token in re.findall(r"[a-zA-Z][a-zA-Z0-9+#.-]*", text or ''):
        token = token.lower()
        if len(token) >= 3 and token not in STOPWORDS:
            terms.add(token)
    return terms


# --- Section-aware, skill-focused extraction -------------------------------

# Header lines that mark the start of a section. Patterns are matched against a
# normalized line (lowercased, punctuation stripped), so "TECHNICAL SKILLS",
# "Technical Skills" and "technical skills" all count as a header.
SECTION_PATTERNS = {
    'summary': r'((professional |profile |career |executive )?summary|profile|career objective|objective|about( me)?)',
    'skills': r'(technical skills?|skills?|core competencies?|competencies?|technologies|tech skills)',
    'projects': r'(projects?|academic projects?|personal projects?|major projects?)',
    'experience': r'(work experience|professional experience|experience|employment history|work history|internships?)',
    'education': r'(education|academics?|academic (background|details)|qualifications?)',
}
SECTION_ORDER = ('summary', 'skills', 'projects', 'experience', 'education')

# Curated skill lists used to label extracted skills as technical or soft.
# Multi-word phrases are kept intact (a frozenset, not a whitespace split).
TECHNICAL_SKILLS = frozenset({
    'python', 'java', 'javascript', 'typescript', 'c', 'c++', 'c#', 'cpp',
    'csharp', 'golang', 'rust', 'ruby', 'php', 'swift', 'kotlin', 'scala',
    'sql', 'html', 'css', 'sass', 'bash', 'powershell',
    'react', 'react native', 'angular', 'vue', 'next', 'node', 'nodejs',
    'express', 'django', 'flask', 'fastapi', 'spring', 'spring boot',
    'rails', 'laravel', 'asp', 'pandas', 'numpy', 'scikit learn',
    'tensorflow', 'pytorch', 'keras', 'matplotlib', 'seaborn',
    'machine learning', 'deep learning', 'data science', 'data analysis',
    'data analytics', 'nlp', 'natural language processing', 'computer vision',
    'llm', 'postgresql', 'mysql', 'sqlite', 'mongodb', 'redis',
    'elasticsearch', 'hadoop', 'spark', 'aws', 'amazon web services',
    'azure', 'google cloud', 'gcp', 'firebase', 'docker', 'kubernetes',
    'terraform', 'jenkins', 'github actions', 'gitlab', 'ci cd', 'git',
    'linux', 'unix', 'jira', 'confluence', 'postman', 'figma', 'tableau',
    'power bi', 'excel', 'microsoft excel', 'flutter', 'dart', 'selenium',
    'jest', 'pytest', 'junit', 'android', 'ios', 'oop',
    'object oriented programming', 'rest', 'restful api', 'api',
    'microservices', 'database', 'algorithms', 'data structures',
    'statistics', 'regression', 'classification', 'clustering', 'testing',
    'agile', 'scrum',
})

SOFT_SKILLS = frozenset({
    'communication', 'teamwork', 'leadership', 'problem solving',
    'critical thinking', 'time management', 'collaboration', 'adaptability',
    'creativity', 'attention to detail', 'project management', 'presentation',
    'public speaking', 'negotiation', 'conflict resolution', 'mentoring',
    'decision making', 'organizational', 'flexibility', 'empathy',
    'resilience', 'initiative', 'work ethic', 'customer service',
    'analytical thinking', 'self motivation', 'multitasking', 'planning',
    'research', 'innovation', 'troubleshooting',
})


def extract_skills(text):
    """Return ``(technical, soft)`` skill lists present in the resume text.

    Matched on the whole resume (skills usually reappear inside experience and
    projects) using word boundaries, case-insensitively.
    """
    haystack = f' {text.lower()} '

    def present(skills):
        found = []
        for phrase in skills:
            if re.search(rf'\b{re.escape(phrase)}\b', haystack):
                found.append(phrase)
        return sorted(found)

    return present(TECHNICAL_SKILLS), present(SOFT_SKILLS)


def _match_header(line):
    """Return the section name if ``line`` is (essentially) a section header."""
    normalized = re.sub(r'[^a-z ]', ' ', (line or '').strip().lower())
    normalized = re.sub(r'\s+', ' ', normalized).strip()
    if not normalized or len(normalized) > 40:
        return None
    for name in SECTION_ORDER:
        if re.fullmatch(SECTION_PATTERNS[name], normalized):
            return name
    return None


def split_sections(text):
    """Split resume text into named sections (dict of name -> text).

    A line is a header when it normalizes to a known section name. Text before
    the first header is treated as the summary block. Returns ``None`` when no
    header line is found, so callers can fall back to the whole document.
    """
    sections = {name: [] for name in SECTION_ORDER}
    current = 'summary'
    found_any = False
    for line in (text or '').splitlines():
        header = _match_header(line)
        if header is not None:
            current = header
            found_any = True
        elif line.strip():
            sections[current].append(line)
    if not found_any:
        return None
    return {name: ' '.join(lines) for name, lines in sections.items()}


def section_keywords(text, exclude=frozenset(), limit=12):
    """Frequency-ranked "major" keywords from one section's text.

    The section is pre-processed (punctuation stripped) before tokenizing, so
    keywords come out clean. Significant tokens (len >= 3, not stop words, not
    already listed as a skill) are ranked by how often they appear; the top
    ``limit`` are returned.
    """
    counts = {}
    for token in re.findall(r"[a-zA-Z][a-zA-Z0-9+#.-]*", preprocess_text(text)):
        token = token.lower()
        if len(token) >= 3 and token not in STOPWORDS and token not in exclude:
            counts[token] = counts.get(token, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [token for token, _ in ranked[:limit]]


def extract_resume_keywords(text):
    """Extract skills + section keywords from a raw resume.

    Returns a structured dict (``resume_keywords`` field shape):
      technical_skills, soft_skills, summary_keywords, projects_keywords,
      experience_keywords.
    If no section headers are detected, the whole document is used for the
    summary keywords (graceful fallback).
    """
    raw = text or ''
    technical, soft = extract_skills(raw)
    skill_set = {*technical, *soft}
    # Also drop the component words of detected multi-word skills (e.g. the
    # "machine"/"learning" inside "machine learning") from section keywords.
    for phrase in tuple(skill_set):
        skill_set.update(t for t in phrase.split() if len(t) >= 3)

    summary_kw = projects_kw = experience_kw = []
    sections = split_sections(raw)
    if sections:
        summary_kw = section_keywords(sections['summary'], skill_set)
        projects_kw = section_keywords(sections['projects'], skill_set)
        experience_kw = section_keywords(sections['experience'], skill_set)
    else:
        summary_kw = section_keywords(raw, skill_set)

    return {
        'technical_skills': technical,
        'soft_skills': soft,
        'summary_keywords': summary_kw,
        'projects_keywords': projects_kw,
        'experience_keywords': experience_kw,
    }


# --- Contact / education details --------------------------------------------

EMAIL_RE = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
PHONE_RE = re.compile(r'(?<!\d)(?:\+?\d{1,3}[\s-]?)?(?:\d[\s-]?){9}\d(?!\d)')
GITHUB_RE = re.compile(r'(?:https?://)?(?:www\.)?github\.com/([A-Za-z0-9-]+)(?![\w/-]*/[\w.-])', re.I)
LINKEDIN_RE = re.compile(r'(?:https?://)?(?:[a-z]{2,3}\.)?linkedin\.com/in/([A-Za-z0-9_%-]+)', re.I)
DEGREE_RE = re.compile(
    r'\b(master|bachelor|b\.?\s?tech|m\.?\s?tech|b\.?\s?e\b|m\.?\s?sc|b\.?\s?sc|mca|bca|mba|bba|b\.?com|m\.?com|diploma)',
    re.I)
INSTITUTION_RE = re.compile(r'\b(university|college|institute|institution|school of|iit|nit)\b', re.I)
SCHOOL_LEVEL_RE = re.compile(r'\b(hsc|ssc|12th|10th|secondary|sen\.? sec)', re.I)
YEAR_RE = re.compile(r'\b(20[0-4]\d)\b')
NOT_NAME_RE = re.compile(
    r'\b(resume|curriculum|vitae|cv|profile|summary|objective|skills|experience|education|projects?|contact|'
    r'academic|details|university|college|engineer|developer|student|intern)\b', re.I)


def extract_pdf_links(file_obj):
    """Hyperlink targets in a PDF (mailto/github/linkedin are often only here)."""
    try:
        from pypdf import PdfReader
        file_obj.seek(0)
        links = []
        for page in PdfReader(file_obj).pages:
            for annot in page.get('/Annots') or []:
                action = annot.get_object().get('/A')
                uri = action.get('/URI') if action else None
                if uri:
                    links.append(str(uri))
        file_obj.seek(0)
        return links
    except Exception:
        return []


def _clean_phone(raw):
    digits = re.sub(r'\D', '', raw)
    if len(digits) > 10:
        return ('+' + digits[:-10] + ' ' + digits[-10:]) if raw.strip().startswith('+') else digits[-10:]
    return digits


def _guess_name(lines, anchor):
    """Name = a 2-4 word alphabetic line near the contact line, else near the top."""
    def ok(line):
        words = line.split()
        return (2 <= len(words) <= 4 and all(re.fullmatch(r"[A-Za-z][A-Za-z.'-]*", w) for w in words)
                and not NOT_NAME_RE.search(line))
    order = []
    if anchor is not None:
        order += [lines[i] for i in range(anchor - 1, max(anchor - 4, -1), -1)]
        order += [lines[i] for i in range(anchor + 1, min(anchor + 3, len(lines)))]
    order += lines[:6]
    return next((l.strip() for l in order if ok(l)), '')


def extract_contact_details(text, links=()):
    """Best-effort profile fields from a raw resume. Only returns what is found."""
    text = text or ''
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    found = {}

    all_text = text + '\n' + '\n'.join(links)
    mail = next((m for m in (x.replace('mailto:', '') for x in EMAIL_RE.findall(all_text))), '')
    if mail:
        found['email'] = mail.lower()

    anchor = next((i for i, l in enumerate(lines) if mail and mail.lower() in l.lower()), None)
    phone_line = next((l for l in lines if PHONE_RE.search(l) and not YEAR_RE.fullmatch(l.strip())
                       and 'cgpa' not in l.lower() and 'percent' not in l.lower()), '')
    if phone_line:
        found['phone'] = _clean_phone(PHONE_RE.search(phone_line).group(0))
        if anchor is None:
            anchor = lines.index(phone_line)

    gh = GITHUB_RE.search(all_text)
    if gh:
        found['github'] = f'https://github.com/{gh.group(1)}'
    li = LINKEDIN_RE.search(all_text)
    if li:
        found['linkedin'] = f'https://www.linkedin.com/in/{li.group(1)}'

    name = _guess_name(lines, anchor)
    if name:
        found['full_name'] = name

    # Location: a short non-contact segment of the header line ("A | B | City, Country | ...").
    if anchor is not None:
        for seg in (s.strip() for s in re.split(r'\|', lines[anchor])):
            if (seg and 3 <= len(seg) <= 40 and not EMAIL_RE.search(seg) and not PHONE_RE.search(seg)
                    and not re.search(r'linkedin|github|http|www|\.com', seg, re.I)
                    and re.fullmatch(r"[A-Za-z .,'-]+", seg) and seg != name):
                found['location'] = seg
                break

    # Education: the first (most recent) degree entry.
    start = next((i for i, l in enumerate(lines) if re.fullmatch(r'(academic details|education|academics?|qualifications?)\W*', l, re.I)), None)
    scope = lines[start + 1:start + 14] if start is not None else lines
    for i, line in enumerate(scope):
        if DEGREE_RE.search(line) and not SCHOOL_LEVEL_RE.search(line):
            block = scope[i:i + 5]
            abbr = re.search(r'\(([A-Za-z.]{2,8})\)', ' '.join(block[:2]))
            found['course'] = abbr.group(1) if abbr else re.sub(r'\s+', ' ', line.strip(' o•-'))[:60]
            inst = next((b for b in block if INSTITUTION_RE.search(b)), '')
            if inst:
                found['institution'] = re.split(r'[;,|]', inst)[0].strip(' o•-')[:120]
            year = YEAR_RE.search(' '.join(block))
            if year:
                found['graduation_year'] = year.group(1)
            break
    return found


PROFILE_FIELDS = ('full_name', 'phone', 'location', 'github', 'linkedin', 'institution', 'course',
                  'graduation_year')


def apply_contact_details(profile, details, overwrite=False):
    """Copy extracted details onto the profile.

    By default only blank fields are filled, so anything the student typed is
    kept (a full_name equal to the username is the registration default and
    counts as blank). Returns ``{field: value}`` for what was changed.
    """
    changed = {}
    user = profile.user
    for field in PROFILE_FIELDS:
        value = details.get(field)
        current = getattr(profile, field) or ''
        is_blank = not current or (field == 'full_name' and current == user.username)
        if value and (overwrite or is_blank) and value != current:
            setattr(profile, field, value)
            changed[field] = value
    email = details.get('email')
    if email and (overwrite or not user.email) and email != user.email:
        user.email = email
        user.save(update_fields=['email'])
        changed['email'] = email
    if changed.keys() - {'email'}:
        profile.save(update_fields=[f for f in changed if f != 'email'])
    return changed
