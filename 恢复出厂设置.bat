@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ================================================
echo    SekaLingo - Factory Reset
echo ================================================
echo.

rem 1) stop the running server via server.pid in the user data dir
set UDD=%APPDATA%\PJSK例句检索
if exist "%UDD%\server.pid" (
  set /p OLD_PID=<"%UDD%\server.pid"
  echo Stopping the running server, PID %OLD_PID% ...
  taskkill /PID %OLD_PID% /F >nul 2>nul
  timeout /t 2 /nobreak >nul
)

rem 2) delete story data and index
if exist "data" (
  rmdir /s /q "data"
  echo Deleted story data and index - %~dp0data
) else (
  echo Story data folder is already empty
)

rem 3) delete user data (settings, favorites, checklists, pins, error marks)
if exist "%UDD%" (
  rmdir /s /q "%UDD%"
  echo Deleted user data - %UDD%
) else (
  echo User data folder is already empty
)

echo.
echo All data has been cleared. The next launch of launcher.bat starts
echo from a clean, first-run state.
pause
