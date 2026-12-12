@echo off
setlocal
cd /d "%~dp0.."

if not exist ".venv\Scripts\python.exe" (
  echo Run setup.bat first: the build uses the same environment as the app.
  exit /b 1
)

echo Installing build tools...
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements-build.txt || exit /b 1

echo Packaging Klim (this takes a few minutes)...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean Klim.spec || exit /b 1

if not exist "dist\Klim\Klim.exe" (
  echo Build failed: dist\Klim\Klim.exe is missing.
  exit /b 1
)

echo.
echo Built dist\Klim\Klim.exe
echo Install it for this user with:  powershell -ExecutionPolicy Bypass -File tools\install_windows.ps1
endlocal
