@echo off
rem Démarre le Live Desk (http://localhost:8600). Lancé à l'ouverture de session par tools\schedule_live.ps1.
cd /d "%~dp0.."
if not exist reports\logs mkdir reports\logs
".venv\Scripts\python.exe" live_server.py >> reports\logs\live_server.log 2>&1
