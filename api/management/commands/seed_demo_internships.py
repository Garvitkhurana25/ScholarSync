"""Create the demo internships that point at the bundled public demo career pages.

    python manage.py seed_demo_internships

They appear in Internship Matches with an "Apply Automatically" button. Safe to
re-run (deduplicated on the application link).
"""
from django.conf import settings
from django.core.management.base import BaseCommand

from api.models import Opportunity

DEMOS = [
    ('acme', 'Python Developer Intern', 'Acme Labs',
     'Work on Django REST APIs with Python and SQL. Git and Docker are a plus.', 'Ahmedabad'),
    ('northwind', 'Web Developer Intern', 'Northwind Traders',
     'Build responsive web apps with JavaScript, React, HTML and CSS.', 'Remote'),
    ('globex', 'Backend Intern', 'Globex Corporation',
     'Help build backend services in Python and Django with PostgreSQL and REST APIs.', 'Pune'),
    ('securecorp', 'Security Intern (CAPTCHA demo)', 'SecureCorp',
     'Demonstration listing whose form shows a CAPTCHA - the bot stops with BLOCKED. Python, Linux.', 'Delhi'),
]


class Command(BaseCommand):
    help = 'Create demo internships linked to the public demo application pages.'

    def handle(self, *args, **options):
        base = settings.SCHOLARSYNC_API_URL.rstrip('/')
        created = 0
        for slug, title, company, blurb, city in DEMOS:
            _, new = Opportunity.objects.get_or_create(
                application_link=f'{base}/demo-sites/{slug}/',
                defaults={
                    'title': title, 'opportunity_type': 'Internship', 'source': 'demo',
                    'description': f'Internship at {company} — Stipend: ₹8,000 /month. {blurb} Location: {city}.',
                })
            created += new
        self.stdout.write(self.style.SUCCESS(f'{created} demo internship(s) created, {len(DEMOS) - created} already existed.'))
