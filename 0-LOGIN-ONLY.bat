@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
echo ============================================================
echo  LOGIN HELPER - opens Starshot in your Brave and just WAITS
echo  for you to finish Apple ID + phone OTP. No task processing.
echo  When a task is visible, it tells you and exits; the tab stays
echo  open. THEN run 3-LIVE.bat to start working.
echo ============================================================
echo.
python -u -m starshot.login_helper
echo.
pause
