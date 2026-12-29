@echo off
chcp 65001 >nul
title 郑州大学教学评价工具
cd /d "%~dp0"

python --version >nul 2>&1
if errorlevel 1 (
    echo 未检测到 Python，请先安装 Python 3.10 及以上版本并勾选“Add to PATH”。
    pause
    exit /b 1
)

python -c "import websocket" >nul 2>&1
if errorlevel 1 (
    echo 首次运行，正在安装 websocket-client 依赖（直接使用本机 Edge/Chrome，无需下载浏览器内核）...
    python -m pip install -i https://pypi.org/simple websocket-client
    if errorlevel 1 (
        python -m pip install websocket-client
    )
)

python "zzu_eval_tool.py"
if errorlevel 1 pause
