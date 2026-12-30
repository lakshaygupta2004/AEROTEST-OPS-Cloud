[CmdletBinding()]
param([switch]$CheckOnly, [switch]$UseProvisionedTools)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $python = '.\.venv\Scripts\python.exe'
    function Invoke-AeroStep {
        param([string]$Executable,[string[]]$Arguments)
        & $Executable @Arguments
        if ($LASTEXITCODE -ne 0) { throw "Setup step failed for $Executable" }
    }
    if (!(Test-Path -LiteralPath $python -PathType Leaf)) {
        if ($CheckOnly) { throw 'Project Python is missing. Run .\Setup.ps1 with approved Python 3.12 provisioning first; -CheckOnly never installs tools.' }
        Invoke-AeroStep 'py' @('-3.12','-m','venv','.venv')
    }
    & $python -c 'import sys;sys.exit(sys.version_info[:2]!=(3,12) or sys.prefix==sys.base_prefix)'
    if ($LASTEXITCODE -ne 0) { throw 'The project .venv must use isolated Python 3.12. Repair it with approved provisioning before continuing.' }
    if (!$CheckOnly) {
        Invoke-AeroStep $python @('-m','pip','install','-r','requirements.txt')
        if (!$UseProvisionedTools) {
            Invoke-AeroStep $python @('-m','playwright','install','chromium')
            Invoke-AeroStep $python @('install_tools.py')
            Invoke-AeroStep $python @('install_logging.py')
        }
        $maven = if ($env:AEROTEST_MAVEN_BIN) { $env:AEROTEST_MAVEN_BIN } else { '.\data\tools\apache-maven-3.9.9\bin\mvn.cmd' }
        Invoke-AeroStep $maven @('-B','-ntp',"-Dmaven.repo.local=$PSScriptRoot\data\m2",'-f','backend/pom.xml','test','dependency:copy-dependencies')
    }
    Invoke-AeroStep $python @('verify_environment.py')
} finally { Pop-Location }
