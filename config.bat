@echo off
rem ============================================================
rem  SekaLingo (Gogaku no Sekai) - Launcher Configuration
rem
rem  Edit this file with Notepad to change settings.
rem  IMPORTANT: save as ANSI/GBK encoding if you add Chinese text.
rem
rem  See README.md section "Launcher configuration (config.bat)"
rem  for details.
rem ============================================================

rem --- Launch mode -------------------------------------------------
rem   wsl = run the backend inside WSL (DEFAULT, no Windows Python needed)
rem   win = run the backend with Python installed on Windows
rem
set MODE=wsl

rem --- WSL mode options --------------------------------------------
rem  WSL distro name. Leave blank to use the default distro.
rem  Example: set WSL_DISTRO=Ubuntu-22.04
set WSL_DISTRO=

rem  Project directory inside WSL. Leave blank to auto-detect from
rem  the location of this launcher (uses wslpath, works for any path).
rem  Example: set WSL_PROJECT_DIR=/home/user/pjsk-search
set WSL_PROJECT_DIR=

rem --- Windows mode options ----------------------------------------
rem  Path to the Windows Python 3.10+ executable. Leave blank to
rem  auto-detect in this order: py -3, then python, then python3.
rem  Example: set WIN_PYTHON=C:\Python310\python.exe
set WIN_PYTHON=

rem --- Web address -------------------------------------------------
set HOST=127.0.0.1
set PORT=8000
