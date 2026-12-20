[CmdletBinding(SupportsShouldProcess)]
param()

$ErrorActionPreference = 'Stop'
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$taskName = 'SunPower Web Monitor - ' + $identity.User.Value
$runner = Join-Path $PSScriptRoot 'Run-SunPowerCollector.ps1'
$task = Get-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue
if (!$task) {
    return
}
if ($task.Actions.Count -ne 1 -or $task.Actions[0].Arguments -notlike "*$runner*") {
    throw 'The scheduled task belongs to a different collector checkout.'
}
if ($PSCmdlet.ShouldProcess($taskName, 'Stop and unregister the scheduled collector')) {
    if ($task.State -eq 'Running') {
        Stop-ScheduledTask -InputObject $task
    }
    Unregister-ScheduledTask -InputObject $task -Confirm:$false
}
