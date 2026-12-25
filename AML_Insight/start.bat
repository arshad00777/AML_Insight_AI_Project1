@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run setup.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -c "import fastapi,uvicorn,sklearn,numpy,scipy"
if errorlevel 1 (
  echo Missing dependencies. Run setup.bat first.
  pause
  exit /b 1
)
echo Dashboard: http://127.0.0.1:8000
echo Wait for Application startup complete.
".venv\Scripts\python.exe" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
pause
