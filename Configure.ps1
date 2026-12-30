# Run from the same PowerShell session as Start.ps1. No values are saved.
[CmdletBinding()]
param([Parameter(Mandatory)][ValidateSet('OpenAI','Jira','Outlook','Results','Android','Target','Vault')][string[]]$Groups)
$ErrorActionPreference = 'Stop'
$settings = @{
    OpenAI = 'OPENAI_API_KEY OPENAI_MODEL_PRIMARY OPENAI_MODEL_FAST AEROTEST_PRICES AEROTEST_DEFAULT_TOKEN_BUDGET'
    Jira = 'JIRA_BASE_URL JIRA_PROJECT JIRA_EMAIL JIRA_API_TOKEN JIRA_AC_FIELD AEROTEST_JIRA_CATEGORY JIRA_MCP_URL JIRA_MCP_STORIES_TOOL JIRA_MCP_TOKEN'
    Outlook = 'OUTLOOK_MCP_URL OUTLOOK_MCP_TOKEN OUTLOOK_REPORT_TO OUTLOOK_MCP_TOOL OUTLOOK_MCP_DRAFT OUTLOOK_MCP_SCHEDULE'
    Results = 'AEROTEST_VALIDATION_DB AEROTEST_JUNIT_DIR'
    Android = 'AEROTEST_APPIUM AEROTEST_APPIUM_SESSION AEROTEST_ANDROID_PACKAGE AEROTEST_ANDROID_EVIDENCE_ID'
    Target = 'AEROTEST_TARGETS'
    Vault = 'AEROTEST_VAULT_KEY'
}
foreach ($group in $Groups) {
    foreach ($name in $settings[$group].Split(' ')) {
        $value = Read-Host "$name (blank keeps current setting)" -AsSecureString
        try {
            if ($null -ne $value -and $value.Length -gt 0) {
                $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($value)
                try {
                    [Environment]::SetEnvironmentVariable($name,[Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr),'Process')
                } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
            }
        } finally { if ($null -ne $value) { $value.Dispose() } }
    }
}
Write-Output 'Process settings updated. Restart the host in this shell to apply them.'
