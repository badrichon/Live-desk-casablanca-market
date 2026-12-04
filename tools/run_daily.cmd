@echo off
rem Lancé par le Planificateur de tâches Windows (tools\schedule_daily.ps1). Journal : reports\logs\
cd /d "%~dp0.."
if not exist reports\logs mkdir reports\logs
".venv\Scripts\python.exe" tools\daily.py --max-calls 30 >> reports\logs\scheduler.log 2>&1
