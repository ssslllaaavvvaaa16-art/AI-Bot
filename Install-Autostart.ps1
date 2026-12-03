[CmdletBinding(SupportsShouldProcess)]
param(
    [ValidateSet('TEST','PRODUCTION')][string]$Profile = 'TEST',
    [switch]$Register,
    [switch]$EnableSmtp
)
$ErrorActionPreference = 'Stop'
$taskName = "WellMonitor Bot $Profile"
$data = Join-Path (Join-Path $PSScriptRoot 'output-pilot') $Profile
$argsForTask = @{Data=$data; Profile=$Profile; TaskName=$taskName; EnableMax=$true; EnableSmtp=$EnableSmtp}
if ($Register -and $PSCmdlet.ShouldProcess($taskName, 'Register scheduled task')) { $argsForTask.Register = $true }
& (Join-Path $PSScriptRoot 'scripts\install-release-task.ps1') @argsForTask
