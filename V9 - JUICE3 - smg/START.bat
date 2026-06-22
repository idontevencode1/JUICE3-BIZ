@echo off
echo ============================================
echo   NERV // SETUP + LAUNCH
echo ============================================
echo.

echo [1/3] Installing Python packages...
pip install flask beautifulsoup4 playwright lxml
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo ERROR: pip install failed. Make sure Python is installed and in your PATH.
    echo Download Python from https://www.python.org/downloads/
    echo IMPORTANT: Check "Add Python to PATH" during install.
    pause
    exit /b 1
)

echo.
echo [2/3] Installing Playwright browser (first time only)...
playwright install chromium
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo ERROR: Playwright browser install failed.
    pause
    exit /b 1
)

echo.
echo [3/3] Starting NERV Terminal...
echo.
python app.py
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo ============================================
    echo   NERV crashed. Error output is above.
    echo ============================================
)
pause
