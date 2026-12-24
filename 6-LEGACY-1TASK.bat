@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set PYTHONUNBUFFERED=1
echo ============================================================
echo  LEGACY 1-TASK EXPERIMENT (run on a task day, queue empty
echo  BEFORE the first task if possible). It will:
echo    1. record the server baseline for today (raw ClickHouse)
echo    2. launch Khumbhakaran in turbo mode with oldBroker=true
echo       for exactly ONE task (legacy /annotations/submit path)
echo    3. wait for that submission, then delta-probe the server
echo    4. print a verdict: legacy wins / legacy ignored /
echo       legacy invisible to billing / inconclusive
echo  Keep the debug Brave + Starshot tab open. Ctrl+C aborts.
echo ============================================================
echo.
python tests/probe_legacy_once.py
set RC=%ERRORLEVEL%
echo.
echo Legacy experiment finished (exit code %RC%).
pause
