# ScholarSync

**Automated internship & scholarship discovery, matching and application platform.**

ScholarSync collects opportunities from the web with RPA bots, cleans and de-duplicates them, matches
them to each student's profile and resume, alerts the student, and — new — can prepare and submit an
internship application for them in a visible browser, with a human approval gate.

```
 Scrape (Robot Framework + Selenium)  ─▶  Ingest API (clean · dedupe)  ─▶  Match (profile + resume)
        ─▶  Alerts (dashboard + email)  ─▶  Apply (review-first, or one-click on public forms)
        ─▶  Track (history · screenshots · logs)
```

| | |
|---|---|
| **Automations** | 10 Robot Framework suites + 1 Python application runner — see [docs/AUTOMATIONS.md](docs/AUTOMATIONS.md) |
| **Tests** | 195 Python tests (backend + bots, incl. real headless Chrome) · 11 frontend tests · ESLint clean |
| **API** | about 50 REST endpoints — see [docs/API.md](docs/API.md) |

## Technology

| Layer | Technology | Used for |
|---|---|---|
| Backend | **Python 3.14**, **Django 6**, **Django REST Framework 3.17** | models, REST API, session auth, admin, management commands |
| Database | **SQLite** (Django ORM) | development store; the ORM keeps it portable to PostgreSQL |
| Frontend | **React 19**, **Vite 8**, **React Router 7**, **Tailwind CSS 4** | single-page app (dashboard, profile, internships, applications, admin) |
| RPA | **Robot Framework 7**, **SeleniumLibrary**, **Selenium 4** (Chrome) | scrapers, housekeeping, resume bot, application bot |
| Resume parsing | **pypdf**, **python-docx** (+ pdfplumber for the legacy endpoint) | text, skills, contact details, education |
| HTTP clients | **requests**, **robotframework-requests** | link verification, bot ↔ backend, API-based scrapers |
| Testing | Django `TestCase`, `unittest` + real headless Chrome, **Vitest** + Testing Library | unit, integration, browser and UI tests |
| Quality | ESLint 10 (React hooks rules) | frontend linting |
| Platform | Windows (Task Scheduler, File Explorer automation via `ctypes`) | scheduling and the resume bot |

## Quick start (Windows)

```bash
# one-time
python -m venv venv
venv\Scripts\pip install -r requirements.txt
cd frontend && npm install && cd ..
venv\Scripts\python manage.py migrate
venv\Scripts\python manage.py createsuperuser                 # optional: staff/admin access
venv\Scripts\python manage.py seed_demo_internships           # optional: demo one-click apply targets

# every day
start.bat            # runs migrate + Django (127.0.0.1:8000) and Vite (localhost:5173)
```

Open <http://localhost:5173>, register, fill your **Profile** (and upload or fetch a resume — contact
details are read from it automatically), then:

* **Dashboard → Automatic Applications** — one-click apply to public application forms
* **Internships** — matches scored against your resume → **Apply with ScholarSync** (review-first)
* **Applications** — history, status, screenshots, retry

Collect fresh data: `venv\Scripts\python manage.py run_bots` (or the Admin → Bot Runs tab).
Schedule it daily: `venv\Scripts\python manage.py schedule_bots --daily 09:30`.

## Repository layout

```
core/            Django project (settings, urls)
api/             the application: models, serializers, views, services, management commands, tests
  services/      business logic (ingest, matching, resume, applications, answers, sites, email …)
rpa_bots/        Robot Framework suites + Python bots
  application/   the application bot: detector, mapper, validation, uploader, runner, adapters
frontend/        React SPA (pages/, components/, context/, api/, utils/, __tests__/)
docs/            architecture, automations, API, development guide, application workflow
```

## Documentation

| Document | What it covers |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | components, data model, key flows, design decisions, security model |
| [docs/AUTOMATIONS.md](docs/AUTOMATIONS.md) | every automation — what it does, how it runs, and how the set evolved |
| [docs/API.md](docs/API.md) | REST endpoint reference |
| [docs/APPLICATIONS.md](docs/APPLICATIONS.md) | the application workflows in depth (review-first and one-click) |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | setup, configuration, testing, conventions, extending, troubleshooting, roadmap |

## Guiding principles

1. **Human in control.** Nothing is submitted without an explicit approval — or an explicit,
   revocable "no confirmation" setting — and consent boxes and consequential answers are never guessed.
2. **No circumvention.** CAPTCHAs, logins, OTPs and bot checks end a run as *Blocked*; they are never solved or worked around.
3. **No invention.** Candidate data and application answers come only from the student's profile and resume.
4. **Idempotent and auditable.** One application per student + internship; every attempt has a structured log and screenshots.
5. **Fail soft.** A bot error is reported as a status with a reason and never takes down the batch.
6. **Reuse over rebuild.** New features extend existing models, services and bots instead of duplicating them.
