# Setup package fixes (A100, A101), on temp files only - nothing is installed, no registry or environment is written.
# Run: powershell -NoProfile -ExecutionPolicy Bypass -File Tools\tests\security-nov26\t_setup.ps1
$ErrorActionPreference = 'Stop'
$S = Join-Path $PSScriptRoot '..\..\setup-fixes-nov26\setup' | Resolve-Path
$script:Results = @()
function Ok($name, $cond, $extra = '') { $script:Results += [bool]$cond; Write-Host ($(if ($cond) { 'PASS ' } else { 'FAIL ' }) + $name + $(if ($extra) { "  $extra" })) }
function Say($m, $c = 'Gray') { }
. (Join-Path $S 'Engines.ps1')

# every script parses
foreach ($f in Get-ChildItem $S -Filter *.ps1) {
    $e = $null; [void][System.Management.Automation.Language.Parser]::ParseFile($f.FullName, [ref]$null, [ref]$e)
    Ok "parses: $($f.Name)" (-not $e) ($e | Select-Object -First 1)
}

# A100: Get-File - checksum, fresh temp name, leftovers ignored
$t = Join-Path $env:TEMP ('lbt-setup-' + [guid]::NewGuid().ToString('N').Substring(0, 8)); New-Item -ItemType Directory $t | Out-Null
$src = Join-Path $t 'src.bin'; [IO.File]::WriteAllBytes($src, [byte[]](1..200 | ForEach-Object { $_ % 256 }))
$url = 'file:///' + ($src -replace '\\', '/')
$sha = (Get-FileHash $src -Algorithm SHA256).Hash.ToLower()
$d1 = Join-Path $t 'a.bin'
Ok 'A100: right checksum -> file in place' ((Get-File $url $d1 "sha256:$sha") -and (Get-FileHash $d1).Hash.ToLower() -eq $sha)
$d2 = Join-Path $t 'b.bin'
Ok 'A100: wrong checksum -> refused, nothing left' (-not (Get-File $url $d2 ('0' * 64)) -and -not (Test-Path $d2) -and -not (Get-ChildItem $t -Filter 'b.bin*'))
$d3 = Join-Path $t 'c.bin'; Set-Content ($d3 + '.part') 'JUNK-LEFTOVER'; Set-Content $d3 'OLD'
Ok 'A100: a leftover .part / old file is not resumed into the result' ((Get-File $url $d3 $sha) -and (Get-FileHash $d3).Hash.ToLower() -eq $sha)
Ok 'A100: no .dl temp files left behind' (-not (Get-ChildItem $t -Filter '*.dl'))
Ok 'A100: failed download returns false' (-not (Get-File ('file:///' + ($t -replace '\\', '/') + '/missing.bin') (Join-Path $t 'd.bin')))
$e = Get-Content (Join-Path $S 'Engines.ps1') -Raw
Ok 'A100: no curl -C - resume and no fixed %TEMP% names' ($e -notmatch '-C -' -and $e -notmatch 'Join-Path \$env:TEMP \$a\.name')
Ok 'A100: llama.cpp uses the GitHub asset digest + its own address' ($e -match '\[string\]\$a\.digest' -and $e -match 'releases/download/\*')
Ok 'A100: chat model uses the Hugging Face LFS sha256' ($e -match 'blobs=true' -and $e -match 'lfs\.sha256')
$h = Get-Content (Join-Path $S 'Helpers.ps1') -Raw
Ok 'A100/A101: Claude installer not run inside the admin window' ($h -notmatch 'Invoke-Expression' -and $h -match 'explorer\.exe -ArgumentList \$cmd')
$lhm = Get-Content (Join-Path $PSScriptRoot '..\..\Setup-HardwareLog.ps1') -Raw
Ok 'A100: LibreHardwareMonitor checked against the GitHub digest, fresh temp' ($lhm -match '\$asset\.digest' -and $lhm -match 'lb-lhm-')

# A101: the real user's facts are passed and used
function Params($file) { $ast = [System.Management.Automation.Language.Parser]::ParseFile((Join-Path $S $file), [ref]$null, [ref]$null); $ast.ParamBlock.Parameters | ForEach-Object { $_.Name.VariablePath.UserPath } }
foreach ($f in 'Install-Hub.ps1', 'Install-Node.ps1') {
    $p = Params $f
    Ok "A101: $f takes the user's account, SID and folders" ((@('User', 'UserSid', 'UserProfile', 'UserLocalAppData', 'UserTemp') | Where-Object { $p -notcontains $_ }).Count -eq 0)
}
Ok 'A101: Uninstall.ps1 takes the user SID / Desktop / Startup' ((@('UserSid', 'UserDesktop', 'UserStartup') | Where-Object { (Params 'Uninstall.ps1') -notcontains $_ }).Count -eq 0)
$hub = Get-Content (Join-Path $S 'Install-Hub.ps1') -Raw; $node = Get-Content (Join-Path $S 'Install-Node.ps1') -Raw; $setup = Get-Content (Join-Path $S 'Setup.ps1') -Raw
Ok 'A101: tasks are for $User, not $env:USERNAME' ($hub -match '\$me = \$User' -and $node -match '\$me = \$User' -and ($hub + $node) -notmatch '\$me = "\$env:USERDOMAIN')
Ok 'A101: LOCALAI_ROOT goes to the user''s environment' ($hub -match "Set-LBUserEnv \`$UserSid 'LOCALAI_ROOT'")
Ok 'A101: start file in the user''s temp' ($hub -match "Join-Path \`$UserTemp 'start-local-brain.cmd'")
Ok 'A101: Setup.ps1 passes the user args to installs and Uninstall' ($setup -match '\$a \+= \$UserArgs' -and $setup -match "'-UserSid', \`$UserArgs\[3\]")
# the indexes Setup.ps1 uses for Uninstall must point at the values
$UserArgs = @('-User', 'x', '-UserSid', 'SID', '-UserProfile', 'p', '-UserLocalAppData', 'l', '-UserTemp', 't', '-UserDesktop', 'DESK', '-UserStartup', 'START')
Ok 'A101: Uninstall gets SID / Desktop / Startup values (index check)' ($UserArgs[3] -eq 'SID' -and $UserArgs[11] -eq 'DESK' -and $UserArgs[13] -eq 'START')
$mine = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
Ok 'A101: Get-LBUserEnv reads this account''s own variable like before' ((Get-LBUserEnv $mine 'TEMP') -eq [Environment]::GetEnvironmentVariable('TEMP', 'User'))
Ok 'A101: Get-LBUserEnv for an unknown SID gives nothing (no error)' ($null -eq (Get-LBUserEnv 'S-1-5-21-0-0-0-99999' 'LOCALAI_ROOT'))

Remove-Item $t -Recurse -Force
Write-Host ("{0}/{1} passed" -f ($script:Results | Where-Object { $_ }).Count, $script:Results.Count)
if ($script:Results -contains $false) { exit 1 }
