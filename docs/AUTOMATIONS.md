# Automations

## Summary

| | Count |
|---|---|
| **Robot Framework suites (active)** | **10** |
| Python bot entry points (active) | 1 — the application runner (same bot as `auto_apply.robot`) |
| Command-line jobs (`manage.py`) | 6 |
| Retired automations | 1 — the *scholars4dev* scholarship scraper, replaced by FreshersNow |
| **Total built over the project's life** | **12 bot automations** (11 Robot suites incl. the retired one + the Python runner) and 6 CLI jobs |

All bots run on Selenium (Chrome) or `requests`, authenticate to nothing but the project's own API, and
report results as data (`BotRun` rows, application statuses) — none of them writes to the database directly.

## Inventory

### A. Data collection — 6 suites

Each scrapes one source, parses listing cards in `rpa_bots/site_parsers.py` (selectors live in Python, not
in `.robot` files, so a site change is a one-file fix) and posts a batch to `POST /api/ingest/`.

| Suite | Source | Type | Driver |
|---|---|---|---|
| `internshala_internships.robot` | Internshala | internships (2 result pages) | SeleniumLibrary |
| `indeed_internships.robot` | in.indeed.com | internships | SeleniumLibrary |
| `linkedin_internships.robot` | linkedin.com/jobs (public search) | internships | SeleniumLibrary |
| `hellointern_internships.robot` | hellointern.com | internships | SeleniumLibrary |
| `naukri_internships.robot` | naukri.com | internships | SeleniumLibrary |
| `freshersnow_scholarships.robot` | freshersnow.com | India scholarships | RequestsLibrary (HTTP, no browser) |

Server side (`services/ingest.py`): normalise → reject invalid records → deduplicate on `application_link`
→ store → `BotRun` (found / saved / duplicates / errors / status) → match all active profiles → alert.

### B. Housekeeping — 1 suite

`housekeeping.robot` runs `match_all` (re-match every active profile) and `verify_links` (GET every
active link; 404/410/unreachable → `expired`; 403 is treated as alive because it usually means bot blocking).
It runs after the scrapers inside `run_bots`.

### C. Resume — 1 suite

`resume_from_explorer.robot` (+ `windows_explorer.py`): picks the newest resume in the configured folders
(prefers names containing *resume* / *cv*, avoids certificates and marksheets), grabs it through a real
Windows File Explorer window using only `ctypes`/Win32 messages, then uploads it through the Profile page
in Chrome using the caller's session. Contact details and skills are then extracted from the resume.

### D. Applying — 3 entry points over one bot

| Entry point | Purpose |
|---|---|
| `rpa_bots/application/runner.py` | **default**: visible Chrome, long-lived, takes commands (`submit`, `apply_review`, `resume`, `cancel`) from the dashboard |
| `rpa_bots/auto_apply.robot` | same bot driven by reusable Robot keywords (`APPLICATION_RUNNER=robot`) |
| `auto_apply_bot.robot` | original demo that fills the SPA's mock forms (kept unchanged) |

Pipeline implemented by `ApplicationBot`:

`open page → CAPTCHA/login check → verify page → detect form → map fields → fill → upload resume → compose answers → validate → report → (approval | auto-submit) → submit → verify confirmation → save result + screenshots`

Modules: `form_detector` (labels, aria, placeholder, nearby text), `field_mapper` (weighted-signal classifier),
`validation`, `resume_uploader` (direct `send_keys` on the file input — no OS file picker),
`page_guard` (CAPTCHA / login / wrong-page detection), `browser_manager`, `application_logger`,
`backend_client`, `adapters` (per-site bots), `robot_library`.

Supported targets for **one-click**: four bundled public demo pages (`acme_careers`, `northwind_jobs`,
`globex_interns`, `securecorp_demo` — the last has a CAPTCHA and ends as *Blocked*). Internshala and Naukri
have review-first adapters only (login required).

### E. Command-line jobs — 6

| Command | What it does |
|---|---|
| `run_bots [--suite NAME] [--skip-housekeeping]` | run the scrape suites, then housekeeping; starts the API if it is down |
| `schedule_bots --daily HH:MM [--remove]` | register/remove a Windows Scheduled Task running `run_bots.bat` |
| `match_all` | re-run matching for all active profiles |
| `verify_links` | expire dead application links |
| `test_email` | send a test message through the configured SMTP |
| `seed_demo_internships` | create the demo internships for one-click apply |

## How the set evolved

The project grew in layers, each reusing the previous one (order as recorded in the project notes):

1. **Collect** — Internshala internships and a scholarship source posting to `/api/ingest/`; cleaning, dedupe, matching, notifications.
2. **Maintain** — housekeeping suite, `run_bots`, daily scheduling, staff admin panel with bot-run telemetry and SMTP settings.
3. **Resume** — upload + structured keyword extraction (technical/soft skills, summary/projects/experience), then the File Explorer resume bot.
4. **Widen sources** — Indeed, LinkedIn, HelloIntern, Naukri scrapers; the scholarship source moved from *scholars4dev* to *FreshersNow* (India only) — the one retired automation.
5. **Apply (review-first)** — internship matching with a backend score, application workspace, bot runner, field mapping, approval gate, tracker.
6. **Apply (one-click)** — supported-site registry, queue of up to 3, validation, screenshots, blocked status, auto-submit switch, history table, Robot keyword layer.

## Operating the automations

| Task | How |
|---|---|
| Run all scrapers now | `manage.py run_bots` or Admin → Bot Runs |
| Run one | `venv\Scripts\python -m robot --outputdir rpa_bots rpa_bots\internshala_internships.robot` |
| Schedule daily | `manage.py schedule_bots --daily 09:30` |
| Inspect a run | Admin → Bot Runs; `rpa_bots/log.html`; for applications `rpa_bots/application_runs/application_<id>.log` and the application's activity log |
| Add a scraper | new `.robot` + parser function in `site_parsers.py`, register in `SUITES` (`run_bots.py`) |
| Add an application site | see [APPLICATIONS.md](APPLICATIONS.md#test-each-site) / [DEVELOPMENT.md](DEVELOPMENT.md#extending) |

## Reliability and ethics

* Scrapers send data in batches; an **empty batch is rejected** so a broken selector cannot wipe or fake data.
* A failure in one source or one application never stops the others (`run_bots` continues; the application queue advances).
* Bots stop — and never bypass — CAPTCHAs, logins, OTPs and bot checks.
* Application bots fill only what the student's profile/resume supports and never guess consequential answers.
