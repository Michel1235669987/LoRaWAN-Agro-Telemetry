@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (echo Entorno virtual no encontrado. Consulte README.md. & pause & exit /b 1)
.venv\Scripts\python.exe app.py
pause
