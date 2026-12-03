$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
$repos = Get-Content dependency-audit.json -Raw -Encoding UTF8 | ConvertFrom-Json
$research = [IO.Path]::GetFullPath((Join-Path (Get-Location) 'research'))
New-Item -ItemType Directory -Force $research | Out-Null
foreach ($repo in $repos) {
  if ($repo.repo -notmatch '^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$' -or $repo.commit -notmatch '^[0-9a-f]{40}$') {
    throw "Invalid repo or pinned commit in dependency-audit.json: $($repo.repo)"
  }
  $name = $repo.repo -replace '/', '__'
  $folder = Join-Path $research $name
  $stage = Join-Path $research ('.incoming-' + $name)
  if (Test-Path -LiteralPath $folder) {
    $actual = git -C $folder rev-parse HEAD 2>$null
    if ($LASTEXITCODE -eq 0 -and $actual -eq $repo.commit) { Write-Host "Verified existing clone: $($repo.repo)"; continue }
    throw "Existing target is incomplete or does not match pin: $folder"
  }
  # Never leave a partial clone at the final path. A failed transfer can be retried safely.
  if (Test-Path -LiteralPath $stage) {
    $resolvedStage = [IO.Path]::GetFullPath($stage)
    if (-not $resolvedStage.StartsWith($research + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) { throw 'Unsafe staging path' }
    Remove-Item -LiteralPath $resolvedStage -Recurse -Force
  }
  git -c core.hooksPath=NUL init $stage
  if ($LASTEXITCODE -ne 0) { throw 'git init failed' }
  git -C $stage -c core.hooksPath=NUL remote add origin ('https://github.com/' + $repo.repo + '.git')
  if ($LASTEXITCODE -ne 0) { throw 'remote failed' }
  git -C $stage -c core.hooksPath=NUL fetch --depth 1 origin $repo.commit
  if ($LASTEXITCODE -ne 0) { throw 'fetch failed; no code executed' }
  git -C $stage -c core.hooksPath=NUL -c filter.lfs.smudge= -c filter.lfs.required=false checkout --detach $repo.commit
  if ($LASTEXITCODE -ne 0) { throw 'checkout failed' }
  $actual = git -C $stage rev-parse HEAD
  if ($actual -ne $repo.commit) { throw 'commit mismatch' }
  Move-Item -LiteralPath $stage -Destination $folder
  Write-Host "Cloned pinned revision: $($repo.repo)"
}
