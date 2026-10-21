@echo off
REM Runs all ScholarSync RPA scrape suites (then housekeeping).
REM Used directly or by the scheduled task (see: manage.py schedule_bots).
cd /d "%~dp0"
venv\Scripts\python.exe manage.py run_bots
