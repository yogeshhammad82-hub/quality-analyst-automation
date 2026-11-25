@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
echo ============================================================
echo  STEP 1 - DUMP ONLY (reads the page, saves a screenshot,
echo  clicks NOTHING, submits NOTHING). Run this first to check
echo  extraction works. Watch the new tab that opens in Brave.
echo ============================================================
echo.
python -m starshot.automate --dump-only
echo.
pause
