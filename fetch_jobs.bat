@echo off
REM Fetch new student positions from the watched companies.
REM Run it every morning with Windows Task Scheduler (see README).
cd /d "%~dp0"
call venv\Scripts\activate
python manage.py fetch_jobs >> fetch_jobs.log 2>&1
