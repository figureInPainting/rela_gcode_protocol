@echo off
cd /d "%~dp0"
python -c "import bleak, tkinter" >nul 2>&1
if errorlevel 1 (
    echo Python with Tk and Bleak is required. From this folder, run:
    echo python -m pip install -r requirements.txt
    pause
    exit /b 1
)
python ble_test_gui.py
if errorlevel 1 pause
