@echo off
cd /d "%~dp0"
echo =====================================
echo          PlantCare Launcher
echo =====================================
where py >nul 2>nul
if %errorlevel%==0 (
  py -m pip install -r requirements.txt
  if errorlevel 1 goto failed
  py app.py
) else (
  python -m pip install -r requirements.txt
  if errorlevel 1 goto failed
  python app.py
)
goto end
:failed
echo.
echo Installation failed. Check your internet connection and Python installation.
pause
:end
