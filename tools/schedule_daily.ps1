# Programme le suivi quotidien BVC dans le Planificateur de tâches Windows : du lundi au vendredi à 16h30
# (heure de ce PC). Tâche de l'utilisateur courant, lancée seulement quand la session est ouverte (aucun mot de passe).
#   Installer   : powershell -ExecutionPolicy Bypass -File tools\schedule_daily.ps1
#   Supprimer   : powershell -ExecutionPolicy Bypass -File tools\schedule_daily.ps1 -Remove
#   Tester      : Start-ScheduledTask -TaskName "Atlas Desk quotidien"
param([switch]$Remove, [string]$At = "16:30")
$name = "Atlas Desk quotidien"
if ($Remove) {
    Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Tâche supprimée : $name"
    return
}
$cmd = Join-Path $PSScriptRoot "run_daily.cmd"
$action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$cmd`"" -WorkingDirectory (Split-Path $PSScriptRoot -Parent)
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday -At $At
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 2) -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings `
    -Description "atlasdesk : RSS, analyse de la watchlist BVC, portefeuille fictif, score. Journal : reports\logs" -Force | Out-Null
$t = Get-ScheduledTask -TaskName $name
Write-Host "Tâche programmée : $name · lundi-vendredi à $At · prochaine exécution : $((Get-ScheduledTaskInfo -TaskName $name).NextRunTime)"
