# Windows bootstrap. Run from the repo root:
#   powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Find-Uv {
    $cmd = Get-Command uv -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($cand in @(
        (Join-Path $env:USERPROFILE ".local\bin\uv.exe"),
        (Join-Path $env:USERPROFILE ".cargo\bin\uv.exe")
    )) {
        if (Test-Path $cand) { return $cand }
    }
    return $null
}

$uv = Find-Uv
if (-not $uv) {
    Write-Host "==> Installing uv"
    irm https://astral.sh/uv/install.ps1 | iex
    $localBin = Join-Path $env:USERPROFILE ".local\bin"
    if (Test-Path $localBin) { $env:PATH = "$localBin;$env:PATH" }
    $uv = Find-Uv
    if (-not $uv) {
        throw "uv installed but not found on PATH. Close and reopen the terminal, then re-run scripts\bootstrap.ps1."
    }
}

# Use uv to manage Python 3.12 directly — no pre-installed system Python or Store stub required.
& $uv run --no-project --python 3.12 "$Root\scripts\bootstrap.py" @args
exit $LASTEXITCODE
