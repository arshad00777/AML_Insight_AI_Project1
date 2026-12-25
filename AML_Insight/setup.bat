@echo off
cd /d "%~dp0"
echo Creating the project's virtual environment...
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv
  if errorlevel 1 (
    python -m venv .venv
  )
)
if not exist ".venv\Scripts\python.exe" (
  echo Install Python 3.11 or 3.12 and try again.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m ensurepip --upgrade
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -c "import fastapi,uvicorn,sklearn,numpy,scipy; print('Dependencies verified')"
if errorlevel 1 goto fail
echo Setup complete. Double-click start.bat.
pause
exit /b 0
:fail
echo Setup failed. Check your Python installation and internet access.
pause
exit /b 1
