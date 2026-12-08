# Spoti-CL one-command uninstaller.
# Run from any terminal:
#   powershell -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/Deepma1ya/Spoti-CL/main/uninstall.ps1 | iex"

$ErrorActionPreference = 'SilentlyContinue'

$installDir = Join-Path $env:LOCALAPPDATA 'spoti-cl'
$binDir = Join-Path $installDir 'bin'
$venvDir = Join-Path $installDir 'venv'

Write-Host ''
Write-Host '  =================================================='
Write-Host '     Spoti-CL uninstaller'
Write-Host '  =================================================='
Write-Host ''

if (-not (Test-Path $installDir)) {
    Write-Host '  Nothing to remove - Spoti-CL is not installed.'
    Write-Host ''
    return
}

Write-Host '  Removing the command shims...'
foreach ($name in @('spoti-cl.cmd', 'spotidl.cmd', 'spoti-cl.ps1')) {
    $shim = Join-Path $binDir $name
    if (Test-Path $shim) { Remove-Item -Force $shim }
}

Write-Host '  Removing the virtual environment...'
if (Test-Path $venvDir) { Remove-Item -Recurse -Force $venvDir }

Write-Host '  Removing the cache and history...'
foreach ($name in @('cache', 'history')) {
    $target = Join-Path $installDir $name
    if (Test-Path $target) { Remove-Item -Recurse -Force $target }
}

Write-Host '  Taking the command folder off your PATH...'
$pathValue = [Environment]::GetEnvironmentVariable('Path', 'User')
if ($pathValue) {
    $parts = $pathValue -split ';' | Where-Object { $_ -and $_.Trim() -ne $binDir }
    [Environment]::SetEnvironmentVariable('Path', ($parts -join ';'), 'User')
}

Write-Host '  Removing the installation...'
Remove-Item -Recurse -Force $installDir

Write-Host ''
Write-Host '  =================================================='
Write-Host '   Spoti-CL has been removed.'
Write-Host ''
Write-Host '   Open a NEW terminal for the PATH change to apply.'
Write-Host '  =================================================='
Write-Host ''
