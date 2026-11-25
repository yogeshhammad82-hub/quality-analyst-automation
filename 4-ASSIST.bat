@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
echo ============================================================
echo  ASSIST MODE - the tool reads, translates, rates and CLICKS
echo  the answers it chose; then it waits for YOU to press Enter
echo  to Submit each task (type s + Enter to skip a task).
echo  Safest middle ground between dry-run and full live mode.
echo  Watch the new tab that opens in Brave.
echo ============================================================
echo.
python -m starshot.automate --assist
echo.
pause
