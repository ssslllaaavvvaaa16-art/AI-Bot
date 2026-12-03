[CmdletBinding(SupportsShouldProcess)]
param(
    [ValidateSet('TEST','PRODUCTION')][string]$Profile = 'TEST',
    [switch]$Remove
)
$ErrorActionPreference = 'Stop'
$taskName = "WellMonitor Bot $Profile"
if (-not $Remove) { Write-Output "Preview: remove scheduled task '$taskName'."; return }
if ($PSCmdlet.ShouldProcess($taskName, 'Unregister scheduled task')) {
    $task = Get-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue
    if ($task) { Unregister-ScheduledTask -InputObject $task -Confirm:$false }
}
