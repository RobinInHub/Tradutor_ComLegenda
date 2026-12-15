@echo off
cd /d "%~dp0"
py -3.12 -m venv .venv || (echo Instale o Python 3.12 && pause && exit /b 1)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Legenda PT.lnk'); $s.TargetPath='%~dp0Legenda.vbs'; $s.WorkingDirectory='%~dp0'; $s.Save()"
echo.
echo Pronto. Use o atalho "Legenda PT" na area de trabalho (ou Legenda.vbs).
pause
