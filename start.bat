@echo off
rem One-step launcher for Windows: double-click this file.
cd /d "%~dp0"
rem Pick a Python 3.9+ by running it. Looking for "python" on PATH is not enough: on Windows 10/11 it is often the
rem Microsoft Store stub (WindowsApps\python.exe), which is always on PATH, fails when run, and can hide a real Python.
set "PY="
py -3 -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>nul && set "PY=py -3"
if not defined PY for /f "delims=" %%P in ('where python 2^>nul') do if not defined PY (
  "%%P" -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>nul && set PY="%%P"
)
if not defined PY (
  echo Python 3.9 or newer is required. Get it from https://www.python.org/downloads/ and run this again.
  pause & exit /b 1
)
if not exist .venv\.installed (
  echo First run: setting things up, about a minute...
  %PY% -m venv .venv || (pause & exit /b 1)
  call .venv\Scripts\activate.bat
  python -m pip install --quiet --upgrade pip
  pip install --quiet . || (pause & exit /b 1)
  echo done> .venv\.installed
) else (
  call .venv\Scripts\activate.bat
)
rentmap %*
pause
