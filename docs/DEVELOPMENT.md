# Development guide

## Prerequisites

Windows 10/11 · Python 3.14 · Node.js 20+ · Google Chrome (Selenium Manager downloads the matching driver on
first use). Linux/macOS work for the web app and tests; the File Explorer resume bot and Task Scheduler
integration are Windows-only.

## Setup

```bash
python -m venv venv
venv\Scripts\pip install -r requirements.txt
cd frontend && npm install && cd ..
venv\Scripts\python manage.py migrate
venv\Scripts\python manage.py seed_demo_internships      # optional
start.bat                                                # Django :8000 + Vite :5173
```

## Configuration

All settings have development defaults; override with environment variables (see `.env.example`).

| Variable | Default | Meaning |
|---|---|---|
| `DJANGO_SECRET_KEY` | dev key | **set in any shared environment** |
| `DJANGO_DEBUG` | `true` | `false` disables debug and (by default) the demo pages |
| `DJANGO_ALLOWED_HOSTS` | empty | comma list |
| `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` … | console backend | real SMTP; or configure in Admin → Settings |
| `SCHOLARSYNC_API_URL` | `http://127.0.0.1:8000` | where the runner reaches the API |
| `APPLICATION_RUNNER` | `python` | `python` or `robot` |
| `MAX_AUTO_APPLY_BATCH` | `3` | one-click batch limit |
| `ENABLE_DEMO_SITES` | `DEBUG` | bundled public demo pages |
| `SCHOLARSYNC_BOT_HEADLESS` | unset | `1` = headless Chrome (CI/smoke only) |

Supported one-click sites: `SUPPORTED_APPLICATION_SITES` in `core/settings.py`.

## Testing

```bash
venv\Scripts\python manage.py test api rpa_bots.application.tests   # 195 tests
cd frontend && npm test && npm run lint && npm run build           # 11 tests + lint + build
```

| Suite | Scope |
|---|---|
| `api/tests.py` | ingest, matching, resume, portal, admin API, email, run_bots (original) |
| `api/tests_applications.py` | scoring, application API, permissions, state machine, review/submit gating, bot endpoints |
| `api/tests_auto_apply.py` | supported sites, queue, auto-submit, retry, blocked, screenshots, answers, demo pages |
| `api/tests_resume_details.py` | contact-detail extraction, auto-fill, bot config |
| `rpa_bots/application/tests/` | mapper, validation, runner (fakes), **Selenium against local mock forms** |
| `frontend/src/__tests__/` | Auto Apply panel, history table, retry and error display |

Browser tests start headless Chrome and are skipped automatically if it is unavailable. No test needs a live website.

## Conventions

* Business rules in `api/services/`; views validate input and shape output only.
* A bot never writes to the DB and never logs field *values*; add facts to `candidate.py`, not to the bot.
* New status? add it to `STATUS_CHOICES`, `TRANSITIONS`, the serializer steps and `frontend/src/utils/applications.js`.
* Frontend: Tailwind theme tokens in `index.css` (`terra`, `sage`, `rust`, `honey`, `ink`, `hairline`); data fetching through `src/api/client.js`; hooks-lint is enforced.
* Migrations are committed; never edit an applied one.
* Comments explain *why* (heuristics, safety rules), not what.

## Extending

**New scraper** — add a parser to `rpa_bots/site_parsers.py`, a `.robot` suite posting through `common.resource`,
register it in `SUITES` (`run_bots.py`) and `SOURCES` (`Admin.jsx`); add a parser test.

**New one-click site** — (1) confirm the form is public with no login/CAPTCHA/OTP; (2) add an entry to
`SUPPORTED_APPLICATION_SITES` (`url_pattern`, `label`); (3) optionally subclass `PublicFormBot` in
`rpa_bots/application/adapters.py` and register it in `SITE_BOTS`; (4) add a fixture page in
`rpa_bots/application/tests/fixtures/` and a Selenium test.

**New answerable question** — add the pattern to `QUESTION_RULES` and the key to `ANSWER_KEYS` in `field_mapper.py`,
compose the answer from facts in `api/services/answers.py`.

## Troubleshooting

| Problem | Fix |
|---|---|
| `no such column / table` | `manage.py migrate` |
| Application stays *Running* → *Failed (stopped responding)* | Chrome/driver did not start — read `rpa_bots/application_runs/application_<id>.log` |
| Resume fetch: "missing authentication tokens" | fixed; restart the backend so it writes the CSRF token |
| Port already in use | stop the old `runserver` / `vite` |
| Selenium cannot download a driver | needs internet once; or install a matching chromedriver and put it on PATH |
| Scraper returns 0 items | the site's markup changed — adjust the parser in `site_parsers.py` (empty batches are rejected on purpose) |
| Demo pages 404 | `ENABLE_DEMO_SITES` is false |

## Known limitations and roadmap

* SQLite + `runserver` are development choices (see ARCHITECTURE §7).
* Only demo forms are enabled for one-click; real public forms must be verified and added individually.
* Internshala/Naukri review-first adapters are best-effort and unverified against the live sites.
* Skill matching uses the parser's built-in skill list; extend `TECHNICAL_SKILLS` or add an alias table.
* SMTP password is stored in plaintext in `EmailSettings`.
* Ideas: task queue instead of in-process launch, WebSocket status, encrypted secrets, structured JSON logging,
  CI pipeline (tests + lint + build), PostgreSQL, role-based admin for PII.
