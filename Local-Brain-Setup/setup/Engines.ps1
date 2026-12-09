# Engines.ps1 - downloads the free programs and models Local-Brain uses, each from its own source (nothing is bundled).
# Dot-source it:  . .\Engines.ps1
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$ProgressPreference = 'SilentlyContinue'
$script:UA = @{ 'User-Agent' = 'Local-Brain-Setup' }
if (-not (Get-Command Say -ErrorAction SilentlyContinue)) { function Say($m, $c = 'Gray') { Write-Host $m -ForegroundColor $c } }

# audit A100 (Nov 26): every download goes to a fresh temp name next to $dest (a leftover file can no longer be "resumed" into
# the result), is checked against a SHA-256 when the source publishes one (GitHub asset digest, Hugging Face LFS hash), and only
# then moved to $dest. A wrong checksum deletes the download and returns $false.
function Get-File($url, $dest, [string]$Sha256 = '') {
    $tmp = "$dest.$([guid]::NewGuid().ToString('N').Substring(0, 8)).dl"
    & curl.exe -L --fail --retry 3 --retry-delay 5 -o $tmp $url
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $tmp)) { Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue; return $false }
    $want = ($Sha256 -replace '^sha256:', '').Trim().ToLower()
    if ($want) {
        $got = (Get-FileHash -LiteralPath $tmp -Algorithm SHA256).Hash.ToLower()
        if ($got -ne $want) { Say "   Checksum does not match for $(Split-Path $dest -Leaf): deleted, not used." Red; Remove-Item -LiteralPath $tmp -Force; return $false }
    } else { Say "   (no published checksum for $(Split-Path $dest -Leaf); size and source only)" DarkGray }
    Move-Item -LiteralPath $tmp -Destination $dest -Force
    return (Test-Path -LiteralPath $dest)
}

# audit A101 (Nov 26): after RunAs, 'User' environment variables are the ADMIN's. These write / read the real user's
# (HKEY_USERS\<their SID>\Environment); when the SID is this account's own, the normal .NET call is used.
function Set-LBUserEnv([string]$Sid, [string]$Name, [string]$Value) {
    $mine = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    if (-not $Sid -or $Sid -eq $mine) { [Environment]::SetEnvironmentVariable($Name, $Value, 'User'); return }
    $k = "Registry::HKEY_USERS\$Sid\Environment"
    if (-not (Test-Path $k)) { Say "   Could not reach the user's settings ($Sid): set $Name = $Value by hand." Yellow; return }
    if ($null -eq $Value) { Remove-ItemProperty -Path $k -Name $Name -ErrorAction SilentlyContinue }
    else { Set-ItemProperty -Path $k -Name $Name -Value $Value }
}
function Get-LBUserEnv([string]$Sid, [string]$Name) {
    $mine = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    if (-not $Sid -or $Sid -eq $mine) { return [Environment]::GetEnvironmentVariable($Name, 'User') }
    try { return (Get-ItemProperty -Path "Registry::HKEY_USERS\$Sid\Environment" -Name $Name -ErrorAction Stop).$Name } catch { return $null }
}

# a fresh, empty temp folder per download batch (audit A100: no fixed names in %TEMP%)
function New-LBTemp { $d = Join-Path $env:TEMP ('lb-setup-' + [guid]::NewGuid().ToString('N').Substring(0, 8)); New-Item -ItemType Directory -Force $d | Out-Null; return $d }

function Install-LlamaCpp([string]$Root, [bool]$Nvidia) {
    # llama.cpp (MIT, github.com/ggml-org/llama.cpp): the hub's chat AI. CUDA 12 build with an NVIDIA card, Vulkan build otherwise.
    $dir = Join-Path $Root 'llama.cpp'
    if (Test-Path (Join-Path $dir 'llama-server.exe')) { Say '   llama.cpp is already here.' Green; return $true }
    New-Item -ItemType Directory -Force $dir | Out-Null
    try { $rels = Invoke-RestMethod -UseBasicParsing 'https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=20' -Headers $UA } catch { Say "   Could not reach GitHub: $($_.Exception.Message)" Red; return $false }
    $pat = if ($Nvidia) { '^(llama-.*-bin|cudart-llama-bin)-win-cuda-12\.\d-x64\.zip$' } else { '^llama-.*-bin-win-vulkan-x64\.zip$' }
    $rel = $rels | Where-Object { @($_.assets | Where-Object { $_.name -match $pat }).Count -ge $(if ($Nvidia) { 2 } else { 1 }) } | Select-Object -First 1
    if (-not $rel) { Say '   No matching llama.cpp build in the recent releases.' Red; return $false }
    Say "   llama.cpp $($rel.tag_name) (MIT licence)" Cyan
    $tmpd = New-LBTemp
    foreach ($a in ($rel.assets | Where-Object { $_.name -match $pat })) {
        if ($a.browser_download_url -notlike 'https://github.com/ggml-org/llama.cpp/releases/download/*') { Say "   Unexpected download address for $($a.name), stopping." Red; return $false }
        $zip = Join-Path $tmpd $a.name
        if (-not (Get-File $a.browser_download_url $zip ([string]$a.digest))) { Say "   Download failed: $($a.name)" Red; return $false }
        Expand-Archive -Path $zip -DestinationPath $dir -Force; Remove-Item $zip -Force
    }
    Remove-Item $tmpd -Recurse -Force -ErrorAction SilentlyContinue
    $srv = Get-ChildItem $dir -Recurse -Filter llama-server.exe | Select-Object -First 1
    if ($srv -and $srv.DirectoryName -ne $dir) { Get-ChildItem $srv.DirectoryName | Move-Item -Destination $dir -Force }
    Get-ChildItem $dir -Recurse -Filter 'cudart64_*.dll' | Where-Object { $_.DirectoryName -ne $dir } | Move-Item -Destination $dir -Force
    return (Test-Path (Join-Path $dir 'llama-server.exe'))
}

function Get-ChatModelChoice([double]$VramGb) {
    # by the chat card's memory (Panel\capabilities.json tiers). The file is looked up on Hugging Face at install time.
    if ($VramGb -ge 23) { return @{ repos = @('unsloth/Qwen3-30B-A3B-Instruct-2507-GGUF'); quant = 'Q4_K_M'; gb = 18.6; name = 'Qwen3 30B-A3B (Apache 2.0)' } }
    if ($VramGb -ge 11.5) { return @{ repos = @('unsloth/Qwen3-14B-GGUF'); quant = 'Q4_K_M'; gb = 9.0; name = 'Qwen3 14B (Apache 2.0)' } }
    if ($VramGb -ge 7.5) { return @{ repos = @('unsloth/Qwen3-8B-GGUF'); quant = 'Q4_K_M'; gb = 5.0; name = 'Qwen3 8B (Apache 2.0)' } }
    return @{ repos = @('unsloth/Qwen3-4B-Instruct-2507-GGUF', 'unsloth/Qwen3-4B-GGUF'); quant = 'Q4_K_M'; gb = 2.5; name = 'Qwen3 4B (Apache 2.0)' }
}

function Install-ChatModel([string]$Root, [double]$VramGb) {
    $c = Get-ChatModelChoice $VramGb; $dir = Join-Path $Root 'models'; New-Item -ItemType Directory -Force $dir | Out-Null
    foreach ($r in $c.repos) {
        try {
            $info = Invoke-RestMethod -UseBasicParsing "https://huggingface.co/api/models/$r`?blobs=true" -Headers $UA
            $sib = $info.siblings | Where-Object { $_.rfilename -match "$($c.quant)\.gguf$" -and $_.rfilename -notmatch '/' } | Select-Object -First 1
            if (-not $sib) { continue }
            $f = $sib.rfilename
            $dest = Join-Path $dir $f
            if (Test-Path $dest) { Say "   $f is already here." Green; return $true }
            Say "   Downloading $($c.name): $f (about $($c.gb) GB)..." Cyan
            if (Get-File "https://huggingface.co/$r/resolve/main/$f" $dest ([string]$sib.lfs.sha256)) { return $true }      # audit A100: LFS SHA-256
        } catch { }
    }
    Say '   The chat model could not be downloaded now: get one later on the Models page.' Yellow; return $false
}

function Install-LMStudio([string]$UserLocalAppData = $env:LOCALAPPDATA) {
    # LM Studio (free app by Element Labs, lmstudio.ai; not open source): a Neuron's chat engine
    # audit A101: looked for in the real user's AppData (Setup passes it), not the admin's
    foreach ($p in @("$UserLocalAppData\Programs\LM Studio\LM Studio.exe", "$env:LOCALAPPDATA\Programs\LM Studio\LM Studio.exe", "$env:ProgramFiles\LM Studio\LM Studio.exe")) { if (Test-Path $p) { return $p } }
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        & winget install -e --id ElementLabs.LMStudio --accept-package-agreements --accept-source-agreements --silent
        foreach ($p in @("$UserLocalAppData\Programs\LM Studio\LM Studio.exe", "$env:LOCALAPPDATA\Programs\LM Studio\LM Studio.exe", "$env:ProgramFiles\LM Studio\LM Studio.exe")) { if (Test-Path $p) { return $p } }
    }
    Say '   Please install LM Studio from lmstudio.ai (the download page opens now), then run this again.' Yellow
    Start-Process 'https://lmstudio.ai/download'
    return $null
}

function Install-ComfyUI([string]$Root, [string]$ComputeCap, [string]$UserProfile = $env:USERPROFILE) {
    # ComfyUI (GPL-3.0, github.com/comfyanonymous/ComfyUI) in its own Python (uv, Apache/MIT). PyTorch from pytorch.org:
    # CUDA 12.8 for current cards, CUDA 12.6 for older Tesla / Pascal / Maxwell cards.
    $comfy = Join-Path $Root 'ComfyUI'; $venv = Join-Path $comfy '.venv'; $py = Join-Path $venv 'Scripts\python.exe'
    foreach ($id in 'Git.Git', 'astral-sh.uv') {
        if (-not (Get-Command ($(if ($id -eq 'Git.Git') { 'git' } else { 'uv' })) -ErrorAction SilentlyContinue)) {
            if (Get-Command winget -ErrorAction SilentlyContinue) { & winget install -e --id $id --accept-package-agreements --accept-source-agreements --silent | Out-Null }
        }
    }
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
    $git = (Get-Command git -ErrorAction SilentlyContinue).Source; $uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
    if (-not $uv) { foreach ($u in (Join-Path $env:USERPROFILE '.local\bin\uv.exe'), (Join-Path $UserProfile '.local\bin\uv.exe')) { if (Test-Path $u) { $uv = $u } } }
    if (-not $uv) { $uv = Join-Path $env:USERPROFILE '.local\bin\uv.exe' }
    if (-not $git -or -not (Test-Path $uv)) { Say '   Git and uv are needed for ComfyUI and could not be installed (winget missing?).' Red; return $false }
    if (-not (Test-Path (Join-Path $comfy 'main.py'))) { & $git clone --depth 1 https://github.com/comfyanonymous/ComfyUI.git $comfy }
    if (-not (Test-Path (Join-Path $comfy 'main.py'))) { Say '   Could not download ComfyUI.' Red; return $false }
    if (-not (Test-Path $py)) { & $uv venv --python 3.12 $venv }
    $cc = 0.0; [double]::TryParse(($ComputeCap -replace ',', '.'), [Globalization.NumberStyles]::Float, [Globalization.CultureInfo]::InvariantCulture, [ref]$cc) | Out-Null
    $idx = if ($cc -gt 0 -and $cc -lt 7.5) { 'cu126' } else { 'cu128' }
    Say "   PyTorch ($idx) for this card - a few GB..." Cyan
    & $uv pip install --python $py torch torchvision torchaudio --index-url "https://download.pytorch.org/whl/$idx"
    & $uv pip install --python $py -r (Join-Path $comfy 'requirements.txt') --extra-index-url "https://download.pytorch.org/whl/$idx" --index-strategy unsafe-best-match
    return (Test-Path $py)
}
