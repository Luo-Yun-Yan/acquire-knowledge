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
echo 正在启动拾知网页版（仅本机可访问）...
echo 几秒后会自动打开浏览器；关闭本窗口或按 Ctrl+C 可停止。
start "" /b ".venv\Scripts\python.exe" -c "import time, webbrowser; time.sleep(4); webbrowser.open('http://127.0.0.1:8501')"
".venv\Scripts\python.exe" -m streamlit run app.py
echo.
echo 服务已停止。如果上面有错误提示，请把报错原文发给维护者，或按 README 的「打不开时先看什么」检查。
pause
endlocal
