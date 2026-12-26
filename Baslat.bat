@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto :install
echo Dataset Studio - Python ortami hazirlaniyor...
where py >nul 2>nul
if errorlevel 1 (
  python -m venv .venv
) else (
  py -3 -m venv .venv
)
if errorlevel 1 goto :fail
:install
".venv\Scripts\python.exe" -c "import sys; sys.exit(sys.version_info < (3,11))"
if errorlevel 1 goto :fail
fc /b requirements.txt ".venv\studio-installed.txt" >nul 2>nul
if not errorlevel 1 goto :run
echo Ilk kurulum icin internet baglantisi gerekiyor.
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :fail
copy /Y requirements.txt ".venv\studio-installed.txt" >nul
:run
".venv\Scripts\python.exe" run.py
if errorlevel 1 goto :fail
exit /b 0
:fail
echo Baslatilamadi. Python 3.12, internet ve yukaridaki hatayi kontrol edin.
pause
exit /b 1
