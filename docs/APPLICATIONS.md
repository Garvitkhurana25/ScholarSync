# Resume-based internship applications

ScholarSync can now take a matched internship all the way to a prepared, reviewed
and (only with your approval) submitted application.

```
Matches → Apply with ScholarSync → Workspace → Start Browser Automation
        → form filled in a visible Chrome → you review → you approve → Submit → Tracker
```

Pages: `/internships` (matches), `/applications/new/:internshipId` (workspace),
`/applications` (tracker). Admin → **Applications** tab for statistics.

## Setup

```bash
venv\Scripts\python.exe manage.py migrate     # adds profile fields + 3 application tables (start.bat now does this)
```

Chrome must be installed (Selenium Manager fetches the matching driver on first use).
Fill in **Profile → Application details** (phone, city, graduation year, GitHub,
LinkedIn, portfolio) and optionally **Saved answers**.

## How internship matching works

* `Opportunity` has no company/location/stipend columns, so
  `api/services/internship_meta.py` derives them from the existing description text
  (the scrapers write `Internship at <company> — Stipend: <x>`). Missing values stay blank.
* `GET /api/internships/matches/` lists active internships that pass the existing
  `matching.matches()` rule (the one behind alerts); `?all=1` lists everything.
* The score comes from `matching.score_internship()` — **the frontend never computes it**:
  * the listing's technical skills are found with the resume parser's `TECHNICAL_SKILLS`;
  * a skill the student has (profile skills + resume skills) counts **1**;
    a skill that only appears somewhere in the resume text counts **0.5** ("weak");
    otherwise it is "missing";
  * `score = round(100 × points / required skills)`;
  * if the listing names no skills, it falls back to keyword overlap
    (`40 + 15 × hits`, capped at 95, `0` for no overlap) and the UI says so.

## How resume data is used

* **Which file:** only the resume uploaded to the student's profile is used by default. If none
  has been uploaded, **no resume is selected** and the workspace says "Please upload your resume in
  your profile" (starting the automation and one-click apply are refused). A file from the resume
  folders is used only if the student picks it with *Change Resume*; that list is ranked by the
  existing heuristic (`api/services/resume_source.py`): names containing `resume`/`cv` first, then
  non-certificate files, certificates/marksheets last. A path outside the student's folders is rejected.
* **What is read:** the existing parser's structured `resume_keywords` (technical skills,
  experience/projects keywords). No second parser exists.
* **Candidate object:** `api/services/candidate.py::build_candidate()` — name, first/last name,
  email, phone, location, university (`institution`), degree (`course`), graduation year, skills,
  GitHub, LinkedIn, portfolio, plus resume-derived experience/project keywords. Everything comes
  from the logged-in student's profile; an unknown value is left empty, never guessed.

## How application automation works

1. `POST /api/applications/` — get-or-create (unique per student + internship; a second
   call returns the existing row with `already_exists: true`).
2. `POST …/start-automation/` — status `preparing`; the backend spawns
   `python -m rpa_bots.application.runner --application-id N`, a **separate visible-Chrome
   process** that outlives the request.
3. The runner: opens the page → checks for CAPTCHA/login (pauses) → verifies it is the intended
   page → detects the form → maps fields → fills safe fields → uploads the resume → reports.
4. Result: `needs_review` (some fields need you) or `ready` (none do). **Nothing is submitted.**
5. `POST …/review/` — you answer/confirm flagged fields; the answers are typed into the open browser.
6. `POST …/submit/` with `{"approved": true}` — only valid when status is `ready`, no field needs
   review, and the browser is still open. The backend queues a `submit` command; the runner clicks
   the site's submit button and reports `submitted` only if the site confirms (otherwise you get
   *"mark as submitted"*).

### Fields: auto vs needs review

`rpa_bots/application/field_mapper.py` classifies each field from its type, label, `aria-label`,
`name`, `id`, placeholder and nearby text (weighted signals; conflicting signals lower confidence).
Auto-fill requires confidence ≥ 0.75 **and** a real profile value.

| Auto-filled | Always "Needs Review" (never invented) |
|---|---|
| name, email, phone, university, degree, graduation year, location, skills, GitHub, LinkedIn, portfolio, resume upload | why hire / why join / cover letter, expected stipend, relocation, availability, notice period, years of experience, consent & terms checkboxes, gender/DOB/visa-type questions, unknown required fields, any yes/no or choice question |

If you wrote an answer (profile *Saved answers* or the workspace *Additional questions*) it is
pre-filled but still shown for confirmation. Hidden/honeypot inputs and password fields are ignored.

Stored per field (`ApplicationField`): `field_name`, `field_type`, `mapped_to`, `value`,
`confidence`, `requires_review` (+ `user_value`, `reviewed`, `filled`, `options`, `review_reason`).

## Browser sessions

* Chrome is **visible**; a dedicated profile folder (`rpa_bots/browser_profile/`) is reused so
  sign-ins *you* perform persist. ScholarSync never types or stores passwords.
* The runner polls `GET /api/bot/applications/N/command/` every ~2 s (that is also its heartbeat)
  and exits on cancel, after a successful submit, when Chrome is closed, or after 45 idle minutes.
* The workspace polls `GET /api/applications/N/` (2.5 s while running, 8 s while waiting for you).
  `browser_alive` is true when the heartbeat is < 30 s old.
* Runner stdout goes to `rpa_bots/application_runs/application_N.log` (no secrets in it).
* The bot ↔ backend channel uses a per-run random token passed through the process environment;
  only its SHA-256 hash is stored, it is accepted from loopback only, and no endpoint returns it.
  Set `SCHOLARSYNC_API_URL` if the API is not on `http://127.0.0.1:8000`.

## Application statuses

```
draft ──start──▶ preparing ──▶ needs_review ──review──▶ ready ──submit(approved)──▶ submitted
                     │              │                      │
                     └──────────────┴──────▶ failed ◀──────┘     (any non-final ──▶ withdrawn)
failed/needs_review/ready ──start again──▶ preparing        withdrawn ──reopen──▶ draft
```
Allowed moves live in `api/services/applications.py::TRANSITIONS`; others raise `409`.
`submitted` is final. A `preparing` application whose runner goes silent for 2 minutes is
marked `failed` automatically.

## How failures are handled

Every runner phase is wrapped: nothing crashes the process, and the browser stays open for you.

| Situation | Result |
|---|---|
| CAPTCHA / bot check / login wall | `failed` + message; **not bypassed** — handle it in the browser, click *Resume Application* (the open browser continues on the current page) |
| Wrong/removed/redirected page, no form found, resume upload rejected, network error, timeout, Chrome missing | `failed` + readable `error_message` |
| Unexpected alert/popup | dismissed once, then retried |
| Browser closed by you | `failed` ("Click Resume Application to reopen") |
| Naukri one-click Apply | not pressed (it would submit without review) → `failed` with an explanation |

## Adding a new website adapter

1. Subclass `ApplicationBot` in `rpa_bots/application/adapters.py`. Override only what differs —
   e.g. `before_detect()` to click a button that *opens* the form (never one that submits), or
   `detect_form()` to refuse unsafe flows. Never click submit anywhere except `submit()`.
2. Register the domain in `ADAPTERS` (`'example.com': ExampleApplicationBot`).
3. Add a mock HTML page under `rpa_bots/application/tests/fixtures/` and a test in
   `test_bot_selenium.py`.

Sites without an adapter use `GenericApplicationBot`. Internshala/Naukri selectors are best-effort
and were not exercised against the live sites during development.

## Tests

```bash
venv\Scripts\python.exe manage.py test api                                # backend (existing + new)
venv\Scripts\python.exe manage.py test rpa_bots.application.tests         # field mapper, runner, Selenium on mock forms
venv\Scripts\python.exe manage.py test api rpa_bots.application.tests     # everything
cd frontend && npm run lint && npm run build
```
The Selenium tests use headless Chrome against local HTML files and are skipped if Chrome cannot
start. Smoke-testing the full flow headless: set `SCHOLARSYNC_BOT_HEADLESS=1` for the server process.

## Privacy

* The React app never receives tokens, cookies, SMTP credentials or file-system paths.
* Students only ever see their own applications (other ids return 404).
* The Admin → Applications tab and `/api/admin/applications/…` show counts, statuses, errors and
  the activity log with **no** student names/emails/phones and no field values (log lines
  describe events like "14 fields detected", never contents).

---

# One-click "Apply Automatically"

Built **on top of** the application module above (same `InternshipApplication` model, runner, field
mapper, review/approval gate) — nothing is duplicated. It adds a one-click path for internships whose
application page is a **public form** (no login, registration, OTP or CAPTCHA).

## What was added

| Area | Where |
|---|---|
| Supported-site config | `settings.SUPPORTED_APPLICATION_SITES` (+ `api/services/application_sites.py`) |
| Queue / batch / retry / auto-submit | `api/services/applications.py` (`auto_apply`, `advance_queue`, `retry`) |
| Answers from profile + resume | `api/services/answers.py` (facts only; nothing invented) |
| New endpoints | `POST /api/applications/start/`, `POST /api/applications/<id>/retry/`, `GET /api/applications/<id>/screenshots/<sid>/` |
| Status `blocked`, `confirmation_message`, `submission_snapshot`, `ApplicationScreenshot` | migration `0009_auto_apply` |
| Settings **Auto Apply** / **Require confirmation** | `StudentProfile.auto_apply_enabled`, `require_confirmation` |
| RPA | `rpa_bots/application/validation.py`, screenshots + site bots in `application_bot.py` / `adapters.py` |
| Robot Framework | `rpa_bots/application/robot_library.py` (keywords) + `rpa_bots/auto_apply.robot` |
| Public demo career pages | `api/views_demo_sites.py` (`/demo-sites/<acme|northwind|globex|securecorp>/`) |
| UI | Dashboard **Automatic Applications** panel, **Applications** history table, workspace screenshots / "what was submitted" |

## Supported websites (and what was checked)

I did not hard-code real company sites. The pages below were checked against your requirements
(public, no login/registration, a real form with a real POST, file upload, confirmation page); they
belong to fictional companies, so tests never send anything to a real employer.

| Key | Page | Exercises |
|---|---|---|
| `acme_careers` | `/demo-sites/acme/` | labelled fields, select, required motivation question → **SUBMITTED** |
| `northwind_jobs` | `/demo-sites/northwind/` | different wording ("Candidate Name", "E-mail ID"), hidden styled file input, qualification dropdown, "Tell us about yourself" → **SUBMITTED** |
| `globex_interns` | `/demo-sites/globex/` | placeholder-only fields, required Yes/No radio the bot won't guess → **NEEDS_REVIEW**, then submit after you answer |
| `securecorp_demo` | `/demo-sites/securecorp/` | shows a CAPTCHA → **BLOCKED** (never bypassed) |

I also looked at DemoQA's practice form and rejected it: it is not an internship form, requires a
gender selection (never guessed), and embeds a reCAPTCHA frame.
**Real third-party sites are not enabled.** To add one, check that its form is public and has no
challenge, then add an entry to `SUPPORTED_APPLICATION_SITES` and (optionally) a `PublicFormBot`
subclass registered in `SITE_BOTS` (`rpa_bots/application/adapters.py`). Sites that need login
(Internshala, Naukri, LinkedIn, Indeed) are *not* supported for one-click; they keep the review-first
"Apply with ScholarSync" flow.

## Flow

```
Matched internship ─ supported public form? ─ no ─▶ "Apply with ScholarSync" (review-first, unchanged)
        │ yes
        ▼  [Apply Automatically]  (1..3 selected → review → Start Auto Apply)
 queue (one at a time) → Application = running
        ▼
 Chrome: open → CAPTCHA/login? ─ yes ─▶ BLOCKED (stop)     ← screenshots: before_form
        ▼ no
 detect form → map fields → fill → upload resume → answer questions (profile/resume facts)
        ▼
 validate required fields / email / phone / resume / selects / checkboxes     ← form_filled
        ├─ anything required can't be filled ─▶ NEEDS_REVIEW (field listed in the dashboard)
        ▼ complete
 Require confirmation ON  ─▶ READY → you press Submit
 Require confirmation OFF ─▶ submits automatically
        ▼
 verify confirmation text / page change → SUBMITTED (message + snapshot of what was sent)   ← submission_result
 any error ─▶ FAILED + reason                                                                 ← error
```

Safety rules that still apply: consent/terms boxes, sensitive questions and consequential answers
(stipend, relocation, notice period, years of experience) are never guessed; optional ones are left
blank, required ones go to review; `submit` is refused if any required field is empty in the live
page; a SUBMITTED application is never submitted again ("Already Applied").

## Run it

```bash
venv\Scripts\python.exe manage.py migrate                 # 0009_auto_apply
venv\Scripts\python.exe manage.py seed_demo_internships   # 4 demo internships pointing at /demo-sites/*
venv\Scripts\python.exe manage.py runserver               # Django  (or start.bat)
cd frontend && npm install && npm run dev                 # React   http://localhost:5173
```
Dashboard → **Automatic Applications** → **Apply Automatically** (or tick up to 3 → *Review selected*).
Chrome opens on this computer. Runner choice: `APPLICATION_RUNNER=python` (default) or `robot`
(`rpa_bots/auto_apply.robot`, same bot via keywords). Manual Robot run:
`venv\Scripts\python.exe -m robot --variable APPLICATION_ID:7 rpa_bots/auto_apply.robot`
(needs `SCHOLARSYNC_BOT_TOKEN`; normally the backend sets it).

Settings: `MAX_AUTO_APPLY_BATCH` (default 3), `ENABLE_DEMO_SITES` (defaults to `DEBUG`),
`SCHOLARSYNC_API_URL`, `APPLICATION_RUNNER`, `SCHOLARSYNC_BOT_HEADLESS=1` (CI only).

## Test each site

1. Profile: fill phone/city/year/GitHub, upload a resume; Dashboard → turn **Require confirmation** OFF.
2. **Acme**, **Northwind**: click *Apply Automatically* → Running → *Submitted* with a confirmation;
   open the application (View) for the screenshots, the activity log and *What was submitted*.
   `http://127.0.0.1:8000/demo-sites/received/` (loopback only) shows what the form received.
3. **Globex**: ends *Needs Review* ("Are you available for a full-time internship?") → open it,
   *Review Application* → answer → *Submit Application*.
4. **SecureCorp**: ends *Blocked – Human/security verification required*; Retry blocks again (no bypass).
5. Press the button again on a submitted one → *Already Applied*. Select 4+ → "at most 3".

## Tests

```bash
venv\Scripts\python.exe manage.py test api rpa_bots.application.tests   # backend + RPA (real headless Chrome)
cd frontend && npm test && npm run lint && npm run build                  # React (Vitest) + lint + build
```

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| No "Apply Automatically" cards | run `seed_demo_internships`; only matched internships on supported sites appear |
| "Auto Apply is switched off" | enable it in the Automatic Applications panel |
| Stays *Running* then *Failed – stopped responding* | Chrome/driver could not start; see `rpa_bots/application_runs/application_<id>.log` (Robot: `…_log.html`) |
| *Blocked* | the page showed a CAPTCHA/login — by design, apply manually |
| *Needs Review* | a required field couldn't be filled safely; open the application and answer it |
| Demo pages 404 | `ENABLE_DEMO_SITES` is false (DEBUG off) |
| `no such column` errors | run `manage.py migrate` |
| Resume fetch "missing authentication tokens" | fixed: the fetch bot now receives the CSRF token |
