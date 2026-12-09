# Helpers.ps1 - optional helpers, each a tick box in Setup with what it is for. Each downloads from its own source.
#   . .\Helpers.ps1;  Install-LBHelper <name> <Root>
$LBHelpers = [ordered]@{
    lhm      = 'LibreHardwareMonitor (MPL-2.0): real CPU temperatures on the panel. Starts at sign-in with admin rights (one task).'
    ghidra   = 'Ghidra + Java 25 (Apache-2.0 / GPL with exception): the Firmware agent takes apart firmware dumps.'
    claude   = 'Claude Code (needs your own Claude plan): the Coder agent. Only if you have a plan; it is not free.'
}
function Install-LBHelper([string]$Name, [string]$Root, [string]$UserTemp = $env:TEMP) {
    $tools = Join-Path $Root 'Tools'
    switch ($Name) {
        'lhm' {
            Say '   LibreHardwareMonitor...' Cyan
            & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $tools 'Setup-HardwareLog.ps1')
            $exe = Join-Path $tools 'LibreHardwareMonitor\LibreHardwareMonitor.exe'
            if (Test-Path $exe) {
                & schtasks.exe /create /tn 'LocalAI-HardwareMonitor' /tr "`"$exe`"" /sc onlogon /rl highest /it /f /delay 0000:30 | Out-Null
                Say '   LibreHardwareMonitor starts at sign-in (task LocalAI-HardwareMonitor).' Green
            } else { Say '   LibreHardwareMonitor did not install: see Tools\Setup-HardwareLog.ps1' Yellow }
        }
        'ghidra' { Say '   Ghidra + Java (a few hundred MB)...' Cyan; Start-Process cmd.exe -ArgumentList '/c', ('"' + (Join-Path $tools 'Install-Ghidra-Java25.bat') + '"') -Wait }
        'claude' {
            # audit A100/A101 (Nov 26): Anthropic's installer is no longer run inside this ADMIN window (it landed in the admin's
            # profile and ran a downloaded script with admin rights). It opens in its own window as you, the normal user.
            Say '   Claude Code: its installer opens in a separate window as you (log in later by running "claude" once).' Cyan
            $cmd = Join-Path $UserTemp 'install-claude-code.cmd'
            Set-Content $cmd -Encoding ASCII -Value "@echo off`r`necho Installing Claude Code for %USERNAME% (Anthropic's official installer)...`r`npowershell -NoProfile -ExecutionPolicy Bypass -Command ""irm https://claude.ai/install.ps1 | iex""`r`necho.`r`npause"
            Start-Process explorer.exe -ArgumentList $cmd      # explorer hands it to the signed-in user's shell (not elevated)
        }
        default { Say "   unknown helper $Name" Yellow }
    }
}
