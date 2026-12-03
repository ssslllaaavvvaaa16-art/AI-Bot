[CmdletBinding()]
param(
    [string]$Data = (Join-Path $PSScriptRoot '..\output-release'),
    [string]$Python = 'python',
    [ValidateSet('DEMO','TEST','PRODUCTION')][string]$Profile = 'DEMO',
    [ValidateSet('run','web','check-max','check-mail','demo','status','backup','collect','report','deliver','subscribe','init','stop')]
    [string]$Command = 'run',
    [string[]]$CommandArgs = @(),
    [switch]$EnableMax,
    [switch]$EnableSmtp
)
$ErrorActionPreference = 'Stop'
$Data = [IO.Path]::GetFullPath($Data)
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONDONTWRITEBYTECODE = '1'
$secretKinds = @{
    'MAX_TOKEN' = 'WMB_MAX_TOKEN'
    'WEBHOOK_SECRET' = 'WMB_WEBHOOK_SECRET'
    'SMTP_PASSWORD' = 'WMB_SMTP_PASSWORD'
}
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    if ($EnableMax) { $env:WMB_APPROVE_MAX = '1' }
    if ($EnableSmtp) { $env:WMB_APPROVE_SMTP = '1' }
    foreach ($key in $secretKinds.Keys) {
        $path = Join-Path $Data ("secrets\" + $key + ".dpapi")
        if (Test-Path -LiteralPath $path) {
            $secure = Get-Content -Raw -LiteralPath $path | ConvertTo-SecureString
            $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
            try {
                [Environment]::SetEnvironmentVariable($secretKinds[$key],
                    [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer), 'Process')
            } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer); $secure.Dispose() }
        }
    }
    & $Python -m wellmonitor_bot.release --data $Data --profile $Profile $Command @CommandArgs
    exit $LASTEXITCODE
} finally {
    foreach ($key in $secretKinds.Keys) {
        [Environment]::SetEnvironmentVariable($secretKinds[$key], $null, 'Process')
    }
    [Environment]::SetEnvironmentVariable('WMB_APPROVE_MAX', $null, 'Process')
    [Environment]::SetEnvironmentVariable('WMB_APPROVE_SMTP', $null, 'Process')
    Pop-Location
}
