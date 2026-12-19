"""拾知桌面置顶速记窗（tkinter，不依赖 streamlit）。"""

import os
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

try:
    import tkinter as tk
    from tkinter import messagebox
except Exception as exc:  # tkinter 缺失时仍给出可读提示
    tk = None
    messagebox = None
    TK_IMPORT_ERROR = exc
else:
    TK_IMPORT_ERROR = None

if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = BASE_DIR / "data.db"
DEFAULT_USERNAME = "local"

RECORD_COLUMNS = ("user_id", "type", "content", "title", "category", "created_at", "tags", "summary")
USER_COLUMNS = ("id", "username")


def make_title(text):
    """取文本第一句（按 。？！ 和换行切）的前 20 字作为标题。"""
    parts = [part.strip() for part in re.split(r"[。？！\n]", text) if part.strip()]
    return (parts[0] if parts else text.strip())[:20] or "桌面速记"


def db_error_text(exc):
    """把数据库错误转成可读提示，并保留原始错误原文。"""
    raw = str(exc)
    lower = raw.lower()
    if "no such table" in lower:
        hint = "data.db 缺少数据表，请先启动一次 app.py 初始化数据库。"
    elif "no such column" in lower:
        hint = "data.db 缺少字段，请先启动一次 app.py 自动迁移数据库。"
    elif "unable to open" in lower or "readonly" in lower or "permission" in lower:
        hint = "data.db 打不开或不可写，请检查文件权限。"
    elif "malformed" in lower or "not a database" in lower:
        hint = "data.db 不是可用的数据库文件，请先恢复备份。"
    else:
        hint = "data.db 操作失败。"
    return f"{hint}（原文：{raw}）"


def check_database():
    """检查 data.db 能否连接、所需表和字段是否齐全，返回是否可用和提示。"""
    if not DB_PATH.exists():
        return False, f"找不到 data.db：{DB_PATH}。请先启动一次 app.py 初始化数据库。"
    try:
        conn = sqlite3.connect(DB_PATH)
    except sqlite3.Error as exc:
        return False, db_error_text(exc)
    try:
        record_cols = [row[1] for row in conn.execute("PRAGMA table_info(records)")]
        if not record_cols:
            return False, "data.db 里还没有 records 表。请先启动一次 app.py 初始化数据库。"
        missing = [name for name in RECORD_COLUMNS if name not in record_cols]
        if missing:
            return False, "records 表缺少字段：" + "、".join(missing) + "。请先启动一次 app.py 自动迁移数据库。"
        user_cols = [row[1] for row in conn.execute("PRAGMA table_info(users)")]
        if not user_cols:
            return False, "data.db 里还没有 users 表。请先启动一次 app.py 初始化数据库。"
        missing = [name for name in USER_COLUMNS if name not in user_cols]
        if missing:
            return False, "users 表缺少字段：" + "、".join(missing) + "。请先启动一次 app.py 自动迁移数据库。"
        return True, "数据库检查通过。"
    except sqlite3.Error as exc:
        return False, db_error_text(exc)
    finally:
        conn.close()


def resolve_account(conn=None):
    """选择账号：DESKTOP_USER_ID 或 DESKTOP_USERNAME 无效时回退 local。"""
    own_conn = conn is None
    if own_conn:
        conn = sqlite3.connect(DB_PATH)
    try:
        note = ""
        row = None
        id_text = (os.environ.get("DESKTOP_USER_ID") or "").strip()
        name_text = (os.environ.get("DESKTOP_USERNAME") or "").strip()
        if id_text:
            try:
                wanted_id = int(id_text)
            except ValueError:
                note = "DESKTOP_USER_ID 不是数字，已回退 local。"
            else:
                row = conn.execute("SELECT id, username FROM users WHERE id = ?", (wanted_id,)).fetchone()
                if row is None:
                    note = f"找不到 user_id={wanted_id}，已回退 local。"
        elif name_text:
            row = conn.execute("SELECT id, username FROM users WHERE username = ?", (name_text,)).fetchone()
            if row is None:
                note = f"找不到用户「{name_text}」，已回退 local。"
        if row is None:
            row = conn.execute("SELECT id, username FROM users WHERE username = ?", (DEFAULT_USERNAME,)).fetchone()
            if row is None:
                raise ValueError("找不到默认账号 local，请先启动一次 app.py 初始化数据库。")
        return int(row[0]), str(row[1]), note
    finally:
        if own_conn:
            conn.close()


def save_note(text, username=None, user_id=None):
    """把文字作为 text 记录写入 data.db，返回记录 id；写入失败抛出可读错误。"""
    content = (text or "").strip()
    if not content:
        raise ValueError("内容不能为空。")
    ok, message = check_database()
    if not ok:
        raise ValueError(message)
    conn = sqlite3.connect(DB_PATH)
    try:
        row = None
        try:
            if user_id is not None:
                row = conn.execute("SELECT id, username FROM users WHERE id = ?", (int(user_id),)).fetchone()
            if row is None and username:
                row = conn.execute("SELECT id, username FROM users WHERE username = ?", (username,)).fetchone()
            if row is None:
                row = conn.execute(
                    "SELECT id, username FROM users WHERE username = ?", (DEFAULT_USERNAME,)
                ).fetchone()
            if row is None:
                raise ValueError("找不到默认账号 local，请先启动一次 app.py 初始化数据库。")
            created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cursor = conn.execute(
                "INSERT INTO records (user_id, type, content, title, category, created_at, tags, summary) "
                "VALUES (?, 'text', ?, ?, '', ?, '', ?)",
                (row[0], content, make_title(content), created_at, content[:60]),
            )
            conn.commit()
            return cursor.lastrowid
        except sqlite3.Error as exc:
            raise ValueError(db_error_text(exc)) from exc
    finally:
        conn.close()


def on_save(text_box, status, username, status_label=None):
    """按钮回调：保存文本框内容；成功和失败都留在窗口里显示。"""
    try:
        record_id = save_note(text_box.get("1.0", "end"), username=username)
    except Exception as exc:
        message = "保存失败：" + str(exc)
        status.set(message)
        if status_label is not None:
            status_label.config(fg="#b91c1c")
        try:
            messagebox.showerror("保存失败", message)
        except Exception:
            pass
        return
    text_box.delete("1.0", "end")
    status.set(f"已存入资料库（记录 #{record_id}，账号 {username}）。")
    if status_label is not None:
        status_label.config(fg="#15803d")


def center_window(root, width=480, height=360):
    """明确设置窗口大小并居中、置顶，避免窗口出现在屏幕外。"""
    root.update_idletasks()
    screen_w = max(1, root.winfo_screenwidth())
    screen_h = max(1, root.winfo_screenheight())
    x = max(0, (screen_w - width) // 2)
    y = max(0, (screen_h - height) // 2)
    root.geometry(f"{width}x{height}+{x}+{y}")
    root.minsize(420, 300)
    root.deiconify()
    root.lift()
    root.attributes("-topmost", True)


def run_window():
    """创建并运行始终置顶速记小窗；数据库/账号问题也会在窗口内显示。"""
    ok, db_message = check_database()
    try:
        account_id, username, account_note = resolve_account()
    except Exception as exc:
        account_id, username, account_note = None, DEFAULT_USERNAME, db_error_text(exc)
    root = tk.Tk()
    root.title("拾知 · 置顶速记")
    root.attributes("-topmost", True)
    account_line = f"存入账号：{username}"
    if account_note:
        account_line += f"（{account_note}）"
    tk.Label(root, text=account_line, anchor="w", justify="left", wraplength=450).pack(
        fill="x", padx=12, pady=(12, 4)
    )
    text_box = tk.Text(root, height=8, wrap="word")
    text_box.pack(fill="both", expand=True, padx=12, pady=4)
    status = tk.StringVar(value="写完点下面按钮，直接写入同一个 data.db" if ok else db_message)
    tk.Button(
        root, text="存进资料库", height=2,
        command=lambda: on_save(text_box, status, username, status_label),
    ).pack(fill="x", padx=12, pady=4)
    status_label = tk.Label(
        root, textvariable=status, anchor="w", justify="left", wraplength=450,
        fg="#475569" if ok else "#b91c1c",
    )
    status_label.pack(fill="x", padx=12, pady=(0, 10))
    center_window(root)
    root.after(80, lambda: (root.deiconify(), root.lift(), root.attributes("-topmost", True)))
    root.mainloop()


def show_fatal_error(message):
    """tkinter 无法使用或启动异常时写日志、打印并尽量用系统消息框显示原文。"""
    text = "拾知悬浮窗启动失败：" + str(message)
    try:
        log_path = BASE_DIR / "desktop-error.log"
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(datetime.now().strftime("%Y-%m-%d %H:%M:%S") + " " + text + "\n")
    except OSError:
        pass
    print(text, file=sys.stderr)
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, text, "拾知悬浮窗启动失败", 0x10)
    except Exception:
        pass


def main():
    """桌面小窗入口；tkinter 缺失或启动异常时留下可读错误，不静默退出。"""
    if tk is None:
        detail = (
            "无法加载 tkinter：" + str(TK_IMPORT_ERROR) + "\n"
            "请改用带 tkinter 的系统 Python，或在当前 Python 安装 Tk（Windows 的 Python 官方安装包请勾选 tcl/tk and IDLE）。"
        )
        show_fatal_error(detail)
        return 1
    try:
        run_window()
    except Exception as exc:
        show_fatal_error(exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
