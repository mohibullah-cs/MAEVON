@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title MAEVON - Install
echo.
echo  ==========================================
echo    MAEVON - installation
echo  ==========================================
echo.

set "PY="
call :findpython
if not defined PY call :askpath
if not defined PY goto :nopython

%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 goto :oldpython

%PY% -c "import sys; print(sys.version.split()[0])" > "%TEMP%\maevon_pyver.txt" 2>nul
set "PYVER=unknown"
set /p PYVER=<"%TEMP%\maevon_pyver.txt"
del "%TEMP%\maevon_pyver.txt" >nul 2>nul
echo [1/5] Python %PYVER% found.

if exist ".venv\Scripts\python.exe" (
    echo [2/5] Virtual environment already exists - reusing it.
) else (
    echo [2/5] Creating virtual environment in .venv ...
    %PY% -m venv .venv
    if errorlevel 1 goto :venvfail
)

set "VPY=%~dp0.venv\Scripts\python.exe"

echo [3/5] Updating pip ^(this can take a moment^) ...
"%VPY%" -m pip install --upgrade pip --disable-pip-version-check >nul 2>nul

echo [4/5] Installing MAEVON packages - this needs an internet connection ...
"%VPY%" -m pip install -r requirements.txt --disable-pip-version-check
if errorlevel 1 (
    echo.
    echo  The pinned package versions could not be installed on Python %PYVER%.
    echo  Trying the flexible versions instead ...
    "%VPY%" -m pip install -r requirements-flexible.txt --disable-pip-version-check
    if errorlevel 1 goto :pipfail
)

if not exist ".env" (
    copy /y ".env.example" ".env" >nul
    echo  Created .env from the template.
)

echo [5/5] Checking the installation ...
"%VPY%" selfcheck.py
if errorlevel 1 goto :checkfail

echo.
echo  ==========================================
echo    MAEVON is installed.
echo    1. Double-click run.bat to start it.
echo    2. In MAEVON open Settings ^> AI configuration
echo       and paste your free Groq API key
echo       ^(https://console.groq.com/keys^).
echo  ==========================================
echo.
pause
exit /b 0

:findpython
rem 1) the "py" launcher, 2) "python" on PATH (only if it really runs), 3) usual install folders
where py >nul 2>nul
if not errorlevel 1 (
    py -3 -c "import sys" >nul 2>nul
    if not errorlevel 1 (
        set PY=py -3
        exit /b 0
    )
)
python -c "import sys" >nul 2>nul
if not errorlevel 1 (
    set PY=python
    exit /b 0
)
for /d %%D in ("%LocalAppData%\Python\pythoncore-*") do if exist "%%D\python.exe" set PY="%%D\python.exe"
for /d %%D in ("%LocalAppData%\Programs\Python\Python3*") do if exist "%%D\python.exe" set PY="%%D\python.exe"
for /d %%D in ("%ProgramFiles%\Python3*") do if exist "%%D\python.exe" set PY="%%D\python.exe"
for /d %%D in ("C:\Python3*") do if exist "%%D\python.exe" set PY="%%D\python.exe"
exit /b 0

:askpath
echo  MAEVON could not find Python by itself.
echo.
echo  To find it: press the Windows key, type  python , right-click the
echo  "Python" result, choose "Open file location", right-click the Python
echo  shortcut there, choose "Properties" and copy the "Target" text.
echo  Paste it below ^(Ctrl+V or right-click^) and press Enter.
echo  Or just press Enter to quit.
echo.
set "PYIN="
set /p PYIN=Path to python.exe: 
if not defined PYIN exit /b 0
set "PYIN=%PYIN:"=%"
if not exist "%PYIN%" (
    echo  That file does not exist.
    exit /b 0
)
set PY="%PYIN%"
exit /b 0

:nopython
echo.
echo  [ERROR] Python was not found.
echo.
echo  Install Python 3.10 or newer from https://www.python.org/downloads/
echo  and tick "Add python.exe to PATH" on the first installer screen.
echo  Then run install.bat again.
goto :fail

:oldpython
echo  [ERROR] That Python is too old. MAEVON needs Python 3.10 or newer.
echo  Install a newer version from https://www.python.org/downloads/
goto :fail

:venvfail
echo  [ERROR] Could not create the virtual environment.
echo  Make sure this folder is not read-only. If it is inside OneDrive,
echo  move it to e.g. C:\MAEVON and run install.bat again.
goto :fail

:pipfail
echo.
echo  [ERROR] Packages could not be installed.
echo  - Check your internet connection or proxy settings.
echo  - If the message above mentions "no matching distribution" or "Visual C++",
echo    your Python version may be too new for a package. Install Python 3.13
echo    from python.org, delete the .venv folder, and run install.bat again.
goto :fail

:checkfail
echo.
echo  [ERROR] The installation check failed. Read the message above.
echo  See "Troubleshooting" in README.md.
goto :fail

:fail
echo.
pause
exit /b 1
