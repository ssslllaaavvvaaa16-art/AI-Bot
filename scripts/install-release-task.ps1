[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory)][string]$Data,
    [string]$Python = 'python',
    [ValidateSet('DEMO','TEST','PRODUCTION')][string]$Profile = 'DEMO',
    [string]$TaskName = 'WellMonitor Bot Release 1.0',
    [switch]$Register,
    [switch]$EnableMax,
    [switch]$EnableSmtp
)
$ErrorActionPreference = 'Stop'
$Data = [IO.Path]::GetFullPath($Data)
$pythonPath = (Get-Command $Python -CommandType Application | Select-Object -First 1).Source
$pwsh = Join-Path $env:ProgramFiles 'PowerShell\7\pwsh.exe'
if (-not (Test-Path -LiteralPath $pwsh)) {
    $pwsh = (Get-Command powershell.exe -CommandType Application | Select-Object -First 1).Source
}
$launch = Join-Path $PSScriptRoot 'start-release.ps1'
if (@($Data,$pythonPath,$launch) -match '["\r\n]') { throw 'Invalid character in task path' }
$arguments = "-NoLogo -NoProfile -File `"$launch`" -Data `"$Data`" -Python `"$pythonPath`" -Profile $Profile"
if ($EnableMax) { $arguments += ' -EnableMax' }
if ($EnableSmtp) { $arguments += ' -EnableSmtp' }
if (-not $Register) {
    [pscustomobject]@{TaskName=$TaskName; Trigger='AtLogOn'; Execute=$pwsh; Arguments=$arguments;
        MultipleInstances='IgnoreNew'; RestartCount=3; RestartInterval='PT1M'; Registered=$false}
    return
}
if ($PSCmdlet.ShouldProcess($TaskName, 'Register task for current Windows user')) {
    $action = New-ScheduledTaskAction -Execute $pwsh -Argument $arguments
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity
    $principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -RestartCount 3 `
        -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal
}
