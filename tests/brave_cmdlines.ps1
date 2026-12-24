Get-CimInstance Win32_Process -Filter "Name='brave.exe'" | ForEach-Object {
  Write-Output ("PID=" + $_.ProcessId + " CMD=" + ($_.CommandLine -replace '\s+', ' ').Substring(0, [Math]::Min(240, ($_.CommandLine -replace '\s+',' ').Length)))
}
