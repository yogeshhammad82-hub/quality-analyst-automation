$procs = Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' }
foreach ($p in $procs) {
  Write-Output "PID=$($p.ProcessId) START=$($p.CreationDate)"
  Write-Output "CMD=$($p.CommandLine)"
  Write-Output "---"
}
