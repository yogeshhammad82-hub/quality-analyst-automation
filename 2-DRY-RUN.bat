@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
echo ============================================================
echo  STEP 2 - DRY RUN (translates, rates, clicks the radios,
echo  but does NOT press Submit). Good for checking accuracy.
echo  Watch the new tab that opens in Brave.
echo ============================================================
echo.
python -m starshot.automate --dry-run --max-tasks 5
echo.
pause
