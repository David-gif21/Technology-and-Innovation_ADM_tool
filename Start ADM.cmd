@echo off
setlocal
set "ADM_PYTHON=C:\Users\USER\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist "%ADM_PYTHON%" (
  echo The Python runtime used by ADM could not be found. Ask for the launcher path to be updated.
  pause
  exit /b 1
)
"%ADM_PYTHON%" "%~dp0adm_app.py"
if errorlevel 1 pause

