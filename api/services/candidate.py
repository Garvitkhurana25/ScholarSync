"""Standardised candidate object used to fill application forms.

Every value comes from the authenticated student's ``StudentProfile`` (and the
structured data already extracted from their resume). Nothing is invented: an
unknown value is an empty string / list, and the form mapper then marks the
field "needs review" instead of guessing.
"""
from api.services.internship_meta import display_skill


def resume_skill_terms(profile):
    stored = profile.resume_keywords or {}
    if isinstance(stored, dict):
        return list(stored.get('technical_skills') or [])
    return []


def candidate_skills(profile):
    seen, out = set(), []
    typed = [s.strip() for s in (profile.skills or '').replace(';', ',').replace('\n', ',').split(',')]
    for skill in typed + resume_skill_terms(profile):
        key = skill.strip().lower()
        if key and key not in seen:
            seen.add(key)
            out.append(display_skill(skill))
    return out


def build_candidate(profile):
    user = profile.user
    name = (profile.full_name or '').strip() or user.get_full_name().strip()
    parts = name.split()
    stored = profile.resume_keywords if isinstance(profile.resume_keywords, dict) else {}
    return {
        'name': name,
        'first_name': parts[0] if parts else '',
        'last_name': ' '.join(parts[1:]) if len(parts) > 1 else '',
        'email': user.email or '',
        'phone': profile.phone or '',
        'location': profile.location or '',
        'university': profile.institution or '',
        'degree': profile.course or '',
        'graduation_year': profile.graduation_year or '',
        'skills': candidate_skills(profile),
        # Resume-derived keywords; shown for context, never typed into forms.
        'experience': list(stored.get('experience_keywords') or []),
        'projects': list(stored.get('projects_keywords') or []),
        'github': profile.github or '',
        'linkedin': profile.linkedin or '',
        'portfolio': profile.portfolio or '',
    }


def missing_profile_fields(candidate):
    """Core fields a form almost always asks for that the profile lacks."""
    required = ('name', 'email', 'phone', 'university', 'degree')
    return [k for k in required if not candidate.get(k)]
