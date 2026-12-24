Get-CimInstance Win32_Process -Filter "Name='brave.exe'" | ForEach-Object {
  Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
}
Start-Sleep -Seconds 4
$exe = 'C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe'
$args = @('--remote-debugging-port=9222','--user-data-dir=C:\Users\umesh\AppData\Local\BraveSoftware\Brave-Browser\User Data','--profile-directory=Profile 7','--restore-last-session','--disable-background-timer-throttling','--disable-renderer-backgrounding','--disable-backgrounding-occluded-windows')
$ok = $false
for ($i = 0; $i -lt 5 -and -not $ok; $i++) {
  Start-Process $exe -ArgumentList $args
  for ($j = 0; $j -lt 8; $j++) {
    Start-Sleep -Seconds 2
    $listen = Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object LocalPort -eq 9222
    if ($listen) { $ok = $true; break }
    $flagged = @(Get-CimInstance Win32_Process -Filter "Name='brave.exe'" | Where-Object { $_.CommandLine -like '*remote-debugging-port=9222*' })
    if ($flagged.Count -eq 0) { break }
  }
  if (-not $ok) {
    Get-CimInstance Win32_Process -Filter "Name='brave.exe'" | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Seconds 3
  }
}
if ($ok) { Write-Output ("LISTENING attempt " + ($i+1)) } else { Write-Output "FAILED to get 9222 listening" }
$main = Get-CimInstance Win32_Process -Filter "Name='brave.exe'" | Where-Object { $_.CommandLine -notlike '*--type=*' } | Select-Object -First 1 -ExpandProperty CommandLine
Write-Output ("main cmdline: " + $main)
