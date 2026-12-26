# Starts the backend in its own window and the web app in this one. Close both to stop.
Set-Location $PSScriptRoot
if (-not (Test-Path web\node_modules)) { npm --prefix web install }
npm --prefix web run build
if (-not $?) { exit 1 }
Start-Process -FilePath .venv\Scripts\python.exe -ArgumentList 'langgraph_orchestrator.py', 'web'
Write-Host 'Open http://127.0.0.1:3000'
npm --prefix web run start
