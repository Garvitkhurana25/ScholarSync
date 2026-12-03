"""Controlled answer generation for common application questions.

Answers are composed from facts already in the student's profile and resume -
name, course, university, graduation year, skills, project names and the
student's own experience text. Nothing is invented: if a fact is missing the
sentence is left out, and if there is nothing to say the answer is empty (the
field then goes to "Needs Review"). No external AI service is used.
"""
import os
import re

from django.core.files.base import ContentFile

from api.services.candidate import build_candidate
from api.services.internship_meta import required_skills
from api.services.resume import extract_text, split_sections


def _sections(profile):
    """Named sections of the stored resume's raw text ({} when unavailable)."""
    if not profile.has_resume():
        return {}
    try:
        with profile.resume.open('rb') as fh:
            content = ContentFile(fh.read(), name=os.path.basename(profile.resume.name))
        return split_sections(extract_text(content)) or {}
    except Exception:   # unreadable or corrupt resume: compose from the profile alone
        return {}


def _first_sentences(text, limit=2, max_chars=320):
    sentences = re.split(r'(?<=[.!?])\s+', re.sub(r'\s+', ' ', text or '').strip())
    out = ' '.join(sentences[:limit]).strip()
    return out[:max_chars].rsplit(' ', 1)[0] if len(out) > max_chars else out


def _join(items):
    items = [i for i in items if i]
    if len(items) <= 1:
        return ''.join(items)
    return ', '.join(items[:-1]) + ' and ' + items[-1]


def generate_answers(profile, internship):
    """``{question_key: answer}`` for the questions we can answer from facts."""
    c = build_candidate(profile)
    sections = _sections(profile)
    title = internship.title
    required = {s.lower() for s in required_skills(internship)}
    have = c['skills']
    matched = [s for s in have if s.lower() in required]
    focus = _join((matched or have)[:4])

    # Who the student is - only the parts that exist.
    study = ''
    if c['degree'] and c['university']:
        study = f"{c['degree']} student at {c['university']}"
    elif c['degree'] or c['university']:
        study = f"student of {c['degree'] or c['university']}"
    if study and c['graduation_year']:
        study += f" (graduating {c['graduation_year']})"
    intro = f"I am {c['name']}" if c['name'] else 'I am an applicant'
    intro += f", a {study}" if study else ''
    intro += f", based in {c['location']}" if c['location'] else ''
    intro += '.'

    projects = re.findall(r'PROJECT NAME:\s*([^\n]+?)\s*(?=Tools:|Roles?:|PROJECT-|$)',
                          sections.get('projects', ''), re.I)
    project_names = [p.strip().title() for p in projects][:3]

    experience = _first_sentences(sections.get('experience', ''), limit=3, max_chars=400)
    summary = _first_sentences(sections.get('summary', ''), limit=2)
    # Text before the first recognised header can be a contact line or grades, not a summary.
    if re.search(r'@|\||cgpa|percent|passout', summary, re.I):
        summary = ''

    answers = {}

    about = [intro]
    if focus:
        about.append(f'My skills include {focus}.')
    if summary:
        about.append(summary)
    answers['cover_letter'] = ' '.join(about) if (focus or summary or study) else ''

    interest = []
    if focus:
        interest.append(
            f'I am interested in the {title} internship because it lets me apply my skills in {focus} to real work.')
    elif study:
        interest.append(f'I am interested in the {title} internship as a {study}.')
    if project_names:
        interest.append(f'I have built academic projects such as {_join(project_names)}.')
    answers['why_join'] = ' '.join(interest)

    select = []
    if matched:
        select.append(f'My skills in {_join(matched[:4])} match what this internship asks for.')
    elif have:
        select.append(f'I bring working knowledge of {_join(have[:4])}.')
    if project_names:
        select.append(f'I have applied them in projects such as {_join(project_names)}.')
    if study:
        select.append(f'I am a {study}.')
    answers['why_hire'] = ' '.join(select)

    if experience:
        answers['previous_experience'] = experience
    elif project_names:
        answers['previous_experience'] = (
            f'I have no formal work experience listed yet. My practical experience comes from '
            f'academic projects such as {_join(project_names)}.')
    return {k: v for k, v in answers.items() if v}

