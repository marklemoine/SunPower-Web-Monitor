[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Config,
    [Parameter(Mandatory)][string]$Python,
    [string]$CredentialFile
)

$ErrorActionPreference = 'Stop'
$repository = Split-Path -Parent $PSScriptRoot
$env:SUNPOWER_CONFIG = (Resolve-Path -LiteralPath $Config).Path
Remove-Item Env:SUNPOWER_READ_ONLY -ErrorAction SilentlyContinue
if ($CredentialFile) {
    $gatewayCredential = Import-Clixml -LiteralPath $CredentialFile
    if ($gatewayCredential -isnot [System.Management.Automation.PSCredential]) {
        throw 'The collector credential file is invalid.'
    }
    $env:SUNPOWER_USERNAME = $gatewayCredential.UserName
    $env:SUNPOWER_PASSWORD = $gatewayCredential.GetNetworkCredential().Password
}

try {
    & $Python (Join-Path $repository 'html\proxy.py')
    $result = $LASTEXITCODE
} finally {
    Remove-Item Env:SUNPOWER_CONFIG, Env:SUNPOWER_USERNAME, Env:SUNPOWER_PASSWORD -ErrorAction SilentlyContinue
}
exit $result
