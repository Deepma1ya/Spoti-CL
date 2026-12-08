$ErrorActionPreference = 'Stop'

$cargo = Join-Path $env:USERPROFILE '.cargo\bin\cargo.exe'
if (-not (Test-Path $cargo)) { $cargo = 'cargo' }

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$manifest = Join-Path $root 'Cargo.toml'
$built = Join-Path $root 'target\release\spoti-cl-desktop.exe'
$publish = Join-Path $root 'publish'

Write-Host '  building release...'
& $cargo build --release --manifest-path $manifest
if ($LASTEXITCODE -ne 0) { throw 'cargo build failed' }

New-Item -ItemType Directory -Force -Path $publish | Out-Null
Copy-Item $built (Join-Path $publish 'spoti-cl-desktop.exe') -Force

Write-Host ''
Write-Host '  published:'
Get-Item (Join-Path $publish 'spoti-cl-desktop.exe') |
    Select-Object FullName, Length, LastWriteTime |
    Format-List |
    Out-String |
    Write-Host
