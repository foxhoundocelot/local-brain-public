# Gemini-Mailbox.ps1 - lets Claude (in the cloud) ask Gemini (on this PC) to do things Claude can't reach:
# run checks on the Dell, read files/logs here, look at Blender through Blender MCP.
#
#   Claude drops a question in  C:\LocalAI\Ask-Gemini\in\<name>.txt
#   this script runs Gemini on it (agy --print) and saves the answer to  C:\LocalAI\Ask-Gemini\out\<name>.txt
#
# SAFETY: NO auto-approval - it reads files and uses Blender tools you've "always allowed". It is told not to run shell
# commands (agy's headless mode can't safely allow only some of them); editing files or running commands is refused.
# Nobody is watching these runs, so they stay read-only. Started at login by Launch-All; close its window to stop.
$box  = 'C:\LocalAI\Ask-Gemini'
$in   = "$box\in"; $out = "$box\out"; $done = "$in\done"
$log  = "$box\Mailbox-Log.txt"
New-Item -ItemType Directory -Force -Path $in, $out, $done | Out-Null
$Host.UI.RawUI.WindowTitle = 'Gemini mailbox'
# Dec 8: a sign of life for the panel (Logs\heartbeat\mailbox.json); an answer can take 15 min, so quiet after 20
if (Test-Path (Join-Path $PSScriptRoot 'heartbeat.ps1')) { . (Join-Path $PSScriptRoot 'heartbeat.ps1') } else { function Write-Heartbeat { } }
function Say($m) { $l = "$(Get-Date -Format 'MM-dd HH:mm:ss')  $m"; Write-Host $l; Add-Content $log $l }

$agy = (Get-Command agy -ErrorAction SilentlyContinue).Source
if (-not $agy) { $agy = @("$env:LOCALAPPDATA\agy\bin\agy.exe", "$env:LOCALAPPDATA\Antigravity\agy.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1 }
if (-not $agy) { Say "agy (Gemini) not found - mailbox not started"; Start-Sleep 30; exit 1 }

$mutex = New-Object System.Threading.Mutex($false, 'Global\LocalAI-GeminiMailbox')
if (-not $mutex.WaitOne(0)) { Say "Mailbox already running"; exit }

$preamble = @"
[Message from Claude, the AI assistant working with the owner of this PC from the cloud. Claude can't run commands or read files
on this PC, so it is asking you. Read C:\LocalAI\AGENTS.md if you need context. Only read and inspect - do not change,
delete, install or update anything (especially never touch drivers).
DO NOT RUN ANY SHELL COMMANDS - in this mode every command is refused and your whole answer is lost. Use only your
file-reading/search tools and these Blender tools: get_scene_info, get_object_info, get_viewport_screenshot,
get_addon_status (others, like execute_blender_code, are refused). Where Claude would need a command, read the log instead:
  GPU temps/power/load every second: C:\LocalAI\Logs\GPU-Watch-Log.csv (previous runs: GPU-Watch-Log-prev1..3.csv)
  Crash/hardware errors: C:\LocalAI\Logs\Crash-Check.txt   Driver/GPU check: C:\LocalAI\Logs\GPU-Check.txt
  Asset queue: C:\LocalAI\Queue\Queue-Log.txt   Auto-start: C:\LocalAI\Tools\Launch-All-Log.txt
One exception to read-only: when Claude asks for a picture, generate it with your image tool. It saves into your own
folder - that is fine, the mailbox copies it out afterwards. Just report the file name(s) you made, in order.
If something truly needs a command or a change, say exactly what and why instead of doing it.
Answer concisely with the facts Claude asked for; include exact numbers, paths and error text.]

"@

# Gemini's image tool always saves into its own folder (.gemini\antigravity-cli\brain\<id>\) and it has no way to
# copy a binary file without shell commands, so the mailbox copies new pictures into out\ itself.
function Collect-Pictures($since, $prefix) {
    $brain = Join-Path $env:USERPROFILE '.gemini\antigravity-cli\brain'
    if (-not (Test-Path $brain)) { Say "  (no Gemini picture folder at $brain)"; return @() }
    $made = @()
    Get-ChildItem $brain -Recurse -File -Force -ErrorAction SilentlyContinue | Where-Object { $_.Extension -match '^\.(jpe?g|png|webp)$' } |
        Where-Object { $_.LastWriteTime -gt $since } | Sort-Object LastWriteTime | ForEach-Object {
            $dest = Join-Path $out ("{0}__{1}" -f $prefix, $_.Name)
            if (-not (Test-Path $dest)) { Copy-Item $_.FullName $dest; $made += $dest }
        }
    return $made
}
$late = Collect-Pictures (Get-Date).AddHours(-24) 'earlier'     # catch-up for pictures made before this fix
if ($late) { Say ("Copied {0} earlier picture(s) to out" -f @($late).Count) }

Say "Gemini mailbox running - watching $in"
$me = $PSCommandPath; $myTime = (Get-Item $me).LastWriteTime
while ($true) {
    # if Claude updated this script, restart with the new version
    if ((Get-Item $me).LastWriteTime -ne $myTime) {
        Say "Script updated - restarting"; $mutex.ReleaseMutex()
        Start-Process powershell.exe -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$me`"" -WindowStyle Minimized
        exit
    }
    foreach ($f in Get-ChildItem $in -Filter *.txt -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime) {
        Start-Sleep 2   # let the file finish arriving
        $ask = Get-Content $f.FullName -Raw
        Write-Heartbeat 'mailbox' 'answering' -QuietAfter 1200
        Say "Question: $($f.Name)"
        $t0 = Get-Date
        Push-Location 'C:\LocalAI'
        # Windows PowerShell splits a native argument at embedded double quotes, which made agy reject the prompt
        $prompt = ($preamble + $ask) -replace '"', "'"
        $answer = & $agy --print $prompt --print-timeout 15m --output-format text --settings "$box\mailbox-settings.json" 2>&1 | Out-String
        $code = $LASTEXITCODE
        Pop-Location
        $got = Collect-Pictures $t0 ([IO.Path]::GetFileNameWithoutExtension($f.Name))
        if ($got) { $answer += "`r`n[Mailbox: pictures Gemini made were copied to $out :`r`n  " + ($got -join "`r`n  ") + "]`r`n" }
        $hdr = "Asked: $($f.Name)   Answered: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')   Took: {0:N0} s   Exit code: $code`r`n`r`n" -f ((Get-Date) - $t0).TotalSeconds
        Set-Content "$out\$($f.Name)" ($hdr + $answer) -Encoding UTF8
        Move-Item $f.FullName "$done\$($f.Name)" -Force
        Say ("  answered in {0:N0} s (exit code $code)" -f ((Get-Date) - $t0).TotalSeconds)
    }
    Write-Heartbeat 'mailbox' 'watching' -EveryS 10 -QuietAfter 1200
    Start-Sleep 10
}
