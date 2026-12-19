"""拾知 Windows 悬浮速记窗启动器：用浏览器小窗打开云版 ?float=1，并尽量设为始终置顶。"""

import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

DEFAULT_SERVER = "https://shizhi-cloud.streamlit.app"
CONFIG_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "ShizhiFloat"
CONFIG_FILE = CONFIG_DIR / "config.json"


def normalize_server(text):
    """规范化云端服务器地址；只接受 http/https，非法返回空字符串。"""
    value = str(text or "").strip().rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    return value


def find_browser():
    """返回可用的 Edge/Chrome 可执行文件路径。"""
    candidates = [
        Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Microsoft/Edge/Application/msedge.exe",
        Path(os.environ.get("PROGRAMFILES", "")) / "Microsoft/Edge/Application/msedge.exe",
        Path(os.environ.get("PROGRAMFILES", "")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return ""


def load_server():
    """读取上次保存的云端地址。"""
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        return normalize_server(data.get("server")) or ""
    except (OSError, ValueError):
        return ""


def save_server(server):
    """保存云端地址到当前用户 AppData（不保存密码或速记内容）。"""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps({"server": server}, ensure_ascii=False), encoding="utf-8")


def window_handles():
    """返回当前所有顶层窗口标题（仅读标题，用于找到刚打开的拾知小窗）。"""
    found = []
    if os.name != "nt":
        return found
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            buffer = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, buffer, 512)
            if buffer.value:
                found.append((int(hwnd), buffer.value))
        return True

    user32.EnumWindows(callback_type(callback), 0)
    return found


def pin_new_window(before):
    """在 12 秒内找到新出现的拾知小窗并用 Win32 SetWindowPos 设为置顶。"""
    if os.name != "nt":
        return False
    user32 = ctypes.windll.user32
    for _ in range(24):
        for hwnd, title in window_handles():
            if hwnd not in before and "拾知" in title:
                user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
                return True
        time.sleep(0.5)
    return False


def main():
    """入口：询问/读取服务器，启动桌面小窗。"""
    server = load_server()
    if not server:
        print("首次使用：请输入云端服务器地址（直接回车用公共云版）：")
        entered = input("[" + DEFAULT_SERVER + "] ").strip()
        server = normalize_server(entered or DEFAULT_SERVER)
    if not server:
        print("地址无效，需要 http:// 或 https:// 开头。")
        input("按回车退出…")
        return 1
    save_server(server)
    browser = find_browser()
    target = server + "/?float=1"
    if not browser:
        print("没有找到 Edge / Chrome。请用浏览器打开：" + target)
        try:
            import webbrowser
            webbrowser.open(target)
        except Exception:
            pass
        input("按回车退出…")
        return 1
    before = {hwnd for hwnd, _ in window_handles()}
    print("正在打开云端悬浮速记窗：" + target)
    subprocess.Popen([
        browser, "--app=" + target, "--window-size=420,680",
        "--no-first-run", "--no-default-browser-check",
    ])
    pinned = pin_new_window(before)
    if pinned:
        print("已打开并设为始终置顶。首次请在窗口里登录云端账号。")
    else:
        print("已打开小窗，但未能自动置顶（可能窗口标题未匹配或网络仍在加载）。请手动保留窗口。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
