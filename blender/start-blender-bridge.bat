@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "BLENDER=C:\Users\xiaos\Desktop\blender-4.2.23-windows-x64\blender.exe"
if not exist "%BLENDER%" (
  echo Blender not found: %BLENDER%
  echo Edit start-blender-bridge.bat and set BLENDER to your blender.exe path.
  pause
  exit /b 1
)
start "" "%BLENDER%" --factory-startup --python "%~dp0blender_bridge.py" --window-geometry 100 80 1400 900
echo Started Blender with bridge on http://127.0.0.1:8765
