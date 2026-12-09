# Set-GPU-For-App.ps1 - which graphics card Windows gives one program (Dec 3, part holds). Same switch as
# Settings > Display > Graphics, written straight to the registry of the logged-in user. Applies the next time the program starts.
#   Set-GPU-For-App.ps1 -Exe "D:\Builds\KC\KC.exe" -Card igpu      power saving = the CPU's own graphics
#   ... -Card high      high performance = the card Windows ranks best (AM5: the 5060)
#   ... -Card 2060      one named card (a word from its name). Checked on the AM5 (Windows 11 build 26200): the 2060S came first.
#   ... -Card windows   take the choice off again (Windows decides)
#   ... -Show           only print what is set for this program
# Run it ON the PC where the program runs (its own Windows user). Changes nothing else; needs no admin, no restart.
param([Parameter(Mandatory = $true)][string]$Exe, [string]$Card = '', [switch]$Show,
      [string]$Key = 'HKCU:\Software\Microsoft\DirectX\UserGpuPreferences', [string]$CardsFile = '')
$ErrorActionPreference = 'Stop'
function Get-Cards {
    if ($CardsFile) { $j = Get-Content -Raw $CardsFile | ConvertFrom-Json; return @($j | ForEach-Object { $_ }) }      # tests: a fake card list
    @(Get-CimInstance Win32_VideoController | Where-Object { $_.PNPDeviceID -like 'PCI\*' } | ForEach-Object { [pscustomobject]@{ Name = $_.Name; Id = $_.PNPDeviceID } })
}
function Get-Now { if (Test-Path $Key) { (Get-ItemProperty -Path $Key -Name $Exe -ErrorAction SilentlyContinue).$Exe } }
if ($Show -or -not $Card) { $v = Get-Now; if ($v) { "$Exe : $v" } else { "$Exe : not set (Windows decides)" }; exit 0 }
$c = $Card.Trim().ToLower() -replace '^[a-z0-9]+:', ''                  # am5:2060s is fine too
if ($c -eq 'windows') {
    if (Get-Now) { Remove-ItemProperty -Path $Key -Name $Exe }
    "$Exe : choice removed (Windows decides)"; exit 0
}
if ($c -eq 'igpu') { $val = 'GpuPreference=1;'; $say = 'power saving (the built-in graphics)' }
elseif ($c -eq 'high') { $val = 'GpuPreference=2;'; $say = 'high performance (the card Windows ranks best)' }
else {
    $word = $c -replace 's$', ' super' -replace '(\d)ti$', '$1 ti'      # board names: 2060s = "2060 SUPER"
    $hit = @(Get-Cards | Where-Object { $_.Name.ToLower().Contains($word) -or $_.Name.ToLower().Contains($c) })
    if ($hit.Count -ne 1) { Write-Output ("no single card matches '{0}'. Cards here: {1}" -f $Card, ((Get-Cards | ForEach-Object Name) -join ', ')); exit 3 }
    if ($hit[0].Id -notmatch 'VEN_([0-9A-F]{4})&DEV_([0-9A-F]{4})&SUBSYS_([0-9A-F]{8})') { Write-Output "cannot read the card id: $($hit[0].Id)"; exit 3 }
    $val = 'SpecificAdapter={0}&{1}&{2};GpuPreference=1073741824;' -f $Matches[1], $Matches[2], $Matches[3]      # the ids in hex: the form Windows took on the AM5 (Dec 3)
    $say = $hit[0].Name
}
if (-not (Test-Path $Key)) { New-Item -Path $Key -Force | Out-Null }
Set-ItemProperty -Path $Key -Name $Exe -Value $val -Type String
"$Exe : $say  [$val]  - applies the next time it starts"
