@echo off
REM Double-click to start JobFit Tracker and open it in the browser.
cd /d "%~dp0"
call venv\Scripts\activate
REM Open the browser after 3 seconds, when the server is ready
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:8000/"
python manage.py runserver
