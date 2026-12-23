@echo off
rem First run creates a private Python environment in this folder, then starts DropFlow.
cd /d "%~dp0"
if not exist .venv\ready.txt (
  py -3.12 -m venv .venv || py -3 -m venv .venv || python -m venv .venv || goto failed
  .venv\Scripts\python -m pip install -r requirements.txt || goto failed
  echo ok> .venv\ready.txt
)
start "" .venv\Scripts\pythonw.exe DropFlow.pyw %*
exit /b 0
:failed
echo.
echo Setup failed. Python 3.10 or newer from python.org is required.
pause
exit /b 1
