# Installation de atlasdesk (version Bourse de Casablanca) pour Windows PowerShell 5.1 et 7.
#   powershell -ExecutionPolicy Bypass -File .\install.ps1               coeur + Live Desk + TimesFM (PyTorch CPU)
#   powershell -ExecutionPolicy Bypass -File .\install.ps1 -NoTimesFM    sans TimesFM (volatilité EWMA)
#   powershell -ExecutionPolicy Bypass -File .\install.ps1 -Prices       + Playwright (mise à jour automatique des cours)
#   powershell -ExecutionPolicy Bypass -File .\install.ps1 -DryRun       affiche les commandes sans rien exécuter
param([switch]$DryRun, [switch]$NoTimesFM, [switch]$Prices)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Step([string]$text) { Write-Host ""; Write-Host $text -ForegroundColor Cyan }
function Invoke-Cmd([string]$exe, [string[]]$arguments) {
    Write-Host ("  > " + $exe + " " + ($arguments -join " "))
    if ($DryRun) { return }
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { throw "Échec (code $LASTEXITCODE) : $exe $($arguments -join ' ')" }
}
function Find-Python {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($v in @("3.12", "3.11", "3.13")) {
            $exe = & py "-$v" "-c" "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $exe) { return ([string]$exe).Trim() }
        }
    }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) {
        $ok = & $cmd.Source "-c" "import sys; print(int((3,11) <= sys.version_info[:2] < (3,14)))" 2>$null
        if ($ok -eq "1") { return $cmd.Source }
    }
    throw "Python 3.11, 3.12 ou 3.13 introuvable. Installez-le (python.org ou winget install Python.Python.3.12) puis relancez."
}

Step "[1/5] Python 3.11-3.13"
$python = Find-Python
Write-Host "  $python"

Step "[2/5] Environnement .venv"
$venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) { Invoke-Cmd $python @("-m", "venv", ".venv") } else { Write-Host "  .venv existe déjà" }
Invoke-Cmd $venvPy @("-m", "pip", "install", "--upgrade", "pip")
Invoke-Cmd $venvPy @("-m", "pip", "install", "-e", ".[live]")

Step "[3/5] TimesFM 3 (optionnel, PyTorch CPU, plusieurs centaines de Mo)"
if ($NoTimesFM) { Write-Host "  ignoré (-NoTimesFM) : la volatilité sera estimée par EWMA" }
else {
    Invoke-Cmd $venvPy @("-m", "pip", "install", "torch", "--index-url", "https://download.pytorch.org/whl/cpu")
    Invoke-Cmd $venvPy @("-m", "pip", "install", "-e", ".[timesfm]")
}

Step "[4/5] Mise à jour automatique des cours (optionnel)"
if ($Prices) {
    Invoke-Cmd $venvPy @("-m", "pip", "install", "-e", ".[prices]")
    Invoke-Cmd $venvPy @("-m", "playwright", "install", "chromium")
    Write-Host "  Activez-la avec GD_AUTO_PRICES=1 dans .env (usage personnel et privé uniquement)."
} else { Write-Host "  ignoré : ajoutez -Prices pour l'installer" }

Step "[5/5] Réglages"
if (Test-Path .env) { Write-Host "  .env existe déjà (votre clé est conservée)" }
elseif ($DryRun) { Write-Host "  > copy .env.example .env" }
else { Copy-Item .env.example .env; Write-Host "  .env créé : mettez votre GEMINI_API_KEY dedans" }

Step "Terminé."
Write-Host "  Cours : téléchargez l'historique de chaque valeur dans data\bvc\ (voir data\bvc\LISEZMOI.md)"
Write-Host "  Vérifier : .\.venv\Scripts\python.exe -m atlasdesk doctor"
Write-Host "  Live Desk : .\.venv\Scripts\python.exe live_server.py   puis http://localhost:8600"
