# Keys-Crypto.ps1 - Dec 4. The encryption shared by Backup-Keys, Restore-Keys and Save / Show-Keys-Password (dot-sourced).
# LBKEY1 (Nov 27): one lock, the password. LBKEY2 (Dec 4): the keys zip is encrypted ONCE with a random data key (AES-256-CBC +
# HMAC-SHA256), and that data key is locked twice: by the password and by a random recovery code (each: PBKDF2-SHA256 600,000
# rounds for the password, 10,000 for the 150-bit code, own salt, AES-256 + HMAC). Either one opens the backup; neither is ever saved.
$LBK_MAGIC1 = [Text.Encoding]::ASCII.GetBytes('LBKEY1')
$LBK_MAGIC2 = [Text.Encoding]::ASCII.GetBytes('LBKEY2')
$LBK_ITER = 600000                                     # the password lock (a person's password needs the stretching)
$LBK_CODE_ITER = 10000                                 # the recovery-code lock: 150 random bits need no stretching (fixed in LBKEY2)
$LBK_CODE_ABC = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'      # 32 letters and digits, no I O 0 1
function Get-PlainBytes([Security.SecureString]$s) {
    $p = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)
    try { return ,[Text.Encoding]::UTF8.GetBytes([Runtime.InteropServices.Marshal]::PtrToStringBSTR($p)) } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($p) }
}
function New-Rand([int]$n) { $b = New-Object byte[] $n; $r = [Security.Cryptography.RandomNumberGenerator]::Create(); $r.GetBytes($b); $r.Dispose(); return ,$b }
function Get-Slice([byte[]]$a, [int]$off, [int]$len) { $r = New-Object byte[] $len; [Array]::Copy($a, $off, $r, 0, $len); return ,$r }
function Same([byte[]]$a, [byte[]]$b) { if ($a.Length -ne $b.Length) { return $false }; $d = 0; for ($i = 0; $i -lt $a.Length; $i++) { $d = $d -bor ($a[$i] -bxor $b[$i]) }; return $d -eq 0 }
function Get-Kek([byte[]]$secret, [byte[]]$salt, [int]$iter) {
    $kdf = New-Object Security.Cryptography.Rfc2898DeriveBytes -ArgumentList $secret, $salt, $iter, ([Security.Cryptography.HashAlgorithmName]::SHA256)
    $k = $kdf.GetBytes(64); $kdf.Dispose(); return ,$k
}
function Get-Mac([byte[]]$key, [byte[]]$data) { $h = New-Object Security.Cryptography.HMACSHA256 -ArgumentList (, $key); try { return ,$h.ComputeHash($data) } finally { $h.Dispose() } }
function Invoke-Aes([byte[]]$key, [byte[]]$iv, [byte[]]$data, [bool]$encrypt) {
    $aes = [Security.Cryptography.Aes]::Create(); $aes.KeySize = 256; $aes.Mode = 'CBC'; $aes.Padding = 'PKCS7'; $aes.Key = $key; $aes.IV = $iv
    $t = if ($encrypt) { $aes.CreateEncryptor() } else { $aes.CreateDecryptor() }
    try { return ,$t.TransformFinalBlock($data, 0, $data.Length) } finally { $t.Dispose(); $aes.Dispose() }
}
function New-RecoveryCode {
    $b = New-Rand 30; $c = -join ($b | ForEach-Object { $LBK_CODE_ABC[$_ % 32] })      # 256 / 32: no bias; 30 x 5 bits = 150 bits
    return (($c -split '(.{5})' | Where-Object { $_ }) -join '-')
}
function Get-CodeBytes([string]$s) { return ,[Text.Encoding]::UTF8.GetBytes(($s.ToUpper() -replace '[^A-Z0-9]', '')) }
function New-Slot([byte]$type, [byte[]]$secret, [byte[]]$dk) {
    $salt = New-Rand 16; $iv = New-Rand 16; $k = Get-Kek $secret $salt $(if ($type -eq 2) { $LBK_CODE_ITER } else { $LBK_ITER })
    $w = Invoke-Aes (Get-Slice $k 0 32) $iv $dk $true                                   # 64 -> 80 bytes
    $ms = New-Object IO.MemoryStream; $ms.WriteByte($type); $ms.Write($salt, 0, 16); $ms.Write($iv, 0, 16); $ms.Write($w, 0, $w.Length)
    $body = $ms.ToArray(); $mac = Get-Mac (Get-Slice $k 32 32) $body; $ms.Write($mac, 0, 32); $r = $ms.ToArray(); $ms.Dispose()
    return ,$r                                                                           # 145 bytes
}
function Open-Slot([byte[]]$slot, [byte[]]$secret, [int]$iter) {
    $k = Get-Kek $secret (Get-Slice $slot 1 16) $iter
    if (-not (Same (Get-Mac (Get-Slice $k 32 32) (Get-Slice $slot 0 113)) (Get-Slice $slot 113 32))) { return $null }
    return ,(Invoke-Aes (Get-Slice $k 0 32) (Get-Slice $slot 17 16) (Get-Slice $slot 33 80) $false)
}
function Protect-Keys([byte[]]$plain, [byte[]]$pw, [byte[]]$code) {
    $dk = New-Rand 64; $piv = New-Rand 16; $ct = Invoke-Aes (Get-Slice $dk 0 32) $piv $plain $true
    $ms = New-Object IO.MemoryStream
    $ms.Write($LBK_MAGIC2, 0, 6); $it = [BitConverter]::GetBytes([int]$LBK_ITER); $ms.Write($it, 0, 4); $ms.WriteByte(2)
    foreach ($s in @((New-Slot 1 $pw $dk), (New-Slot 2 $code $dk))) { $ms.Write($s, 0, $s.Length) }
    $ms.Write($piv, 0, 16); $ms.Write($ct, 0, $ct.Length)
    $mac = Get-Mac (Get-Slice $dk 32 32) $ms.ToArray(); $ms.Write($mac, 0, 32); $r = $ms.ToArray(); $ms.Dispose()
    return ,$r
}
function Unprotect-V1([byte[]]$file, [byte[]]$pw) {
    $iter = [BitConverter]::ToInt32($file, 6)
    $body = Get-Slice $file 0 ($file.Length - 32); $mac = Get-Slice $file ($file.Length - 32) 32
    $k = Get-Kek $pw (Get-Slice $file 10 16) $iter
    if (-not (Same (Get-Mac (Get-Slice $k 32 32) $body) $mac)) { return $null }
    return ,(Invoke-Aes (Get-Slice $k 0 32) (Get-Slice $file 26 16) (Get-Slice $file 42 ($file.Length - 74)) $false)
}
function Unprotect-Keys([byte[]]$file, [string]$secret) {
    # -> @{ plain = the zip bytes; by = 'password' | 'recovery code' }; throws on a wrong secret or a damaged file
    if ($file.Length -lt 80) { throw 'This is not a Local-Brain Keys backup file.' }
    $m = Get-Slice $file 0 6
    if (Same $m $LBK_MAGIC1) {
        $p = Unprotect-V1 $file ([Text.Encoding]::UTF8.GetBytes($secret))
        if ($null -eq $p) { throw 'Wrong password, or the file is damaged (its check does not match). Nothing was written.' }
        return @{ plain = $p; by = 'password' }
    }
    if (-not (Same $m $LBK_MAGIC2)) { throw 'This is not a Local-Brain Keys backup file.' }
    $iter = [BitConverter]::ToInt32($file, 6); $n = [int]$file[10]; $off = 11; $dk = $null; $by = ''
    $looksCode = ($secret.ToUpper() -replace '[^A-Z0-9]', '') -match '^[A-HJ-NP-Z2-9]{30}$'
    $order = @(0..($n - 1) | Sort-Object { $t = $file[$off + 145 * $_]; if (($t -eq 2) -eq $looksCode) { 0 } else { 1 } })   # the likely lock first
    foreach ($i in $order) {
        if ($null -ne $dk) { break }
        $slot = Get-Slice $file ($off + 145 * $i) 145
        $sec = if ($slot[0] -eq 2) { Get-CodeBytes $secret } else { [Text.Encoding]::UTF8.GetBytes($secret) }
        if ($sec.Length) { $dk = Open-Slot $slot $sec $(if ($slot[0] -eq 2) { $LBK_CODE_ITER } else { $iter }); $by = if ($slot[0] -eq 2) { 'recovery code' } else { 'password' } }
    }
    if ($null -eq $dk) { throw 'Wrong password or recovery code, or the file is damaged. Nothing was written.' }
    $p0 = $off + 145 * $n
    if (-not (Same (Get-Mac (Get-Slice $dk 32 32) (Get-Slice $file 0 ($file.Length - 32))) (Get-Slice $file ($file.Length - 32) 32))) { throw 'The backup file is damaged (its check does not match). Nothing was written.' }
    $plain = Invoke-Aes (Get-Slice $dk 0 32) (Get-Slice $file $p0 16) (Get-Slice $file ($p0 + 16) ($file.Length - $p0 - 48)) $false
    return @{ plain = $plain; by = $by }
}
