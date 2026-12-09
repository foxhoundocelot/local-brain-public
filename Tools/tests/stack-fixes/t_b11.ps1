# Build-Setup-Folder guard test (audit A91) - only temp folders are ever named, so nothing real can be deleted
$script = Join-Path $PSScriptRoot '..\..\Build-Setup-Folder.ps1'
$t = Join-Path $env:TEMP ('lbt11_' + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force "$t\root\Local-Brain-Setup", "$t\root\Panel", "$t\other\stuff" | Out-Null
Set-Content "$t\root\keep.txt" 'must survive'; Set-Content "$t\other\stuff\mine.txt" 'must survive'
$env:LOCALAI_ROOT = "$t\root"
function Try-Out($out) { $o = & powershell -NoProfile -ExecutionPolicy Bypass -File $script -Out $out 2>&1 | Out-String; return $o }
$r = @()
$o = Try-Out "$t\root";                    $r += ('drive/root guard (root):      ' + $(if ($o -match 'REFUSED' -and (Test-Path "$t\root\keep.txt")) { 'PASS' } else { 'FAIL ' + $o }))
$o = Try-Out "$t\root\Local-Brain-Setup";  $r += ('installer source guard:       ' + $(if ($o -match 'REFUSED' -and (Test-Path "$t\root\Local-Brain-Setup")) { 'PASS' } else { 'FAIL ' + $o }))
$o = Try-Out "$t\other";                   $r += ('folder with foreign files:    ' + $(if ($o -match 'REFUSED' -and (Test-Path "$t\other\stuff\mine.txt")) { 'PASS' } else { 'FAIL ' + $o }))
$o = Try-Out 'Q:\';                        $r += ('drive letter Q:\ refused:     ' + $(if ($o -match 'REFUSED') { 'PASS' } else { 'FAIL ' + $o }))
$o = Try-Out "$t";                         $r += ('parent of the install:        ' + $(if ($o -match 'REFUSED' -and (Test-Path "$t\root\keep.txt")) { 'PASS' } else { 'FAIL ' + $o }))
$r
Remove-Item $t -Recurse -Force -ErrorAction SilentlyContinue
