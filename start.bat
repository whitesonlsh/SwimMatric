@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

echo ============================================================
echo   SwimMatric - Swimming Meet Management System
echo ============================================================

set "PY_CMD="

for /f "delims=" %%P in ('where python 2^>nul') do (
    if not defined PY_CMD (
        "%%P" -c "import uvicorn, fastapi, xlrd, docx, openpyxl" >nul 2>&1
        if !errorlevel! equ 0 set "PY_CMD=%%P"
    )
)

if not defined PY_CMD (
    for %%C in (
        "%~dp0venv\Scripts\python.exe"
        "%~dp0.venv\Scripts\python.exe"
        "%USERPROFILE%\anaconda3\python.exe"
        "%USERPROFILE%\miniconda3\python.exe"
        "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
        "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
        "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    ) do (
        if not defined PY_CMD if exist %%C (
            %%C -c "import uvicorn, fastapi, xlrd, docx, openpyxl" >nul 2>&1
            if !errorlevel! equ 0 set "PY_CMD=%%~C"
        )
    )
)

if not defined PY_CMD (
    echo [SwimMatric] Dependencies not found in current Python. Installing requirements...
    python -m pip install -r requirements.txt
    if !errorlevel! neq 0 (
        echo [ERROR] Failed to install dependencies. Please check Python / pip.
        pause
        exit /b 1
    )
    set "PY_CMD=python"
)

echo [SwimMatric] Using Python: !PY_CMD!
"!PY_CMD!" run.py %*
if !errorlevel! neq 0 (
    echo.
    echo [SwimMatric] Server exited with error code !errorlevel!.
    pause
)
