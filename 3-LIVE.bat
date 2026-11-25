@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
echo ============================================================
echo  STEP 3 - LIVE (fully automatic: reads, translates, rates,
echo  clicks and SUBMITS every task). ~120s per task.
echo  Press Ctrl+C in this window to stop at any time.
echo  Watch the new tab that opens in Brave.
echo ============================================================
echo.
python -m starshot.automate --live
echo.
pause
