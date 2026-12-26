@echo off
rem Open the web UI directly when the server is already running.
rem Uses HOST/PORT from config.bat.
cd /d "%~dp0"
if not exist "config.bat" (
  start http://127.0.0.1:8000
  exit /b 0
)
call config.bat
if not defined HOST set HOST=127.0.0.1
if not defined PORT set PORT=8000
start http://%HOST%:%PORT%
