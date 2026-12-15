@echo off
cd /d "%~dp0"
py -3.12 -m venv .venv || (echo Instale o Python 3.12 && pause && exit /b 1)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
echo.
echo Pronto. Rode: .venv\Scripts\python main.py
pause
