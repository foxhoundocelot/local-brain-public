# Check-Crash.ps1 - saves Windows' crash records from the last 2 days to Desktop\Crash-Check.txt so Claude can
# read them: unexpected shutdowns (Kernel-Power 41 - BugcheckCode 0 means the power was cut, anything else is a
# blue screen), blue-screen reports, hardware (WHEA) errors and NVIDIA driver (nvlddmkm) errors.
New-Item -ItemType Directory -Force -Path C:\LocalAI\Logs | Out-Null
$out = "C:\LocalAI\Logs\Crash-Check.txt"
$since = (Get-Date).AddDays(-2)
$ev = Get-WinEvent -FilterHashtable @{ LogName = 'System'; StartTime = $since } -ErrorAction SilentlyContinue | Where-Object {
    ($_.ProviderName -eq 'Microsoft-Windows-Kernel-Power' -and $_.Id -eq 41) -or
    ($_.ProviderName -eq 'Microsoft-Windows-WER-SystemErrorReporting') -or
    ($_.ProviderName -like '*WHEA*') -or
    ($_.ProviderName -eq 'nvlddmkm') -or
    ($_.ProviderName -eq 'EventLog' -and $_.Id -in 6005, 6006, 6008)
}
$lines = foreach ($e in ($ev | Sort-Object TimeCreated)) {
    $extra = ''
    if ($e.Id -eq 41 -and $e.ProviderName -like '*Kernel-Power*') {
        $x = [xml]$e.ToXml()
        $bc = ($x.Event.EventData.Data | Where-Object Name -eq 'BugcheckCode').'#text'
        $pb = ($x.Event.EventData.Data | Where-Object Name -eq 'PowerButtonTimestamp').'#text'
        $extra = "  [BugcheckCode=$bc  PowerButton=$pb]"
    }
    $msg = ($e.Message -replace '\s+', ' ')
    if ($msg.Length -gt 300) { $msg = $msg.Substring(0, 300) }
    '{0}  {1}  id {2}{3}  {4}' -f $e.TimeCreated.ToString('MM-dd HH:mm:ss'), $e.ProviderName, $e.Id, $extra, $msg
}
Set-Content $out ("Crash check " + (Get-Date))
Add-Content $out $lines
Get-Content $out | Select-Object -Last 30
Write-Host ""
Write-Host "Saved to $out - tell Claude."
Read-Host "Press Enter to close"
