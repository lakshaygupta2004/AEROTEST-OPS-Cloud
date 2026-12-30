"""Bounded Windows launcher checks; never start the application or contact services."""
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch
import uuid


ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = shutil.which("powershell.exe")


@unittest.skipUnless(os.name == "nt" and POWERSHELL, "Windows PowerShell required")
class WindowsStartup(unittest.TestCase):
    def setUp(self):
        self.folder = ROOT / "tests" / (".startup-check-" + uuid.uuid4().hex)
        self.folder.mkdir()
        self.addCleanup(shutil.rmtree, self.folder)
        for name in ("Configure.ps1", "Setup.ps1", "Start.ps1", "Stop.ps1"):
            shutil.copyfile(ROOT / name, self.folder / name)
        (self.folder / "data").mkdir()

    def run_script(self, body):
        env = {key: value for key, value in os.environ.items()
               if not key.upper().startswith(("OPENAI_", "JIRA_", "OUTLOOK_", "AEROTEST_"))}
        script = self.folder / "case.ps1"
        script.write_text("$ErrorActionPreference = 'Stop'\n" + body, encoding="utf-8")
        result = subprocess.run([POWERSHELL, "-NoLogo", "-NoProfile", "-NonInteractive",
                                 "-File", str(script)], cwd=self.folder, env=env,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def fake_python(self):
        executable = self.folder / ".venv" / "Scripts" / "python.exe"
        executable.parent.mkdir(parents=True)
        executable.touch()

    def test_blank_secure_input_keeps_value_including_null(self):
        for expression in ("$null", "(New-Object Security.SecureString)"):
            with self.subTest(expression=expression):
                output = self.run_script(r"""
Set-StrictMode -Version Latest
$env:AEROTEST_TARGETS = 'retained-synthetic-setting'
function Read-Host { param($Prompt, [switch]$AsSecureString); return EXPRESSION }
& .\Configure.ps1 -Groups Target
if ($env:AEROTEST_TARGETS -ne 'retained-synthetic-setting') { throw 'Blank changed setting' }
""".replace("EXPRESSION", expression))
                self.assertNotIn("retained-synthetic-setting", output)

    def test_secure_input_updates_only_process_and_fast_model_is_prompted(self):
        output = self.run_script(r"""
$global:prompts = @()
function Read-Host {
    param($Prompt, [switch]$AsSecureString)
    if (!$AsSecureString) { throw 'Unmasked prompt' }
    $global:prompts += $Prompt
    if ($Prompt.StartsWith('OPENAI_MODEL_FAST ')) {
        return (ConvertTo-SecureString 'synthetic-fast-model' -AsPlainText -Force)
    }
    return $null
}
& .\Configure.ps1 -Groups OpenAI
if ($env:OPENAI_MODEL_FAST -ne 'synthetic-fast-model') { throw 'Fast model not configured' }
if ($global:prompts.Count -ne 5) { throw 'Unexpected prompt list' }
if (Test-Path .env) { throw 'Configuration was persisted' }
""")
        self.assertNotIn("synthetic-fast-model", output)

    def test_check_only_missing_venv_is_actionable_and_never_provisions(self):
        self.run_script(r"""
function py { throw 'Must not invoke global Python' }
try { & .\Setup.ps1 -CheckOnly; throw 'Missing venv accepted' }
catch {
    if ($_.Exception.Message -notlike '*Project Python is missing*CheckOnly never installs*') { throw }
}
if (Test-Path .venv) { throw 'Check-only created a venv' }
""")

    def test_start_missing_venv_and_existing_markers_do_not_spawn(self):
        self.run_script(r"""
function Start-Process { throw 'Must not launch' }
try { & .\Start.ps1; throw 'Missing venv accepted' }
catch { if ($_.Exception.Message -notlike '*Project Python is missing*Setup.ps1*') { throw } }
""")
        self.fake_python()
        for marker in ("launcher.starting", "launcher.json"):
            with self.subTest(marker=marker):
                path = self.folder / "data" / marker
                path.write_text("synthetic-marker", encoding="utf-8")
                try:
                    self.run_script(r"""
function Start-Process { throw 'Must not launch' }
try { & .\Start.ps1; throw 'Marker ignored' }
catch { if ($_.Exception.Message -notlike '*Existing launcher marker*') { throw } }
""")
                finally:
                    path.unlink()

    def test_start_readiness_is_loopback_and_does_not_reset_environment(self):
        self.fake_python()
        self.run_script(r"""
$env:AEROTEST_TARGETS = 'synthetic-inherited-setting'
function Start-Process {
    param($FilePath, $WorkingDirectory, $ArgumentList, $WindowStyle, [switch]$PassThru,
          [switch]$UseNewEnvironment)
    if ($UseNewEnvironment -or !$PassThru -or $ArgumentList -ne 'local_host.py') { throw 'Unexpected launch' }
    if ($WorkingDirectory -ne $PSScriptRoot -or $env:AEROTEST_TARGETS -ne 'synthetic-inherited-setting') { throw 'Environment lost' }
    '{"pid":4242,"port":5050,"start":"123456"}' | Set-Content .\data\launcher.json
    return [pscustomobject]@{ Id = 4242; HasExited = $false }
}
function Invoke-RestMethod {
    param($Uri, $TimeoutSec, $MaximumRedirection)
    if ($Uri -ne 'http://127.0.0.1:5050/api/health' -or $MaximumRedirection -ne 0) { throw 'Not loopback-only' }
    return [pscustomobject]@{ host = [pscustomobject]@{ flask_host = $true } }
}
function Get-Process { param($Id); if ($Id -ne 4242) { throw 'Wrong PID' }; return [pscustomobject]@{ WorkingSet64 = 1048576 } }
& .\Start.ps1
""")

    def test_host_binds_loopback_with_fake_server_and_imports(self):
        host_file = self.folder / "local_host.py"
        shutil.copyfile(ROOT / "local_host.py", host_file)
        (self.folder / "data" / "stop-4242").write_text("123456", encoding="utf-8")
        fake_backend = SimpleNamespace(db=object(), pipeline=SimpleNamespace(locks={}),
                                       studio=SimpleNamespace(lock=MagicMock(), sessions={}))
        create_server = MagicMock()
        fake_app = object()
        with patch.dict(sys.modules, {"backend": fake_backend,
                                      "waitress": SimpleNamespace(create_server=create_server),
                                      "app": SimpleNamespace(app=fake_app)}), \
                patch.dict(os.environ, {"AEROTEST_PORT": "5055", "AEROTEST_HOST": "0.0.0.0"}), \
                patch("os.getpid", return_value=4242), \
                patch("time.time_ns", return_value=123456), patch("time.sleep"), \
                patch("socket.socket") as socket, patch("threading.Thread"):
            runpy.run_path(str(host_file), run_name="__main__")
        socket.return_value.__enter__.return_value.bind.assert_called_once_with(("127.0.0.1", 5055))
        create_server.assert_called_once_with(fake_app, host="127.0.0.1", port=5055, threads=12)
        create_server.return_value.close.assert_called_once()
        self.assertFalse((self.folder / "data" / "launcher.json").exists())

    def test_start_rejects_invalid_marker_port_without_request(self):
        self.fake_python()
        self.run_script(r"""
function Start-Process {
    '{"pid":4242,"port":80,"start":"123456"}' | Set-Content .\data\launcher.json
    return [pscustomobject]@{ HasExited = $false }
}
function Invoke-RestMethod { throw 'Unexpected readiness request' }
try { & .\Start.ps1; throw 'Invalid port accepted' }
catch { if ($_.Exception.Message -notlike '*Invalid launcher port*') { throw } }
""")

    def test_process_launch_inherits_configured_value_without_dotenv(self):
        probe = self.folder / "probe.py"
        probe.write_text("import os, pathlib\n"
                         "pathlib.Path('inherited.ok').write_text(str("
                         "os.getenv('AEROTEST_TARGETS') == 'synthetic-child-setting'))\n",
                         encoding="utf-8")
        python = str(Path(sys.executable)).replace("'", "''")
        self.run_script(r"""
function Read-Host { param($Prompt, [switch]$AsSecureString); return (ConvertTo-SecureString 'synthetic-child-setting' -AsPlainText -Force) }
& .\Configure.ps1 -Groups Target
$child = Start-Process -FilePath 'PYTHON' -ArgumentList 'probe.py' -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru
if (!$child.WaitForExit(10000)) { throw 'Synthetic probe did not exit' }
if ($child.ExitCode -ne 0 -or (Get-Content .\inherited.ok -Raw) -ne 'True') { throw 'Environment not inherited' }
""".replace("PYTHON", python))

    def test_stop_signals_only_recorded_pid_and_token(self):
        self.run_script(r"""
'{"pid":4242,"start":"123456"}' | Set-Content .\data\launcher.json
$global:owner = [pscustomobject]@{ ProcessName = 'python'; HasExited = $false }
function Get-Process { param($Id, $ErrorAction); if ($Id -ne 4242) { throw 'Wrong PID' }; return $global:owner }
function Stop-Process { throw 'Force stop forbidden' }
function Start-Sleep {
    param($Milliseconds)
    if ((Get-Content .\data\stop-4242 -Raw) -ne '123456') { throw 'Wrong shutdown token' }
    $global:owner.HasExited = $true
}
& .\Stop.ps1
if (@(Get-ChildItem .\data\stop-*).Count -ne 1) { throw 'Unexpected signal' }
""")

    def test_stop_rejects_invalid_markers_and_non_python_pid(self):
        for marker, process_name in (("{}", "python"),
                                     ('{"pid":-1,"start":"123456"}', "python"),
                                     ('{"pid":4242,"start":""}', "python"),
                                     ('{"pid":4242,"start":"123456"}', "notepad")):
            with self.subTest(marker=marker, process_name=process_name):
                self.run_script(r"""
'MARKER' | Set-Content .\data\launcher.json
function Get-Process { param($Id, $ErrorAction); return [pscustomobject]@{ ProcessName = 'PROCESS'; HasExited = $false } }
function Stop-Process { throw 'Force stop forbidden' }
try { & .\Stop.ps1; throw 'Unsafe stop accepted' }
catch { if ($_.Exception.Message -notlike '*host marker*No shutdown requested*') { throw } }
if (Test-Path .\data\stop-*) { throw 'Unexpected shutdown signal' }
""".replace("MARKER", marker).replace("PROCESS", process_name))

    def test_stop_read_races_wait_for_exit_and_remain_bounded(self):
        for race, exit_after in (("removed", 1), ("denied", 1), ("sharing", 1),
                                 ("denied", 150), ("removed", 0), ("denied", 0),
                                 ("sharing", 0)):
            with self.subTest(race=race, exit_after=exit_after):
                self.run_script(r"""
'{"pid":4242,"start":"123456"}' | Set-Content .\data\launcher.json
$global:owner = [pscustomobject]@{ ProcessName = 'python'; HasExited = $false }
$global:request = Join-Path $PSScriptRoot 'data\stop-4242'
$global:injected = $false
$global:sleeps = 0
$global:held = $null
function Get-Process { param($Id, $ErrorAction); if ($Id -ne 4242) { throw 'Wrong PID' }; return $global:owner }
function Stop-Process { throw 'Force stop forbidden' }
function Test-Path {
    param($LiteralPath)
    $exists = Microsoft.PowerShell.Management\Test-Path -LiteralPath $LiteralPath
    if ($LiteralPath -eq $global:request -and $exists -and !$global:injected) {
        $global:injected = $true
        switch ('RACE') {
            'removed' { Remove-Item -LiteralPath $LiteralPath }
            'denied' {
                # Reading a directory deterministically raises UnauthorizedAccessException.
                Remove-Item -LiteralPath $LiteralPath
                $null = New-Item -ItemType Directory -Path $LiteralPath
            }
            'sharing' { $global:held = [IO.File]::Open($LiteralPath, 'Open', 'ReadWrite', 'None') }
        }
    }
    return $exists
}
function Start-Sleep {
    param($Milliseconds)
    if ($Milliseconds -ne 200) { throw 'Unexpected polling interval' }
    $global:sleeps++
    if ($global:sleeps -eq EXIT_AFTER) { $global:owner.HasExited = $true }
}
try {
    $result = @()
    $failure = $null
    try { $result = @(& .\Stop.ps1) } catch { $failure = $_ }
    if (EXIT_AFTER -gt 0) {
        if ($failure) { throw $failure }
        if ($result -notcontains 'Local host stopped.' -or !$global:owner.HasExited) { throw 'Exit not confirmed' }
        if ($global:sleeps -ne EXIT_AFTER) { throw 'Unexpected poll count' }
    } else {
        if (!$failure -or $failure.Exception.Message -notlike 'No shutdown confirmation*') { throw 'Expected bounded timeout' }
        if ($global:sleeps -ne 150 -or $result -contains 'Local host stopped.') { throw 'False exit or unbounded polling' }
    }
    if (!$global:injected) { throw 'Race was not exercised' }
} finally {
    if ($null -ne $global:held) { $global:held.Dispose() }
    Remove-Item -LiteralPath $global:request -Recurse -Force -ErrorAction SilentlyContinue
}
""".replace("RACE", race).replace("EXIT_AFTER", str(exit_after)))

    def test_busy_stop_does_not_force_terminate(self):
        self.run_script(r"""
'{"pid":4242,"start":"123456"}' | Set-Content .\data\launcher.json
function Get-Process { param($Id, $ErrorAction); return [pscustomobject]@{ ProcessName = 'python'; HasExited = $false } }
function Stop-Process { throw 'Force stop forbidden' }
function Start-Sleep { param($Milliseconds); 'busy' | Set-Content -NoNewline .\data\stop-4242 }
try { & .\Stop.ps1; throw 'Busy host accepted' }
catch { if ($_.Exception.Message -notlike '*Host busy*') { throw } }
""")
