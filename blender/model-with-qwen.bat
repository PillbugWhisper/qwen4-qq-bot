@echo off
chcp 65001 >nul
cd /d "%~dp0"
if "%~1"=="" (
  echo Usage: model-with-qwen.bat "你的建模需求"
  echo Example: model-with-qwen.bat "创建一个蓝色吉他"
  pause
  exit /b 1
)
set "PY=C:\Python312\python.exe"
if not exist "%PY%" (
  echo Python not found: %PY%
  pause
  exit /b 1
)
"%PY%" blender_agent.py %*
pause
