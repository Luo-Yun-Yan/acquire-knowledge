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
set "LAN_IP="
for /f "usebackq delims=" %%i in (`powershell -NoProfile -Command "Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254*' -and $_.AddressState -eq 'Preferred' } | Select-Object -ExpandProperty IPAddress -Unique"`) do (
    set "LAN_IP=%%i"
    echo 本机局域网 IPv4：%%i
    echo 手机浏览器打开：http://%%i:8501
)
if not defined LAN_IP (
    echo 暂时取不到本机局域网 IPv4，请在命令行执行 ipconfig 查看 IPv4。
    echo 然后手机浏览器打开 http://电脑IP:8501
)
echo 电脑和手机要连同一个 WiFi；校园网有设备隔离时，可以让手机开热点、电脑连手机热点。
echo 有多个 IP 时，请用手机同一网络的那个（通常 WLAN 才是手机能访问的）。
echo 首次 Windows 防火墙弹窗请在「专用网络」点「允许访问」；电脑睡眠时手机会连不上。
echo 手机用 4G/5G 流量访问不了这个局域网地址。按 Ctrl+C 可停止。
".venv\Scripts\python.exe" -m streamlit run app.py --server.address 0.0.0.0 --server.port 8501
echo.
echo 服务已停止。
pause
endlocal
