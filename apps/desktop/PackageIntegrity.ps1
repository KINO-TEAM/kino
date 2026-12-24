# Windows PowerShell 5.1. Keep this verifier and the inventory outside the extracted tree.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('Record','Verify','Launch','Loopback')][string]$Mode,
    [Parameter(Mandatory)][string]$Root,
    [Parameter(Mandatory)][string]$Manifest,
    [string]$ExpectedHash,
    [string]$SignerThumbprint
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$windowsHost = [Environment]::OSVersion.Platform -eq [PlatformID]::Win32NT
$utf8 = [Text.UTF8Encoding]::new($false, $true)

function Invoke-Loopback([string]$ExePath, [string]$WorkingDir, [string]$ResultDir) {
    $id = [Guid]::NewGuid().ToString('N')
    $path = Join-Path $ResultDir "loopback-$id.json"
    if (Test-Path -LiteralPath $path) { throw 'Evidence path already exists' }
    $start = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
    $child = Start-Process -FilePath $ExePath -WorkingDirectory $WorkingDir -ArgumentList "--kino-loopback=$id" -Wait -PassThru -ErrorAction Stop
    if ($null -eq $child -or $null -eq $child.ExitCode -or $child.ExitCode -ne 0) {
        throw 'Loopback process failed or another instance is running'
    }
    $end = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
    if (![IO.File]::Exists($path)) { throw 'No new loopback evidence' }
    $proof = [IO.File]::ReadAllText($path) | ConvertFrom-Json
    $stamp = ([DateTimeOffset]$proof.time).ToUnixTimeMilliseconds()
    if ($proof.runId -cne $id -or $stamp -lt $start -or $stamp -gt $end) { throw 'Stale loopback evidence' }
    foreach ($key in 'sessionRejected','rendererRejected','connectSrcViolation') {
        if ($proof.$key -isnot [bool] -or !$proof.$key) { throw "Invalid $key" }
    }
    foreach ($key in 'sessionBlocked','rendererBlocked') {
        if ($proof.$key -isnot [int] -and $proof.$key -isnot [long]) { throw "Invalid $key" }
    }
    if ($proof.sessionBlocked -ne 1 -or $proof.rendererBlocked -ne 0) { throw 'Invalid block counts' }
    Write-Output "Loopback evidence verified: $id. Check receiver count separately."
}

function Get-ByteDigest([byte[]]$Bytes) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($sha.ComputeHash($Bytes)).Replace('-', '') }
    finally { $sha.Dispose() }
}

function Assert-PlainPath([string]$Path) {
    while ($Path) {
        if ([IO.File]::GetAttributes($Path) -band [IO.FileAttributes]::ReparsePoint) {
            throw "Link or reparse point: $Path"
        }
        $Path = [IO.Path]::GetDirectoryName($Path)
    }
}

function Assert-SingleFile([string]$Path) {
    if ($windowsHost) {
        $links = & "$env:SystemRoot\System32\fsutil.exe" hardlink list $Path
        if ($LASTEXITCODE -ne 0 -or @($links).Count -ne 1) { throw "Hard link or unreadable: $Path" }
        $streams = @(Get-Item -LiteralPath $Path -Force -Stream *)
        if ($streams.Count -ne 1 -or $streams[0].Stream -ne ':$DATA') { throw "Unexpected stream: $Path" }
    } else {
        # Portable test host only. Windows launch modes never use stat.
        if (Test-Path /System/Library/CoreServices) { $count = & /usr/bin/stat -f '%l' $Path }
        else { $count = & /usr/bin/stat -c '%h' $Path }
        if ($LASTEXITCODE -ne 0 -or $count -ne '1') { throw "Hard link or unreadable: $Path" }
    }
}

function Add-Inventory([string]$Directory, [string]$Prefix) {
    foreach ($path in [IO.Directory]::GetFileSystemEntries($Directory)) {
        $name = [IO.Path]::GetFileName($path)
        $relative = $Prefix + $name
        if ($name -match '[\x00-\x1f:]|[. ]$' -or $name -ieq 'app.asar') {
            throw "Disallowed entry: $relative"
        }
        $attributes = [IO.File]::GetAttributes($path)
        if ($attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Link: $relative" }
        if ($attributes -band [IO.FileAttributes]::Directory) {
            $records.Add("D  $relative/")
            Add-Inventory $path "$relative/"
        } else {
            Assert-SingleFile $path
            $digest = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash
            if ($digest -notmatch '\A[0-9a-f]{64}\z') { throw "Cannot hash: $relative" }
            $records.Add("$digest  $relative")
        }
    }
}

$base = [IO.Path]::GetFullPath($Root).TrimEnd([IO.Path]::DirectorySeparatorChar)
$list = [IO.Path]::GetFullPath($Manifest)
if ($windowsHost -and ($base -notmatch '^[A-Za-z]:\\' -or $list -notmatch '^[A-Za-z]:\\')) {
    throw 'Use absolute local drive paths'
}
Assert-PlainPath $base
Assert-PlainPath ([IO.Path]::GetDirectoryName($list))
if ($list.StartsWith($base + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Manifest must be outside package'
}
if ($Mode -ne 'Record') {
    if ($ExpectedHash -notmatch '\A[0-9a-f]{64}\z') { throw 'Independent SHA-256 required' }
    Assert-PlainPath $list
    Assert-SingleFile $list
    $trusted = [IO.File]::ReadAllBytes($list)
    if ((Get-ByteDigest $trusted) -ne $ExpectedHash) { throw 'Untrusted manifest' }
}
$records = [Collections.Generic.List[string]]::new()
Add-Inventory $base ''
$records.Sort([StringComparer]::Ordinal)
$exe = [IO.Path]::Combine($base, 'KinoPractice.exe')
if (![IO.File]::Exists($exe) -or ![IO.File]::Exists([IO.Path]::Combine($base,'resources','app','main.cjs'))) {
    throw 'Missing executable or entry point'
}
$bytes = $utf8.GetBytes(($records -join "`n") + "`n")
$actual = Get-ByteDigest $bytes
if ($Mode -eq 'Record') {
    $file = [IO.File]::Open($list, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
    try { $file.Write($bytes, 0, $bytes.Length) } finally { $file.Dispose() }
    Write-Output "Manifest SHA256 $actual"
} else {
    if ($actual -ne $ExpectedHash) { throw 'Package differs from trusted inventory' }
    Write-Output "Inventory verified $actual"
    if ($Mode -in @('Launch','Loopback')) {
        if (!$windowsHost -or $SignerThumbprint -notmatch '\A[0-9a-f]{40}\z') { throw 'Approved signer required' }
        $signature = Get-AuthenticodeSignature -LiteralPath $exe
        if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Thumbprint -ne $SignerThumbprint) {
            throw 'Untrusted signer'
        }
        if ($Mode -eq 'Loopback') {
            Invoke-Loopback $exe $base (Join-Path ([Environment]::GetFolderPath('ApplicationData')) 'Kino-Practice')
        } else {
            Start-Process -FilePath $exe -WorkingDirectory $base
        }
    }
}
