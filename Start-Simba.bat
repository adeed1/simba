@echo off
cd /d "%~dp0"
if not exist simba\app.py (echo Please extract the whole zip first. & pause & exit /b 1)
echo Installing. The first run downloads a few hundred MB.
py -m pip install -r requirements.txt || goto :fail
py setup_models.py || (echo. & echo A download failed. Read the message above, then press a key to start Simba anyway. & pause)
start "" pyw Simba.pyw
exit /b 0
:fail
echo.
echo Something failed. Take a photo of this window and send it.
pause
