[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$ready = Join-Path $PSScriptRoot 'data\launcher.json'
$pending = Join-Path $PSScriptRoot 'data\launcher.starting'
if (!(Test-Path -LiteralPath $python -PathType Leaf)) { throw 'Project Python is missing. Run .\Setup.ps1 with approved Python 3.12 provisioning before starting.' }
if ((Test-Path -LiteralPath $ready) -or (Test-Path -LiteralPath $pending)) { throw 'Existing launcher marker. Check the active instance before restarting.' }
$timer = [Diagnostics.Stopwatch]::StartNew()
# Do not use -UseNewEnvironment: the host must inherit this shell's configured values.
$process = Start-Process -FilePath $python -WorkingDirectory $PSScriptRoot -ArgumentList 'local_host.py' -WindowStyle Hidden -PassThru
while (!$process.HasExited -and $timer.Elapsed.TotalSeconds -lt 60) {
    if (Test-Path -LiteralPath $ready) {
        $info = Get-Content -LiteralPath $ready -Raw | ConvertFrom-Json
        $port = [int]$info.port
        if ($port -lt 1024 -or $port -gt 65535) { throw 'Invalid launcher port. No readiness request was sent.' }
        $url = "http://127.0.0.1:$port"
        try {
            $response = Invoke-RestMethod -Uri "$url/api/health" -TimeoutSec 3 -MaximumRedirection 0
            if ($response.host.flask_host) {
                $hostProcess = Get-Process -Id ([int]$info.pid)
                Write-Output ("Ready {0}/live in {1} ms. Host working set {2:N1} MiB." -f $url,$timer.ElapsedMilliseconds,($hostProcess.WorkingSet64 / 1MB))
                return
            }
        } catch { Start-Sleep -Milliseconds 200 }
    }
    Start-Sleep -Milliseconds 200
}
throw 'Host not ready. Check Setup.ps1 -CheckOnly, the loopback port and launcher marker.'
