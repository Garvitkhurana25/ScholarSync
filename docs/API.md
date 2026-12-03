# REST API reference

Base path `/api/`. JSON in/out. Session cookie auth (`sessionid`) with CSRF (`X-CSRFToken` header from the
`csrftoken` cookie; call `GET /api/csrf/` first). Errors are `{"error": "message"}` with a meaningful status
(`400` validation, `403` permission, `404` not found or not yours, `409` state conflict).

Legend — **A**: anonymous · **S**: logged-in student · **ST**: staff only · **BOT**: bot token, loopback only.

## Collection

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/ingest/` | A | `{source, items:[{title, opportunity_type, description, application_link, deadline?}]}` — clean, dedupe, store, match. Empty batch → 400 |
| GET/POST… | `/opportunities/` | read A / write S | opportunity CRUD (DRF router) |

## Account, profile, resume

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/csrf/` | A | set the CSRF cookie |
| POST | `/register/` `/login/` `/logout/` | A / S | session auth |
| GET | `/me/` | S | user + profile (+ `is_staff`) |
| GET, PUT | `/profile/` | S | profile incl. phone, location, graduation year, GitHub, LinkedIn, portfolio, `application_answers`, `auto_apply_enabled`, `require_confirmation` |
| POST | `/profile/resume/` | S | upload `.pdf`/`.docx` (multipart `resume`); fills blank profile details from it → `autofilled` |
| POST | `/profile/resume/autofill/` | S | re-read the stored resume; `{"overwrite": true}` replaces existing values |
| PUT | `/profile/resume/source/` | S | resume folders for the bot |
| GET | `/profile/resume/status/` | S | newer resume on disk? |
| POST | `/profile/resume/run-bot/` | S | run the File Explorer resume bot |
| GET | `/notifications/` · POST `/notifications/<id>/read/` · POST `/notifications/read-all/` | S | alerts |

## Internships & applications

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/internships/matches/[?all=1]` | S | relevant internships with `match {score, matched, weak, missing}`, `application`, `auto_apply {supported, label}` |
| GET | `/internships/<id>/` | S | detail + candidate data + missing profile fields |
| GET | `/applications/` | S | the student's applications (history) |
| POST | `/applications/` | S | `{internship_id}` get-or-create (`201` new / `200` existing + `already_exists`) |
| **POST** | **`/applications/start/`** | S | **one-click**: `{internship_ids:[…≤3]}` → per-item `queued / already_applied / in_progress / unsupported / not_found` |
| GET, PATCH | `/applications/<id>/` | S | detail (fields, logs, screenshots, steps) · save draft `{answers}` |
| POST | `/applications/<id>/prepare/` | S | refresh score, resume, candidate snapshot (reopens a withdrawn one) |
| POST | `/applications/<id>/start-automation/` | S | review-first browser automation (any site) |
| POST | `/applications/<id>/review/` | S | `{fields:[{key,value,confirmed}], answers?}` |
| POST | `/applications/<id>/submit/` | S | `{approved:true}` — only when `ready`, nothing needs review, browser open |
| POST | `/applications/<id>/mark-submitted/` | S | confirm a submit the site did not acknowledge |
| POST | `/applications/<id>/retry/` | S | rerun a failed / blocked / needs-review one-click application |
| POST | `/applications/<id>/cancel/` | S | withdraw |
| GET, PUT | `/applications/<id>/resume/` | S | options · choose resume (only from the user's folders) |
| GET | `/applications/<id>/resume/file/` | S | view the selected resume |
| GET | `/applications/<id>/screenshots/<sid>/` | S | PNG of an attempt stage |

Application `status`: `draft`, `preparing` (shown as *Running*), `needs_review`, `ready`, `submitted`,
`failed`, `blocked`, `withdrawn`. A queued one-click application is a `draft` with `queued: true`.

## Internal (runner only)

| Method | Path | Purpose |
|---|---|---|
| GET | `/bot/applications/<id>/context/` | candidate, resume path, answers, site, screenshot dir — **no credentials** |
| GET | `/bot/applications/<id>/command/` | next command (`submit`, `apply_review`, `resume`, `cancel`); doubles as heartbeat |
| POST | `/bot/applications/<id>/report/` | `{step, progress, logs, fields, flags, screenshots, result:{outcome, error?, confirmation?}}` |

Outcomes: `filled`, `applied_review`, `submitted`, `submit_unconfirmed`, `failed`, `blocked`.

## Staff panel

`/admin/stats/`, `/admin/bot-runs/`, `/admin/bots/run/`, `/admin/opportunities/[<id>/]`, `/admin/verify-links/`,
`/admin/notifications/`, `/admin/users/[<id>/]`, `/admin/settings/`, `/admin/settings/test-email/`,
`/admin/applications/` (counts, top sources, recent, failures — anonymised), `/admin/applications/<id>/logs/`
(events and field metadata, never values).

## Admin data export

`GET /api/admin/export/?fmt=xlsx|pdf[&sections=summary,opportunities,bot_runs,applications,users]` (staff only)
downloads a report; `GET /api/admin/export/?options=1` lists the formats and sections for the dialog. (The
parameter is `fmt`, not `format`, because DRF reserves `?format=` for content negotiation.)

Only reporting data is exported: totals, opportunities (no descriptions), bot runs, anonymised applications
("Student #id", no field values) and users (username, role, dates, counts). Never exported: password hashes,
sessions, bot tokens, the SMTP password, resumes, saved answers, form values, and candidate email / phone / links.
Spreadsheet cells that start with `= + - @` are escaped to prevent formula injection.

## Demo pages (development only)

`/demo-sites/<acme|northwind|globex|securecorp>/` — public application forms; `/demo-sites/received/` (loopback)
lists recent submissions. Disabled when `ENABLE_DEMO_SITES=false`.
