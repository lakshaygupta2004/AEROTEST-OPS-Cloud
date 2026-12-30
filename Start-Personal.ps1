$ErrorActionPreference = 'Stop'
$workspace = Join-Path (Split-Path -Parent $PSScriptRoot) 'AEROTEST-OPS'
$python = Join-Path $workspace '.venv\Scripts\python.exe'
& $python -B (Join-Path $PSScriptRoot 'personal_start.py')
if ($LASTEXITCODE -ne 0) { throw 'Local startup did not complete.' }
