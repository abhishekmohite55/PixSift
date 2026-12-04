@echo off
REM Double-click to start PixSift. Needs: Docker Desktop running, setup done once (see README.md).
cd /d "%~dp0"
docker compose up -d
if errorlevel 1 (
  echo.
  echo Docker is not running. Start Docker Desktop, wait until it says "Engine running", then try again.
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
pixsift ui
