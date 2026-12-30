[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$ready = Join-Path $PSScriptRoot 'data\launcher.json'
if (!(Test-Path -LiteralPath $ready)) { throw 'No script-managed host in this workspace.' }
$info = Get-Content -LiteralPath $ready -Raw | ConvertFrom-Json
if ([int]$info.pid -le 0 -or [string]$info.start -notmatch '^\d{1,20}$') { throw 'Invalid host marker. No shutdown requested.' }
$owner = Get-Process -Id ([int]$info.pid) -ErrorAction Stop
if ($owner.ProcessName -ne 'python') { throw 'Stale host marker. No shutdown requested.' }
$request = Join-Path $PSScriptRoot ("data\stop-{0}" -f [int]$info.pid)
[IO.File]::WriteAllText($request,[string]$info.start)
for ($i=0; $i -lt 150; $i++) {
    if ($owner.HasExited) { Write-Output 'Local host stopped.'; return }
    $status = $null
    try {
        if (Test-Path -LiteralPath $request) { $status = [IO.File]::ReadAllText($request) }
    } catch [IO.IOException], [UnauthorizedAccessException] {
        # Cleanup can remove or lock the signal during a read; only process exit confirms shutdown.
    }
    if ($status -eq 'busy') {
        throw 'Host busy. Finish active runs and close Studio sessions first.'
    }
    Start-Sleep -Milliseconds 200
}
if ($owner.HasExited) { Write-Output 'Local host stopped.'; return }
throw 'No shutdown confirmation. No process was forcibly terminated.'
