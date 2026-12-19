@chcp 65001 >nul
@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo 找不到 .venv\Scripts\python.exe
    echo 请确认项目完整，并按 README 的「安装依赖」先装好依赖。
    pause
    exit /b 1
)
echo 正在启动手机可访问模式（0.0.0.0:8501）...
echo 电脑和手机要连同一个 WiFi；Windows 防火墙弹窗时请点「允许访问」。
echo 手机浏览器打开 http://电脑的IP:8501（电脑 IP 用 ipconfig 查看）。
echo 电脑睡眠时手机连不上；关闭本窗口或按 Ctrl+C 可停止。
start "" /b ".venv\Scripts\python.exe" -c "import time, webbrowser; time.sleep(4); webbrowser.open('http://127.0.0.1:8501')"
".venv\Scripts\python.exe" -m streamlit run app.py --server.address 0.0.0.0 --server.port 8501
echo.
echo 服务已停止。
pause
endlocal
