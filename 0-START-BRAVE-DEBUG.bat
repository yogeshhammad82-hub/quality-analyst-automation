@echo off
chcp 65001 >nul
echo Starting Brave WITH remote debugging enabled (port 9222).
echo Your normal profile, bookmarks and logins are used -- nothing is reset.
echo (The automation also does this by itself if Brave isn't running.)
echo.
start "" "C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe" --remote-debugging-port=9222 --user-data-dir="C:\Users\umesh\AppData\Local\BraveSoftware\Brave-Browser\User Data" --profile-directory="Profile 7" --restore-last-session --disable-background-timer-throttling --disable-renderer-backgrounding --disable-backgrounding-occluded-windows
