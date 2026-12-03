[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Data,
    [Parameter(Mandatory)][ValidateSet('MAX_TOKEN','WEBHOOK_SECRET','SMTP_PASSWORD')][string]$Kind
)
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'DPAPI requires Windows' }
$dir = Join-Path ([IO.Path]::GetFullPath($Data)) 'secrets'
New-Item -ItemType Directory -Force $dir | Out-Null
$secret = Read-Host "Secret for $Kind" -AsSecureString
if ($secret.Length -eq 0) { throw 'Empty secret' }
$target = Join-Path $dir ($Kind + '.dpapi')
$temp = Join-Path $dir ([IO.Path]::GetRandomFileName())
try {
    $secret | ConvertFrom-SecureString | Set-Content -LiteralPath $temp -Encoding ascii -NoNewline
    if (Test-Path -LiteralPath $target) {
        [IO.File]::Replace($temp, $target, $null)
    } else {
        [IO.File]::Move($temp, $target)
    }
} finally {
    $secret.Dispose()
    if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp -Force }
}
Write-Output 'Secret stored for the current Windows user with DPAPI.'
