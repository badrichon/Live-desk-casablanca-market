# Démarre automatiquement le Live Desk à l'ouverture de votre session Windows (fenêtre masquée).
# Il redémarre de lui-même s'il s'arrête (3 essais, à 1 minute d'intervalle). Journal : reports\logs\live_server.log
#   Installer : powershell -ExecutionPolicy Bypass -File tools\schedule_live.ps1
#   Supprimer : powershell -ExecutionPolicy Bypass -File tools\schedule_live.ps1 -Remove
#   Démarrer maintenant : Start-ScheduledTask -TaskName "Atlas Desk Live"
param([switch]$Remove)
$name = "Atlas Desk Live"
if ($Remove) {
    Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Tâche supprimée : $name"
    return
}
$cmd = Join-Path $PSScriptRoot "start_live.cmd"
$action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$cmd`"" -WorkingDirectory (Split-Path $PSScriptRoot -Parent)
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Days 0) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -Hidden
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings `
    -Description "atlasdesk : Live Desk http://localhost:8600 (simulation, aucun ordre réel)" -Force | Out-Null
Write-Host "Tâche programmée : $name · à chaque ouverture de session · http://localhost:8600"
