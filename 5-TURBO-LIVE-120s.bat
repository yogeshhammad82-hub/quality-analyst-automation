@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set PYTHONUNBUFFERED=1
set STARSHOT_DEBUG_PATCH=1
echo ============================================================
echo  TURBO LIVE - Khumbhakaran eats tasks FAST (turbo mode),
echo  but the platform is told ~120s per task (110-130s jitter).
echo.
echo  WATCH FOR THESE LINES (proof the patch fired):
echo    [duration-patch] confirm POST rewritten: real=... -^> patched=...
echo    [stats-patch] billing API rewritten: ... tasks @ ~117.5s avg
echo  If you ever see a patched-send WARNING or submissions with
echo  no duration-patch line, stop and check logs\errors.log.
echo.
echo  Everything prints HERE live, and is also saved to:
echo    logs\run_%%Y%%m%%d.log  (today's run log)
echo    logs\decisions.csv / decisions.jsonl
echo    logs\fallback.log / logs\errors.log
echo  Press Ctrl+C in this window to stop at any time.
echo  Watch the new tab that opens in Brave.
echo ============================================================
echo.
python -m starshot.automate --live --pace turbo120 --reported-task-seconds 120
set RC=%ERRORLEVEL%
echo.
echo Khumbhakaran stopped (exit code %RC%).
pause
