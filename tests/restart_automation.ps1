$old = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*starshot.automate*turbo120*' }
foreach ($o in $old) {
  Write-Output "killing pid=$($o.ProcessId)"
  Stop-Process -Id $o.ProcessId -Force -ErrorAction SilentlyContinue
}
Start-Sleep -Seconds 2
$p = Start-Process -FilePath 'python' -ArgumentList '-m','starshot.automate','--live','--pace','turbo120','--reported-task-seconds','120' -WorkingDirectory 'D:\Sarthak\Coding\My Codes\Vibe-coding\quality-analyst-automation' -WindowStyle Hidden -PassThru
Write-Output "RESTARTED pid=$($p.Id)"
