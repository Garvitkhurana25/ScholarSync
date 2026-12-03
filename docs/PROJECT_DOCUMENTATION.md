# ScholarSync
### Automated Internship & Scholarship Discovery, Matching and Application Platform

*Project documentation*


## 1. Introduction

ScholarSync is a web platform that automates the whole journey of finding and applying for internships and scholarships. Software robots (RPA bots built with Robot Framework and Selenium) visit job and scholarship websites every day, collect the listings and send them to a Django backend. The backend cleans the data, removes duplicates, compares each listing with the student's profile and resume, and alerts the student on the dashboard and by email.

The project then goes one step further than an alert system: a student can select a matching internship and let ScholarSync prepare the application. A visible browser opens the application form, fills it using the student's profile and resume, uploads the resume, checks the form for mistakes and - after the student's approval, or automatically if the student chooses - submits it. Every attempt is logged, screenshotted and stored in an application history.

The platform has three parts: an RPA layer (10 Robot Framework suites plus a Python application runner), a Django REST backend, and a React single-page application.


## 2. Problem Statement

Students looking for internships and scholarships face the same problems:

- Opportunities are scattered across many websites, and checking each one every day is slow and easy to forget.
- Most listings are not relevant to a particular student, so a lot of time is lost reading unsuitable ones.
- Deadlines are missed because there is no single place that alerts the student when a suitable listing appears.
- Applying means typing the same personal details, education and skills into a different form on every website, and uploading the same resume again each time.
- Repetitive form filling is error-prone (wrong email, missing required field, wrong resume), and there is no record of what was sent to whom.

ScholarSync solves this by automating discovery, relevance matching, alerting and the repetitive part of applying - while keeping the student in control of anything that matters.


## 3. Objectives

1. **Automate data collection** - collect internship and scholarship listings from six sources (Internshala, Indeed, LinkedIn, HelloIntern, Naukri, FreshersNow) with RPA bots and store them cleaned and de-duplicated.
2. **Match opportunities to the student** - use the student's profile and the skills extracted from their resume to compute a match score, show matched and missing skills, and send alerts (dashboard + email) only for new matches.
3. **Reduce application effort** - read personal details from the resume automatically, and fill and submit public application forms with one click, including uploading the resume and answering common questions using only facts from the student's profile.
4. **Keep the student in control and the process safe** - never guess consequential answers, never bypass CAPTCHAs or logins, validate every form before submitting, and offer a "require confirmation" switch.
5. **Make every automation traceable** - keep an application history with status, confirmation message, activity log and screenshots, and give staff an admin panel with bot-run statistics and failure diagnostics.


## 4. Tools and Technologies Used


### 4.1 Technology stack

| Layer | Technology | Used for |
|---|---|---|
| RPA / automation | Robot Framework 7, SeleniumLibrary, Selenium 4 (Chrome), RequestsLibrary | scrapers, housekeeping, resume bot, application bot |
| Backend | Python 3.14, Django 6, Django REST Framework 3.17 | REST API, models, business logic, session authentication, admin panel |
| Database | SQLite (Django ORM) | opportunities, profiles, alerts, applications, logs |
| Frontend | React 19, Vite 8, React Router 7, Tailwind CSS 4 | single-page application: dashboard, profile, internships, applications, admin |
| Resume parsing | pypdf, python-docx (pdfplumber for a legacy endpoint) | text, skills, contact details and education extraction |
| HTTP | requests, robotframework-requests | bot-to-backend communication, link verification |
| Windows integration | ctypes (Win32), Windows Task Scheduler | File Explorer resume bot, daily scheduling |
| Testing and quality | Django TestCase, unittest with headless Chrome, Vitest + Testing Library, ESLint | unit, integration, browser and UI tests; linting |


### 4.2 Automations in the project

| Group | Automation | Count |
|---|---|---|
| Data collection (Robot suites) | Internshala, Indeed, LinkedIn, HelloIntern, Naukri (internships); FreshersNow (scholarships) | 6 |
| Housekeeping (Robot suite) | Re-match students and verify application links | 1 |
| Resume (Robot suite) | Fetch the newest resume through Windows File Explorer and upload it | 1 |
| Applying (Robot suites) | auto_apply.robot (one-click apply) and auto_apply_bot.robot (original mock-form demo) | 2 |
| Applying (Python) | Application runner - same bot as auto_apply.robot, used by default | 1 |
| Command-line jobs | run_bots, schedule_bots, match_all, verify_links, test_email, seed_demo_internships | 6 |

In total there are 10 active Robot Framework suites and 1 Python runner. One further scraper (scholars4dev) was built earlier and later retired when the scholarship source was changed to FreshersNow.


## 5. Process / Workflow


### 5.1 End-to-end flow

- **Collection:** Websites, then the RPA scrapers, then the /api/ingest/ endpoint, then cleaning and de-duplication, and finally the database.
- **Matching and alerts:** The student's resume is parsed for skills and contact details, listings are matched against it, and the student receives alerts on the dashboard and by email.
- **Applying:** The student picks an internship, uses the application workspace or one-click apply, the browser automation fills and submits the form, and the result is stored in the application history.


### 5.2 Step-by-step

1. **Collect.** Each Robot Framework scraper opens its website in Chrome (FreshersNow is read over HTTP), parses the listing cards and posts a batch to `POST /api/ingest/`. Empty batches are rejected so a broken selector cannot corrupt the data.
2. **Clean and store.** The backend normalises text, URLs, dates and types, rejects invalid records, de-duplicates on the application link and records each scraper run (found / saved / duplicates / errors).
3. **Build the student profile.** The student uploads a resume or lets the Resume bot fetch the newest one from a folder. The parser extracts technical and soft skills, project and experience keywords, and contact details (name, phone, email, city, LinkedIn, GitHub, degree, university, graduation year) which fill the blank profile fields automatically.
4. **Match and alert.** Each new listing is compared with every profile. A match creates a dashboard alert and an email. When a resume is re-run, only new matches are alerted, read alerts stay read, and alerts that no longer apply are cleared.
5. **Score.** For internships the backend computes a resume match percentage with matched and missing skills.
6. **Apply.** The student chooses either "Apply with ScholarSync" (review-first, any website) or "Apply Automatically" (one click, up to three internships, public forms only).
7. **Automate the form.** A visible Chrome window opens the page, checks for CAPTCHA or login (and stops if found), verifies it is the intended page, detects the form, maps each field to the student's data by label, placeholder, aria-label, name and type, fills it, uploads the resume and composes answers to common questions from the profile and resume only.
8. **Validate.** Required fields, e-mail and phone format, resume attachment and selections are checked in the live page. Anything that cannot be filled safely marks the application "Needs Review" and nothing is submitted.
9. **Submit.** With "Require confirmation" on, the student reviews and approves the submit. With it off, a complete form is submitted automatically. The bot then verifies the confirmation message.
10. **Record.** The result, confirmation text, what was submitted, screenshots (before form, form filled, submission result, error) and a structured activity log are saved and shown in the application history.


### 5.3 Application statuses

| Status | Meaning |
|---|---|
| Draft / Queued | created, or waiting its turn in the one-click queue |
| Running | the bot is working on it |
| Needs Review | a required field could not be answered safely - the student must act |
| Ready | form complete, waiting for the student's approval |
| Submitted | the website confirmed the application |
| Failed | an error occurred; the reason is stored and Retry is available |
| Blocked | CAPTCHA, login or a bot check was found - the bot stops and never bypasses it |
| Withdrawn | cancelled by the student |


### 5.4 Safety rules built into the workflow

- A submitted application is never submitted again (one application per student and internship, enforced in the database).
- Consent boxes, sensitive questions and consequential answers (salary, relocation, notice period, years of experience) are never guessed.
- No invented data: answers use only facts from the profile and resume.
- CAPTCHAs, logins, OTPs and bot protection are never solved or bypassed.
- One-click apply is limited to an allow-list of public forms and to three applications at a time, processed one after another.
- A failure in one application never stops the others.


## 6. Implementation

The screenshots below were captured from the running application using the project owner's own account and real data (real scraped opportunities, the real resume, real applications and bot-run history).


### 6.1 Login

![Figure 1 - Login page (session-based authentication).](screenshots/01_login.png)
*Figure 1 - Login page (session-based authentication).*


### 6.2 Dashboard and one-click "Automatic Applications"

The dashboard shows the number of collected opportunities and the Automatic Applications panel. Each card shows the internship, company, supported website, resume used, match score and status. The two switches control Auto Apply and "Require confirmation before submit".

![Figure 2 - Dashboard with the Automatic Applications panel.](screenshots/02_dashboard_auto_apply.png)
*Figure 2 - Dashboard with the Automatic Applications panel.*


### 6.3 Profile - details filled from the resume

Phone, city, graduation year, GitHub and LinkedIn were read from the resume automatically. The student can add saved answers to common questions; they are used only if the form asks and are never written by the system.

![Figure 3 - Profile with application details and saved answers.](screenshots/03_profile_details.png)
*Figure 3 - Profile with application details and saved answers.*


### 6.4 Resume handling

The resume can be fetched from a folder by the Resume bot (File Explorer automation) or uploaded manually. Skills and keywords extracted from it drive matching and are editable. "Fill details from resume" re-reads the stored file.

![Figure 4 - Resume fetch/upload, auto-fill and extracted keywords.](screenshots/04_profile_resume_section.png)
*Figure 4 - Resume fetch/upload, auto-fill and extracted keywords.*


### 6.5 Internship matches

Internships relevant to the resume are listed with a backend-computed match percentage, skills, source and posting date. "Apply with ScholarSync" opens the application workspace.

![Figure 5 - Internship matches scored against the resume.](screenshots/05_internship_matches.png)
*Figure 5 - Internship matches scored against the resume.*


### 6.6 Alerts

![Figure 6 - Alerts for newly matching opportunities (read and unread).](screenshots/06_alerts.png)
*Figure 6 - Alerts for newly matching opportunities (read and unread).*


### 6.7 Application history

Every application is listed with internship, company, website, applied date, resume, status, confirmation message and actions. Search, status, source, date and sort controls help to find an application; Retry is shown for failed or blocked ones.

![Figure 7 - Application history table.](screenshots/07_application_history.png)
*Figure 7 - Application history table.*


### 6.8 A completed one-click application

The detail page of a submitted application shows the resume match with matched and missing skills, the candidate data used, the answers composed from the profile and resume, every detected form field with its mapping and confidence, exactly what was submitted, the confirmation message, and the screenshots taken by the bot.

![Figure 8 - Submitted application: match, candidate data, form fields, submitted values and screenshots.](screenshots/08_application_submitted_detail.png)
*Figure 8 - Submitted application: match, candidate data, form fields, submitted values and screenshots.*


### 6.9 What the bot did in the browser

These screenshots were captured by the bot itself during the run and are stored with the application.

![Figure 9 - before_form: the empty public application form.](screenshots/11_bot_before_form.png)
*Figure 9 - before_form: the empty public application form.*

![Figure 10 - form_filled: fields filled and resume uploaded, before submitting.](screenshots/11_bot_form_filled.png)
*Figure 10 - form_filled: fields filled and resume uploaded, before submitting.*

![Figure 11 - submission_result: the website's confirmation page.](screenshots/11_bot_submission_result.png)
*Figure 11 - submission_result: the website's confirmation page.*


### 6.10 Review before submission

When a required field cannot be answered safely (here a Yes/No question), the application stops as "Needs Review". The student answers it, and only then is the form submitted.

![Figure 12 - Application that needed review, then submitted.](screenshots/09_application_globex_detail.png)
*Figure 12 - Application that needed review, then submitted.*


### 6.11 Failure handling

![Figure 13 - A failed application with its reason and a Resume/Retry option.](screenshots/10_application_failed.png)
*Figure 13 - A failed application with its reason and a Resume/Retry option.*


### 6.12 Security verification - Blocked

A page with a CAPTCHA ends the run as Blocked with the reason "Human/security verification required". The bot stops and does not try to bypass it.

![Figure 14 - Blocked application (CAPTCHA detected).](screenshots/12_application_blocked.png)
*Figure 14 - Blocked application (CAPTCHA detected).*


### 6.13 Admin panel

Staff can see collected-data statistics and every scraper run (found, saved, duplicates, errors), and application statistics by status and source. Candidate details are hidden from the admin view; only statuses, errors and the value-free activity log are shown.

![Figure 15 - Admin overview with data statistics and bot-run telemetry.](screenshots/13_admin_overview_botruns.png)
*Figure 15 - Admin overview with data statistics and bot-run telemetry.*

![Figure 16 - Admin application statistics, top sources and recent applications.](screenshots/14_admin_applications.png)
*Figure 16 - Admin application statistics, top sources and recent applications.*


## 7. Testing and Results

| Area | Tests | What is covered |
|---|---|---|
| Backend (Django) | 147 | ingest, matching, resume parsing, alerts, application API, permissions, state machine, one-click queue, retry, blocked status, screenshots, answer generation, admin API |
| RPA (unittest + headless Chrome) | 59 | field mapping, validation, form detection, resume upload, submission detection, error handling, runner state handling, on mock HTML forms |
| Frontend (Vitest) | 11 | Auto Apply button, application status, history table, error display, Retry button |

In total 206 Python tests and 11 frontend tests pass, and ESLint reports no problems. No automated test depends on a live website.

Results from real use: the scrapers collected 476 opportunities (468 active) from Internshala, Indeed, LinkedIn, FreshersNow and the demo sources. One-click applications were submitted automatically to the demo company career pages with the confirmation verified and stored, one application was stopped for review, and one CAPTCHA page was correctly reported as Blocked.


## 8. Conclusion and Future Scope

ScholarSync shows a complete RPA workflow: scrape, clean, match, alert, prepare, validate, submit, verify and record - with safety rules that keep the student in control. The one-click automation runs on public forms only; the demonstration pages belong to fictional companies, so testing never sends data to a real employer.

- Add more verified public application forms to the supported-site list.
- Replace SQLite and the development server with PostgreSQL and a production server; move the in-process launcher to a task queue.
- Real-time status updates (WebSockets) and encrypted storage of the SMTP password.
- Continuous integration running the backend, bot and frontend tests on every change.

Further documentation: README.md, docs/ARCHITECTURE.md, docs/AUTOMATIONS.md, docs/API.md, docs/DEVELOPMENT.md and docs/APPLICATIONS.md.
