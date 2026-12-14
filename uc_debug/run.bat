@echo off
rem UC 链路独立调试器启动脚本（双击即可）
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    where py >nul 2>nul
    if errorlevel 1 (
        echo [ERROR] 没有找到 python / py，请先安装 Python 3.10 并加入 PATH
        pause
        exit /b 1
    )
    py -3 main.py
) else (
    python main.py
)

if errorlevel 1 pause
