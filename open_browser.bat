@echo off
rem open_browser.bat - wait for the SekaLingo backend, then open the frontend
rem usage: open_browser.bat <HOST> <PORT>
rem polls /api/status every 2s for up to 20 min (first-run installs take minutes)
set U=http://%1:%2/api/status
set S=http://%1:%2/
where curl >nul 2>nul
if errorlevel 1 goto :OPEN
for /l %%i in (1,1,600) do (
  curl -s -m 2 -o nul "%U%"
  if not errorlevel 1 goto :OPEN
  ping -n 3 127.0.0.1 >nul
)
:OPEN
start "" "%S%"
exit /b 0
