# Architecture

## 1. System overview

```mermaid
flowchart LR
  subgraph Sources
    S1[Internshala] & S2[Indeed] & S3[LinkedIn] & S4[HelloIntern] & S5[Naukri] & S6[FreshersNow]
  end
  subgraph RPA["RPA layer (Robot Framework + Selenium)"]
    SC[Scrape suites ×6]
    HK[Housekeeping]
    RB[Resume bot]
    AB[Application bot<br/>runner / auto_apply.robot]
  end
  subgraph Backend["Django + DRF"]
    ING[/api/ingest/]
    SVC[Services<br/>ingest · matching · resume · applications · answers]
    DB[(SQLite)]
    API[REST API + session auth]
  end
  UI[React SPA]
  S1 & S2 & S3 & S4 & S5 & S6 --> SC --> ING --> SVC --> DB
  HK --> SVC
  UI <--> API <--> SVC
  RB --> UI
  AB <-- "bot token · loopback" --> API
  AB --> Forms[(Public application forms)]
```

Three tiers, loosely coupled over HTTP:

| Tier | Responsibility | Talks to |
|---|---|---|
| **RPA** | drive real browsers; scrape; fill forms | the backend only (never the DB) |
| **Backend** | the single source of truth: validation, rules, state machine, persistence, notifications | RPA, SPA, SMTP |
| **Frontend** | presentation and interaction | the backend only (`/api/*`) |

The RPA layer never touches the database directly. Everything goes through the API, so the rules
(cleaning, dedupe, status transitions, permissions) live in exactly one place.

## 2. Backend structure

`api/` is one Django app organised by responsibility rather than by file type:

| Module | Role |
|---|---|
| `models.py` | `Opportunity`, `StudentProfile`, `Notification`, `BotRun`, `EmailSettings`, `InternshipApplication`, `ApplicationField`, `ApplicationLog`, `ApplicationScreenshot` |
| `views_portal.py` | auth, profile, resume upload / fetch / auto-fill, notifications |
| `views_applications.py` | internship matches, application workflow, one-click start, retry |
| `views_bot.py` | **internal** endpoints used by the runner (bot-token auth, loopback only) |
| `views_admin.py` | staff-only panel API |
| `views_ingest.py` | scraper ingest endpoint |
| `views_demo_sites.py` | bundled public demo career pages |
| `services/` | business logic — views stay thin |
| `management/commands/` | `run_bots`, `schedule_bots`, `match_all`, `verify_links`, `test_email`, `seed_demo_internships` |

Key services: `ingest` (clean · dedupe · `BotRun` telemetry), `matching` (alert rule + internship
score), `resume` / `resume_source` (parsing, structured keywords, contact details, resume choice),
`candidate` (the standard candidate object), `internship_meta` (company / stipend / skills from listing
text), `applications` (**state machine**, queue, review / submit gating, bot reports), `answers`
(fact-only answer composition), `application_sites` (supported-site registry), `automation` (runner launcher),
`email` / `notifications` / `link_verifier`.

## 3. Data model

```mermaid
erDiagram
  USER ||--|| STUDENTPROFILE : has
  STUDENTPROFILE ||--o{ NOTIFICATION : receives
  OPPORTUNITY ||--o{ NOTIFICATION : triggers
  STUDENTPROFILE ||--o{ INTERNSHIPAPPLICATION : owns
  OPPORTUNITY ||--o{ INTERNSHIPAPPLICATION : "applied via"
  INTERNSHIPAPPLICATION ||--o{ APPLICATIONFIELD : detects
  INTERNSHIPAPPLICATION ||--o{ APPLICATIONLOG : records
  INTERNSHIPAPPLICATION ||--o{ APPLICATIONSCREENSHOT : captures
```

* `Opportunity` — scraped listing (`application_link` is unique → ingest dedupe key).
* `StudentProfile` — identity, skills, resume file + parsed text + structured keywords, application
  details (phone, links …), saved answers, **Auto Apply** and **Require confirmation** switches.
* `InternshipApplication` — **unique per (student, internship)**; status, match score and breakdown,
  resume snapshot, answers, generated answers, confirmation message, submission snapshot, attempts.
  The bot token is stored only as a SHA-256 hash.
* `ApplicationField` — each detected form field: label, type, `mapped_to`, value, confidence, review state.
* `ApplicationLog` — value-free activity log. `ApplicationScreenshot` — per attempt and stage.

### Application state machine

```mermaid
stateDiagram-v2
  [*] --> draft
  draft --> preparing: start / queued
  preparing --> needs_review: field needs the student
  preparing --> ready: form complete
  preparing --> failed
  preparing --> blocked: CAPTCHA / login
  needs_review --> ready: review saved
  ready --> submitted: approved (or auto-submit)
  failed --> preparing: retry
  blocked --> preparing: retry
  draft --> withdrawn
  preparing --> withdrawn
  needs_review --> withdrawn
  ready --> withdrawn
  withdrawn --> draft: reopen
  submitted --> [*]
```
Allowed moves live in one table (`TRANSITIONS`); any other move raises `409`.

## 4. Key flows

**Ingest.** Robot suite → `POST /api/ingest/` → `clean_record` (normalise text/URL/date/type) → get-or-create on
`application_link` → `BotRun` telemetry → match every active profile → dashboard notification + email.

**Matching.** Alerts use keyword overlap (`matches`). Internship scoring (`score_internship`) is skill coverage:
skill the student has = 1, only mentioned in the resume = ½, missing = 0; keyword-overlap fallback when a
listing names no skills. The frontend never recomputes it.

**Application (one-click).**

```mermaid
sequenceDiagram
  participant UI as React
  participant API as Django
  participant R as Runner (Chrome)
  participant S as Public form
  UI->>API: POST /applications/start/ {ids}
  API->>API: validate · site supported? · dedupe · queue
  API->>R: spawn (token via env)
  R->>API: GET context (candidate, resume, answers)
  R->>S: open · CAPTCHA/login? · detect · map · fill · upload
  R->>API: report fields, logs, screenshots
  alt required field unanswerable
    API-->>UI: needs_review
  else complete
    API-->>R: command=submit (auto) / after approval
    R->>S: click submit · verify confirmation
    R->>API: submitted + confirmation
  end
  API->>API: advance queue (next application)
```

## 5. Design decisions

| Decision | Rationale |
|---|---|
| RPA talks to the API, not the DB | one place for rules; bots stay replaceable |
| Application runner is a **separate long-lived process** | the form must stay open for review and the later submit click; HTTP requests cannot hold a Selenium driver |
| Polling (not WebSockets) | no channel layer in the project; 2.5 s polling is cheap and sufficient |
| Per-run **bot token**, hashed, loopback-only | session cookies expire mid-review; the token is never returned by any endpoint |
| Fact-only answer generation (no LLM) | cannot hallucinate experience; deterministic and testable |
| Field mapping by weighted signals (type > label > aria > name/id > placeholder > nearby text) | robust to markup differences; conflicting signals lower confidence → review |
| Optional/unknown fields skipped; required ones → *Needs Review* | never submit a guess |
| Site allow-list for one-click | only forms verified as public and challenge-free are automated |
| Robot Framework **and** Python entry points over one bot class | one implementation; Robot keywords satisfy the RPA tooling, Python suits the long-lived loop |
| Business logic in `services/` | thin views, testable rules |
| Extend, don't fork | one `InternshipApplication` model serves both review-first and one-click flows |

## 6. Security model

* Session auth + CSRF for the SPA; every student endpoint is scoped to the caller (others' ids → 404).
* Bot endpoints: `X-Bot-Token` (SHA-256 compared with `hmac.compare_digest`), `REMOTE_ADDR` must be loopback, CSRF-exempt by design.
* Passwords are never entered or stored by bots; sign-ins the user performs live in a dedicated Chrome profile.
* Admin application views are anonymised (no names, emails, phones or field values; logs contain events only).
* Uploaded resume paths are never sent to the browser; "Change resume" only accepts files inside the user's configured folders.
* Secrets come from the environment (`.env.example`); SMTP password is stored plaintext in `EmailSettings` — acceptable for local use, **encrypt or move to env before production**.

## 7. Scalability and production notes

SQLite and `runserver` are development choices. For production: PostgreSQL, a WSGI/ASGI server, HTTPS with
`DJANGO_DEBUG=false` and `DJANGO_ALLOWED_HOSTS`, a task queue (Celery/RQ) in place of the in-process runner launcher,
object storage for screenshots/resumes, and a Linux runner with a virtual display (the File Explorer resume bot
and Task Scheduler integration are Windows-only).
