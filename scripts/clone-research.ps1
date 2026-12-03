$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
$repos = Get-Content dependency-audit.json -Raw -Encoding UTF8 | ConvertFrom-Json
New-Item -ItemType Directory -Force research | Out-Null
foreach ($repo in $repos) {
  $folder = Join-Path research ($repo.repo -replace '/', '__')
  if (Test-Path $folder) { Write-Warning "Existing directory: $folder; skipped"; continue }
  git -c core.hooksPath=NUL init $folder
  if ($LASTEXITCODE -ne 0) { throw 'git init failed' }
  git -C $folder -c core.hooksPath=NUL remote add origin ('https://github.com/' + $repo.repo + '.git')
  if ($LASTEXITCODE -ne 0) { throw 'remote failed' }
  git -C $folder -c core.hooksPath=NUL fetch --depth 1 origin $repo.commit
  if ($LASTEXITCODE -ne 0) { throw 'fetch failed; no code executed' }
  git -C $folder -c core.hooksPath=NUL -c filter.lfs.smudge= -c filter.lfs.required=false checkout --detach $repo.commit
  if ($LASTEXITCODE -ne 0) { throw 'checkout failed' }
  $actual = git -C $folder rev-parse HEAD
  if ($actual -ne $repo.commit) { throw 'commit mismatch' }
}
