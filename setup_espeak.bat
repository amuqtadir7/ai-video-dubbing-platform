@echo off
REM Setup script to download and configure espeak-ng for Windows
REM Run this as Administrator for best results

echo ============================================================
echo espeak-ng Setup for Windows (Command Line)
echo ============================================================C:\Users\ThinkPad\Desktop\new project\setup_espeak.bat
echo.

REM Create installation directory
set ESPEAK_DIR=C:\espeak-ng
if not exist "%ESPEAK_DIR%" mkdir "%ESPEAK_DIR%"
echo Installation directory: %ESPEAK_DIR%

REM Download using PowerShell
echo.
echo Downloading espeak-ng...
powershell -Command ^
  "try { ^
    $url = 'https://github.com/espeak-ng/espeak-ng/releases/download/1.51.1/espeak-ng-X64.zip'; ^
    $out = '%ESPEAK_DIR%\espeak-ng.zip'; ^
    Write-Host 'URL: ' $url; ^
    [System.Net.ServicePointManager]::SecurityProtocol = [System.Net.ServicePointManager]::SecurityProtocol -bor [System.Net.SecurityProtocolType]::Tls12; ^
    (New-Object System.Net.WebClient).DownloadFile($url, $out); ^
    Write-Host 'Downloaded to: ' $out; ^
  } catch { ^
    Write-Host 'Download failed:' $_.Exception.Message; ^
    exit 1; ^
  }"

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo Download failed. Please download manually from:
    echo https://github.com/espeak-ng/espeak-ng/releases
    echo.
    echo Then extract to: %ESPEAK_DIR%
    exit /b 1
)

REM Extract ZIP
echo.
echo Extracting espeak-ng...
powershell -Command "Expand-Archive -Path '%ESPEAK_DIR%\espeak-ng.zip' -DestinationPath '%ESPEAK_DIR%' -Force"

REM Clean up ZIP
del "%ESPEAK_DIR%\espeak-ng.zip"

REM Add to PATH
echo.
echo Adding to PATH...
setx PATH "%ESPEAK_DIR%\bin;!PATH!"

echo.
echo ============================================================
echo SUCCESS: espeak-ng installed and added to PATH
echo ============================================================
echo.
echo IMPORTANT: Close and reopen your terminal/PowerShell
echo Then run: python -c "import app; print(app.is_espeak_available())"
echo.
pause
