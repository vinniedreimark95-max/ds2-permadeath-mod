@echo off
title DS2 Permadeath Mod - Setup
color 0C
echo.
echo  ============================================
echo       DS2 PERMADEATH MOD - Setup
echo  ============================================
echo.

:: Aggiorna PATH per trovare Python appena installato
set "PATH=%LOCALAPPDATA%\Programs\Python\Python312\;%LOCALAPPDATA%\Programs\Python\Python312\Scripts\;%PATH%"

:: Controlla se Python e' installato
python --version >nul 2>&1
if errorlevel 1 (
    echo  [ERRORE] Python non trovato!
    echo  Scarica Python da: https://www.python.org/downloads/
    echo  Assicurati di spuntare "Add Python to PATH" durante l'installazione.
    echo.
    pause
    exit /b 1
)

echo  [1/3] Creazione ambiente virtuale...
if not exist "venv" (
    python -m venv venv
    if errorlevel 1 (
        echo  [ERRORE] Impossibile creare l'ambiente virtuale.
        pause
        exit /b 1
    )
)
echo        OK

echo  [2/3] Installazione dipendenze...
call venv\Scripts\activate.bat
pip install -r requirements.txt --quiet
if errorlevel 1 (
    echo  [ERRORE] Installazione dipendenze fallita.
    pause
    exit /b 1
)
echo        OK

echo  [3/3] Avvio DS2 Permadeath Mod...
echo.
echo  ============================================
echo.
python main.py

pause
