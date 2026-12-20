[CmdletBinding(SupportsShouldProcess)]
param(
    [string]$Config = (Join-Path $env:LOCALAPPDATA 'SunPowerWebMonitor\sunpower-history.json'),
    [string]$Python = (Join-Path (Split-Path -Parent $PSScriptRoot) '.venv\Scripts\python.exe'),
    [System.Management.Automation.PSCredential]$Credential
)

$ErrorActionPreference = 'Stop'
$configPath = (Resolve-Path -LiteralPath $Config).Path
$pythonPath = (Resolve-Path -LiteralPath $Python).Path
$repository = Split-Path -Parent $PSScriptRoot
$runner = Join-Path $PSScriptRoot 'Run-SunPowerCollector.ps1'
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$taskName = 'SunPower Web Monitor - ' + $identity.User.Value
$settings = Get-Content -Raw -LiteralPath $configPath | ConvertFrom-Json
$previous = Get-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue
if ($previous -and ($previous.Actions.Count -ne 1 -or $previous.Actions[0].Arguments -notlike "*$runner*")) {
    throw 'The task name is already used by a different collector checkout.'
}
if (!$PSCmdlet.ShouldProcess($taskName, 'Register collector at Windows sign-in')) {
    return
}

$arguments = '-NoProfile -WindowStyle Hidden -NonInteractive -File "{0}" -Config "{1}" -Python "{2}"' -f $runner, $configPath, $pythonPath
if ($settings.auth_mode -eq 'session' -and ($Credential -or !$settings.username -or !$settings.password)) {
    if (!$Credential) {
        $Credential = Get-Credential -Message 'Enter your SunPower gateway credentials.'
    }
    if (!$Credential) {
        throw 'Collector registration requires gateway credentials.'
    }
    $credentialPath = Join-Path (Split-Path -Parent $configPath) 'sunpower-collector-credential.clixml'
    $Credential | Export-Clixml -LiteralPath $credentialPath
    $arguments += ' -CredentialFile "{0}"' -f $credentialPath
}

$hostPowerShell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$action = New-ScheduledTaskAction -Execute $hostPowerShell -Argument $arguments -WorkingDirectory $repository
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity.Name
$principal = New-ScheduledTaskPrincipal -UserId $identity.Name -LogonType Interactive -RunLevel Limited
$options = @{
    MultipleInstances = 'IgnoreNew'
    StartWhenAvailable = $true
    Hidden = $true
    AllowStartIfOnBatteries = $true
    DontStopIfGoingOnBatteries = $true
    ExecutionTimeLimit = [TimeSpan]::Zero
    RestartCount = 3
    RestartInterval = New-TimeSpan -Minutes 1
}
$registration = @{
    TaskName = $taskName
    TaskPath = '\'
    Action = $action
    Trigger = $trigger
    Principal = $principal
    Settings = New-ScheduledTaskSettingsSet @options
    Description = 'Collect local SunPower PVS telemetry in SQLite.'
    Force = $true
}
Register-ScheduledTask @registration
