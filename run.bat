@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title MAEVON

if not exist ".venv\Scripts\python.exe" (
    echo.
    echo  [ERROR] MAEVON is not installed yet.
    echo  Double-click install.bat first, then run this file again.
    echo.
    pause
    exit /b 1
)

if not exist ".env" (
    copy /y ".env.example" ".env" >nul 2>nul
    echo  Created a new .env file from the template.
)

set "KEYSET="
findstr /r /c:"^GROQ_API_KEY=[A-Za-z0-9_-][A-Za-z0-9_-]*" ".env" >nul 2>nul
if not errorlevel 1 set "KEYSET=1"
findstr /c:"your_groq_api_key_here" ".env" >nul 2>nul
if not errorlevel 1 set "KEYSET="

if not defined KEYSET (
    echo.
    echo  ----------------------------------------------------------------
    echo   No Groq API key found - MAEVON will start, but AI answers are
    echo   disabled until you add one. Document upload and search still work.
    echo.
    echo   1. Get a free key: https://console.groq.com/keys
    echo   2. In MAEVON open Settings ^> AI configuration and paste it
    echo      ^(or put it after GROQ_API_KEY= in the .env file^).
    echo  ----------------------------------------------------------------
    echo.
)

echo  Starting MAEVON ... your browser will open automatically.
echo  Keep this window open while you use MAEVON. Press Ctrl+C to stop.
echo.
".venv\Scripts\python.exe" run.py
if errorlevel 1 (
    echo.
    echo  [ERROR] MAEVON stopped with an error. Read the message above.
    echo  Common fix: another program uses port 5000. Add MAEVON_PORT=5050 to .env.
    echo.
    pause
    exit /b 1
)
pause
