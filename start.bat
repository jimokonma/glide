@echo off
setlocal
cd /d "%~dp0"
set "VENV=.venv312"
set "PY=%~dp0%VENV%\Scripts\python.exe"
if exist "%VENV%\ready.txt" goto run

echo Setting Glide up. This takes several minutes the first time.
if exist "%PY%" goto packages
set "BASE=%LocalAppData%\Programs\Python\Python312\python.exe"
if exist "%BASE%" (
  "%BASE%" -m venv "%VENV%"
) else (
  py -3.12 -m venv "%VENV%"
)
if not exist "%PY%" (
  echo Could not find Python 3.12. Install it from python.org, then run this again.
  pause
  exit /b 1
)

:packages
"%PY%" -m pip install --disable-pip-version-check --log setup.log -r requirements.txt
if errorlevel 1 (
  echo.
  echo Installing the packages failed. The details are in setup.log.
  pause
  exit /b 1
)
echo.
echo Testing every part. The speech model downloads now, about 500 MB.
"%PY%" check.py
if errorlevel 1 (
  echo.
  echo Something did not pass. The details are in check.log.
  pause
  exit /b 1
)
echo ok> "%VENV%\ready.txt"

:run
start "" "%~dp0%VENV%\Scripts\pythonw.exe" main.py
powershell -NoProfile -Command "$d=[Environment]::GetFolderPath('Desktop'); $w=New-Object -ComObject WScript.Shell; $s=$w.CreateShortcut((Join-Path $d 'Glide.lnk')); $s.TargetPath='%~dp0%VENV%\Scripts\pythonw.exe'; $s.Arguments='main.py'; $s.WorkingDirectory='%CD%'; $s.Description='Glide by Jim Okonma'; $s.IconLocation='%~dp0glide_logo.ico'; $s.Save()"
