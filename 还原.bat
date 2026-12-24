@echo off
chcp 65001 >nul
cd /d "%~dp0"
if "%~1"=="" (
  set /p GD=请输入游戏 game 目录路径（含 pigeon.exe）:
) else (
  set GD=%~1
)
python patch.py --restore --game-dir "%GD%"
pause
