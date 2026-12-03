[CmdletBinding()]
param(
    [ValidateSet('Start','Stop','Open','Check')][string]$Action,
    [ValidateSet('DEMO','TEST','PRODUCTION')][string]$Profile = 'DEMO',
    [ValidateSet('Setup','Collect','Deliver')][string]$Mode = 'Setup'
)
$ErrorActionPreference = 'Stop'
$project = Split-Path $PSScriptRoot -Parent
$dataRoot = Join-Path $project 'output-pilot'
$data = Join-Path $dataRoot $Profile
if ($Profile -eq 'DEMO') { $data = Join-Path $data 'demo-rc-ui' }
$url = 'http://127.0.0.1:18767/'
$launch = Join-Path $PSScriptRoot 'start-release.ps1'

function Read-Dashboard {
    try {
        $request = [Net.HttpWebRequest]::Create($url + 'status')
        $request.Proxy = $null
        $request.Timeout = 1500
        $response = $request.GetResponse()
        try {
            $reader = New-Object IO.StreamReader($response.GetResponseStream(), [Text.Encoding]::UTF8)
            try { return ($reader.ReadToEnd() | ConvertFrom-Json) } finally { $reader.Dispose() }
        } finally { $response.Dispose() }
    } catch [Net.WebException] { return $null }
}

if ($Action -eq 'Open') { Start-Process $url; return }
if ($Action -eq 'Check') {
    $status = Read-Dashboard
    if ($null -eq $status) { Write-Output 'Dashboard is offline.'; exit 1 }
    $status | Select-Object profile,total,mail,pending_config,next_report,@{n='worker_active';e={$_.runtime.worker_active}}
    return
}
if ($Action -eq 'Stop') {
    if (-not (Test-Path -LiteralPath (Join-Path $data 'server.control'))) {
        Write-Output 'The selected profile is not running from this data directory.'
        return
    }
    & $launch -Data $data -Profile $Profile -Command stop
    return
}
if (Read-Dashboard) { throw 'Port 18767 is already in use. Stop the active WellMonitor instance first.' }
$shellExe = (Get-Process -Id $PID).Path
if ($Profile -eq 'DEMO' -and -not (Test-Path -LiteralPath (Join-Path $data 'wellmonitor.sqlite'))) {
    & $shellExe -NoLogo -NoProfile -File $launch -Data (Split-Path $data -Parent) -Profile DEMO -Command demo
    if ($LASTEXITCODE -ne 0) { throw 'Synthetic demo setup failed.' }
}
$arguments = "-NoLogo -NoProfile -File `"$launch`" -Data `"$data`" -Profile $Profile -Command web"
if ($Profile -ne 'DEMO' -and $Mode -ne 'Setup') {
    $arguments = $arguments.Replace('-Command web', '-Command run') + ' -EnableMax'
    if ($Mode -eq 'Deliver') { $arguments += ' -EnableSmtp' }
}
$process = Start-Process -FilePath $shellExe -ArgumentList $arguments -WorkingDirectory $project -WindowStyle Hidden -PassThru
for ($index=0; $index -lt 25; $index++) {
    if ($process.HasExited) { throw 'WellMonitor exited during startup. Check the profile log.' }
    $status = Read-Dashboard
    if ($status -and $status.profile -eq $Profile) {
        Write-Output $url
        return
    }
    Start-Sleep -Milliseconds 250
}
throw 'Dashboard did not respond on port 18767.'
