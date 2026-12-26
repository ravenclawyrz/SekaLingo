@echo off
chcp 65001 >nul
title SekaLingo Launcher
cd /d "%~dp0"

if not exist "config.bat" (
  echo ERROR: config.bat not found next to this launcher.
  pause
  exit /b 1
)
call config.bat

if not defined MODE set MODE=wsl
if not defined HOST set HOST=127.0.0.1
if not defined PORT set PORT=8000

echo ================================================
echo    SekaLingo - Launcher
echo ================================================
echo.

if /i "%MODE%"=="win" goto :MODE_WIN

rem ================= WSL mode =================
echo Launch mode: WSL

where wsl >nul 2>nul
if errorlevel 1 (
  echo ERROR: WSL is not available on this computer.
  echo        Open PowerShell as administrator and run: wsl --install
  echo        Then restart and run this file again.
  pause
  exit /b 1
)

if not defined WSL_PROJECT_DIR (
  for /f "usebackq delims=" %%p in (`wsl wslpath "%~dp0"`) do set WSL_PROJECT_DIR=%%p
)

set WSL_CMD=wsl
if defined WSL_DISTRO set WSL_CMD=wsl -d %WSL_DISTRO%

echo Project in WSL: %WSL_PROJECT_DIR%
echo.
echo Starting server inside WSL. First run installs dependencies
echo automatically (1-2 minutes). Browser opens shortly.
echo Close this window to stop the service.
echo.
rem ---- wait for backend, then open the browser (polls up to 20 min) ----
start "" /min cmd /c "%~dp0open_browser.bat %HOST% %PORT%"
%WSL_CMD% -e bash "%WSL_PROJECT_DIR%start.sh" --host %HOST% --port %PORT% --no-browser
goto :DONE

rem ================= Windows mode =================
:MODE_WIN
echo Launch mode: Windows Python
set PYTHONUTF8=1

call :FIND_PY
if defined PY goto :HAVE_PY

echo.
echo Python 3.10 or newer was not found on this computer.
echo.
choice /c YN /m "Install Python 3.12 automatically now"
if errorlevel 2 goto :NO_PY

where winget >nul 2>nul
if errorlevel 1 (
  echo Winget not available. Opening the Python download page instead...
  start https://www.python.org/downloads/
  goto :NO_PY
)
echo Installing Python 3.12, this may take a few minutes...
winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
if errorlevel 1 (
  echo Installation failed. Opening the download page instead...
  start https://www.python.org/downloads/
  goto :NO_PY
)
echo Installation finished. Detecting Python again...
call :FIND_PY
if defined PY goto :HAVE_PY

:NO_PY
echo.
echo Please install Python 3.10+ and run this file again:
echo   https://www.python.org/downloads/
pause
exit /b 1

:HAVE_PY
echo [1/3] Using Python: %PY%

rem ---- repair a broken venv (exists but missing deps) ----
if exist ".venv-win\Scripts\python.exe" (
  ".venv-win\Scripts\python.exe" -c "import uvicorn" >nul 2>nul
  if errorlevel 1 rmdir /s /q ".venv-win"
)

if exist ".venv-win\Scripts\python.exe" (
  echo [1/3] Backend environment ready.
  rem ---- analysis deps - fugashi - needed for reading normalization and
  rem        form wildcards; install if missing, best effort ----
  ".venv-win\Scripts\python.exe" -c "import fugashi" >nul 2>nul
  if errorlevel 1 (
    echo [1/3] Installing analysis deps - fugashi - about 1 minute...
    ".venv-win\Scripts\pip" install -r backend\requirements_analysis.txt >nul 2>nul
    if errorlevel 1 (
      echo        WARNING: analysis deps - fugashi - failed to install.
      echo                 Reading normalization and form wildcards will be disabled.
    )
  )
) else (
  echo [1/3] First run: creating virtual environment and installing
  echo        backend dependencies. This takes 1-2 minutes...
  %PY% -m venv .venv-win
  if not exist ".venv-win\Scripts\python.exe" (
    echo        ERROR: Failed to create the virtual environment.
    echo        Please install Python 3.10+ from https://www.python.org/downloads/
    pause
    exit /b 1
  )
  ".venv-win\Scripts\pip" install -r backend\requirements.txt
  if errorlevel 1 (
    echo        ERROR: dependency installation failed. Check network and retry.
    pause
    exit /b 1
  )
  rem ---- analysis deps, best effort, degrade on failure ----
  ".venv-win\Scripts\pip" install -r backend\requirements_analysis.txt >nul 2>nul
  if errorlevel 1 (
    echo        WARNING: analysis deps - fugashi - failed to install.
    echo                 Reading normalization and form wildcards will be disabled.
  )
)

if exist "webapp\dist\index.html" (
  echo [2/3] Frontend ready.
) else (
  echo [2/3] WARNING: webapp\dist not found. Please re-download the full package.
)

if exist "data\story.db" (
  echo [3/3] Story data ready.
) else (
  echo [3/3] Story data not found. After the browser opens, click Update on
  echo        the guide page.
)

echo.
echo Starting server and opening browser at http://%HOST%:%PORT% ...
echo Close this window to stop the service.
echo.
rem ---- wait for backend, then open the browser ----
start "" /min cmd /c "%~dp0open_browser.bat %HOST% %PORT%"
".venv-win\Scripts\python" backend\main.py --no-browser --host %HOST% --port %PORT%
goto :DONE

rem ============ Python detection subroutine ============
:FIND_PY
set PY=
if defined WIN_PYTHON (
  if exist "%WIN_PYTHON%" set PY="%WIN_PYTHON%"
  exit /b 0
)
where py >nul 2>nul
if not errorlevel 1 (
  py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
  if not errorlevel 1 set PY=py -3
)
if not defined PY (
  python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
  if not errorlevel 1 set PY=python
)
if not defined PY (
  python3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
  if not errorlevel 1 set PY=python3
)
rem ---- winget-installed Python is not on PATH; probe known locations (newest first) ----
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python310\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
exit /b 0

:DONE
pause
