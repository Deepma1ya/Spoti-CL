# One-command installer for Spoti-CL on Windows.
#
#   powershell -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/Deepma1ya/Spoti-CL/main/install.ps1 | iex"
#
# Idempotent: running it again updates the checkout and reuses the environment.

$ErrorActionPreference = 'Stop'

$repoUrl   = 'https://github.com/Deepma1ya/Spoti-CL.git'
$zipUrl    = 'https://github.com/Deepma1ya/Spoti-CL/archive/refs/heads/main.zip'
$installDir = Join-Path $env:LOCALAPPDATA 'spoti-cl'
$sourceDir  = Join-Path $installDir 'source'
$venvDir    = Join-Path $installDir 'venv'
$binDir     = Join-Path $installDir 'bin'

function Write-Step($text) { Write-Host "  $text" -ForegroundColor DarkGray }
function Write-Good($text) { Write-Host "  $text" -ForegroundColor Green }
function Write-Bad($text)  { Write-Host "  $text" -ForegroundColor Red }

# With ErrorActionPreference=Stop, stderr from a native command becomes a
# terminating error. The interpreter probes deliberately produce tracebacks.
function Invoke-Quiet([string]$exe, [string[]]$arguments) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $exe @arguments 2>$null | Out-Null
        return $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previous
    }
}

Write-Host ''
Write-Host '  ==================================================' -ForegroundColor DarkCyan
Write-Host '     Spoti-CL  -  one-command installer' -ForegroundColor Cyan
Write-Host '  ==================================================' -ForegroundColor DarkCyan
Write-Host ''

# ---------------------------------------------------------------- python ----
Write-Step '[1/5] Finding a working Python 3.10+ ...'

$candidates = @()
foreach ($version in @('3.14', '3.13', '3.12', '3.11', '3.10', '3')) {
    $candidates += [pscustomobject]@{ Exe = 'py'; Args = @("-$version") }
}
$candidates += [pscustomobject]@{ Exe = 'py'; Args = @() }
foreach ($name in @('python', 'python3')) {
    $candidates += [pscustomobject]@{ Exe = $name; Args = @() }
}
foreach ($pattern in @(
    (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python3*\python.exe'),
    (Join-Path $env:ProgramFiles 'Python3*\python.exe'),
    (Join-Path $env:APPDATA 'Roaming\uv\python\cpython-3*\python.exe')
)) {
    foreach ($item in (Get-ChildItem -Path $pattern -ErrorAction SilentlyContinue)) {
        $candidates += [pscustomobject]@{ Exe = $item.FullName; Args = @() }
    }
}

$python = $null
foreach ($candidate in $candidates) {
    if (-not (Get-Command $candidate.Exe -ErrorAction SilentlyContinue -CommandType Application, ExternalScript, Cmdlet, Function, Alias)) {
        if (-not (Test-Path $candidate.Exe)) { continue }
    }
    $argList = @($candidate.Args) + @('-c', 'import sys,ssl,socket,venv,ensurepip; raise SystemExit(0 if sys.version_info>=(3,10) else 1)')
    if ((Invoke-Quiet $candidate.Exe $argList) -eq 0) { $python = $candidate; break }
}

if ($null -eq $python) {
    Write-Bad 'No working Python 3.10+ found.'
    Write-Host '    Install it from https://www.python.org/downloads/' -ForegroundColor Yellow
    Write-Host '    Tick "Add python.exe to PATH" during setup, then run this again.' -ForegroundColor Yellow
    return 1
}

$previous = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
try {
    $versionText = (& $python.Exe @($python.Args) -c 'import sys;print(str(sys.version_info[0])+chr(46)+str(sys.version_info[1]))' 2>$null)
} finally {
    $ErrorActionPreference = $previous
}
if (-not $versionText) { $versionText = '' }
Write-Good "using $($python.Exe) $($python.Args -join ' ') - Python $versionText"

# --------------------------------------------------------------- sources ----
Write-Step '[2/5] Fetching the source ...'
New-Item -ItemType Directory -Force -Path $installDir | Out-Null

if (Test-Path (Join-Path $sourceDir '.git')) {
    Write-Step '  updating the existing checkout'
    $pullCode = Invoke-Quiet 'git' @('-C', $sourceDir, 'pull', '--ff-only', '--quiet')
    if ($pullCode -ne 0) { Write-Step '  update skipped (offline or local changes)' }
} else {
    if (Test-Path $sourceDir) { Remove-Item -Recurse -Force $sourceDir }
    if (Get-Command git -ErrorAction SilentlyContinue) {
        if ((Invoke-Quiet 'git' @('clone', '--depth', '1', '--quiet', $repoUrl, $sourceDir)) -ne 0) {
            throw 'git clone failed'
        }
        Write-Good 'cloned the repository'
    } else {
        $zip = Join-Path $env:TEMP 'spoti-cl-source.zip'
        Invoke-WebRequest -Uri $zipUrl -OutFile $zip -UseBasicParsing
        $extract = Join-Path $env:TEMP 'spoti-cl-extract'
        if (Test-Path $extract) { Remove-Item -Recurse -Force $extract }
        Expand-Archive -Path $zip -DestinationPath $extract -Force
        Move-Item (Join-Path $extract 'Spoti-CL-main') $sourceDir
        Write-Good 'downloaded the source archive'
    }
}

if (-not (Test-Path (Join-Path $sourceDir 'pyproject.toml'))) {
    Write-Bad 'the checkout is missing pyproject.toml'
    return 1
}

# ------------------------------------------------------------------ venv ----
Write-Step '[3/5] Creating the virtual environment ...'
if (-not (Test-Path (Join-Path $venvDir 'Scripts\python.exe'))) {
    if (Test-Path $venvDir) { Remove-Item -Recurse -Force $venvDir }
    if ((Invoke-Quiet $python.Exe @($python.Args + @('-m', 'venv', $venvDir))) -ne 0) {
    throw 'venv creation failed'
}
}
$venvPython = Join-Path $venvDir 'Scripts\python.exe'
Write-Good 'environment ready'

Write-Step '  installing Spoti-CL ...'
$null = Invoke-Quiet $venvPython @('-m', 'pip', 'install', '--upgrade', 'pip', '--quiet', '--disable-pip-version-check')
if ((Invoke-Quiet $venvPython @('-m', 'pip', 'install', '-e', $sourceDir, '--quiet', '--disable-pip-version-check')) -ne 0) {
    Write-Bad 'pip install failed'
    return 1
}
Write-Good 'installed (editable - the repo stays live)'

# ------------------------------------------------------------------ shims ---
Write-Step '[4/5] Installing the commands ...'
New-Item -ItemType Directory -Force -Path $binDir | Out-Null

$cmdBody = @"
@echo off
"$venvPython" -m spoti_cl %*
exit /b %ERRORLEVEL%
"@
Set-Content -Path (Join-Path $binDir 'spoti-cl.cmd') -Value $cmdBody -Encoding ASCII
Set-Content -Path (Join-Path $binDir 'spotidl.cmd') -Value $cmdBody -Encoding ASCII

$psBody = @"
& "$venvPython" -m spoti_cl @args
exit `$LASTEXITCODE
"@
Set-Content -Path (Join-Path $binDir 'spoti-cl.ps1') -Value $psBody -Encoding ASCII
Write-Good 'spoti-cl and spotidl are ready'

# ------------------------------------------------------------------- path ---
$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
if (-not $userPath) { $userPath = '' }
if ($userPath -notlike "*$binDir*") {
    [Environment]::SetEnvironmentVariable('Path', ($userPath.TrimEnd(';') + ';' + $binDir), 'User')
    Write-Good 'added the command folder to your PATH'
} else {
    Write-Step 'the command folder is already on your PATH'
}

# ---------------------------------------------------------------- verify ----
Write-Step '[5/5] Verifying ...'
$previous = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
$ver = & (Join-Path $binDir 'spoti-cl.cmd') version 2>&1
$verifyCode = $LASTEXITCODE
$ErrorActionPreference = $previous
if ($verifyCode -ne 0) { Write-Bad "the shim failed: $ver"; return 1 }
Write-Good ($ver -join ' ')

Write-Host ''
Write-Host '  ==================================================' -ForegroundColor DarkCyan
Write-Host '   Done. Open a NEW terminal, then run:' -ForegroundColor Green
Write-Host ''
Write-Host '       spoti-cl' -ForegroundColor Cyan
Write-Host ''
Write-Host '   Paste a Spotify link and press enter to download it.' -ForegroundColor DarkGray
Write-Host '   Downloads land in downloads/spoti-cl/' -ForegroundColor DarkGray
Write-Host '  ==================================================' -ForegroundColor DarkCyan
Write-Host ''
