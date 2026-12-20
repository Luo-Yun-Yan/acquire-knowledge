"""整理学习资料的本地小工具。"""

import base64
import hashlib
import html
import importlib.util
import ipaddress
import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlparse
from uuid import uuid4

import requests
import streamlit as st
import streamlit.components.v1 as components

APP_DIR = Path(__file__).resolve().parent
screen_ocr_component = components.declare_component(
    "shizhi_screen_ocr", path=str(APP_DIR / "static" / "screen_ocr")
)
remember_restore_component = components.declare_component(
    "shizhi_remember_restore", path=str(APP_DIR / "static" / "remember_restore")
)
_DATA_DIR_ENV = (os.environ.get("SHIZHI_DATA_DIR") or "").strip()
_DATA_DIR_SECRET = ""
if not _DATA_DIR_ENV:
    try:
        _DATA_DIR_SECRET = str(st.secrets.get("SHIZHI_DATA_DIR", "") or "").strip()
    except Exception:
        _DATA_DIR_SECRET = ""
_DATA_DIR_TEXT = _DATA_DIR_ENV or _DATA_DIR_SECRET
DATA_DIR_SOURCE = "环境变量" if _DATA_DIR_ENV else ("Streamlit Secrets" if _DATA_DIR_SECRET else "")
DATA_DIR = Path(_DATA_DIR_TEXT).expanduser().resolve() if _DATA_DIR_TEXT else None
DB_PATH = DATA_DIR / "data.db" if DATA_DIR is not None else None
FILES_DIR = DATA_DIR / "data" / "files" if DATA_DIR is not None else None
AVATARS_DIR = DATA_DIR / "data" / "avatars" if DATA_DIR is not None else None
VIDEOS_DIR = DATA_DIR / "data" / "videos" if DATA_DIR is not None else None
SHARE_UPLOADS_DIR = DATA_DIR / "data" / "share_uploads" if DATA_DIR is not None else None
TYPE_NAMES = {"text": "文本", "image": "图片", "file": "文件", "video": "视频"}
AI_URL = "https://api.deepseek.com/chat/completions"
AI_MODEL = "deepseek-flash"
DEFAULT_CHANNEL_NAME = "DeepSeek"
DEFAULT_CHANNEL_BASE_URL = "https://api.deepseek.com"
DEFAULT_CHANNEL_MODEL = "deepseek-flash"
API_TYPE_LABELS = {"deepseek": "DeepSeek", "openai": "其他 OpenAI 兼容接口"}
API_LABEL_TO_TYPE = {label: kind for kind, label in API_TYPE_LABELS.items()}
LOCAL_USERNAME = "local"
PBKDF2_ROUNDS = 200_000
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_\u4e00-\u9fff]{2,20}$")
APP_ICON = APP_DIR / "icon.png"
OCR_MAX_BYTES = 5 * 1024 * 1024
AVATAR_MAX_BYTES = 2 * 1024 * 1024
_OCR_ENGINE = None
REMEMBER_COOKIE_NAME = "shizhi_remember"
REMEMBER_TOKEN_DAYS = 30

TRANSLATE_LANGUAGE_OPTIONS = [
    "英语", "简体中文", "繁体中文", "日语", "韩语", "法语", "德语", "西班牙语",
    "俄语", "阿拉伯语", "葡萄牙语", "意大利语", "泰语", "越南语",
    "印度尼西亚语", "马来语", "印地语", "其他语言（手动填写）",
]
TRANSLATE_SOURCE_OPTIONS = ["自动检测"] + TRANSLATE_LANGUAGE_OPTIONS[:-1]

FEEDBACK_KINDS = ["功能建议", "问题反馈", "其他"]
FEEDBACK_STATUSES = ["未处理", "已处理"]
FEEDBACK_TITLE_MAX = 50
FEEDBACK_CONTENT_MAX = 1000
DEVICE_EDITION_URL = (os.environ.get("SHIZHI_DEVICE_URL") or "").strip()
if not DEVICE_EDITION_URL:
    try:
        DEVICE_EDITION_URL = str(st.secrets.get("SHIZHI_DEVICE_URL", "") or "").strip()
    except Exception:
        DEVICE_EDITION_URL = ""
if not DEVICE_EDITION_URL:
    DEVICE_EDITION_URL = "https://luo-yun-yan.github.io/acquire-knowledge/web/"
APK_DEVICE_URL = DEVICE_EDITION_URL.rstrip("/") + "/downloads/shizhi-device.apk"
APK_CLOUD_URL = DEVICE_EDITION_URL.rstrip("/") + "/downloads/shizhi-cloud.apk"
APK_DOWNLOAD_PAGE_URL = DEVICE_EDITION_URL.rstrip("/") + "/android-download.html"


def data_dir_problem():
    """检查 SHIZHI_DATA_DIR 是否已配置、独立且可写，返回问题文本，正常为空。"""
    if DATA_DIR is None:
        return (
            "未配置 SHIZHI_DATA_DIR。请把环境变量或 Streamlit Cloud Secrets 的 SHIZHI_DATA_DIR 设为服务器上独立的数据卷目录"
            "（Docker 部署示例为 /var/lib/shizhi），再启动拾知云版。"
        )
    try:
        root = APP_DIR.resolve()
        if DATA_DIR == root or root in DATA_DIR.parents:
            return (
                "SHIZHI_DATA_DIR 不能位于代码目录或它的子目录内，"
                "请改到服务器上的独立数据卷，例如 /var/lib/shizhi。"
            )
        if DATA_DIR.exists() and not DATA_DIR.is_dir():
            return f"SHIZHI_DATA_DIR 指向的路径不是目录：{DATA_DIR}"
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        probe = DATA_DIR / ".write-check"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        return f"SHIZHI_DATA_DIR 数据目录不可用：{DATA_DIR}（{exc}）"
    return ""

def current_cloud_url():
    """根据本次请求 Host 返回当前云版根地址；拿不到时返回空字符串。"""
    try:
        host = st.context.headers.get("Host") or st.context.headers.get("host")
        if not host:
            return ""
        host = str(host).strip().rstrip("/")
        scheme = "http" if host.startswith(("localhost", "127.0.0.1", "[::1]")) else "https"
        return f"{scheme}://{host}"
    except Exception:
        return ""


def deployment_checks(user_id):
    """返回部署与全接口配置自检项列表，每项为（名称、是否通过、说明）。"""
    checks = []
    problem = data_dir_problem()
    if problem:
        checks.append(("数据目录 SHIZHI_DATA_DIR", False, problem))
    else:
        checks.append((
            "数据目录 SHIZHI_DATA_DIR",
            True,
            f"已配置（来源：{DATA_DIR_SOURCE or '未识别'}）· {DATA_DIR} · 独立于代码目录且可写",
        ))
    db_ok = False
    db_detail = "数据目录不可用，无法检查数据库。"
    if not problem:
        try:
            with closing(sqlite3.connect(DB_PATH)) as conn:
                table_count = conn.execute(
                    "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                ).fetchone()[0]
                user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            db_ok = True
            db_detail = f"可读，共 {table_count} 张表、{user_count} 个账号；数据库位于数据目录"
        except sqlite3.Error as exc:
            db_detail = f"数据库检查失败（原文：{exc}）"
    checks.append(("服务器数据库", db_ok, db_detail))

    try:
        channels = list_channels(user_id)
        current_channel = next((item for item in channels if item["is_current"]), None)
        if current_channel and current_channel.get("has_key"):
            checks.append((
                "AI 接口渠道",
                True,
                f"已有 {len(channels)} 个渠道；当前 {current_channel['name']} · "
                f"{current_channel['model']} · API Key 已填写（不回显）",
            ))
        elif current_channel:
            checks.append((
                "AI 接口渠道",
                False,
                f"已有 {len(channels)} 个渠道，但当前「{current_channel['name']}」的 API Key 未填写；可到下方「模型与 API」填写",
            ))
        else:
            checks.append(("AI 接口渠道", False, "还没有设为当前的 API 渠道；可到下方新增。"))
    except (sqlite3.Error, KeyError, TypeError) as exc:
        checks.append(("AI 接口渠道", False, f"渠道检查失败（原文：{exc}）"))

    ocr_installed = importlib.util.find_spec("rapidocr_onnxruntime") is not None
    if not ocr_installed:
        checks.append(("OCR 图片转文字", False, "当前运行环境没有安装 OCR 组件，请部署管理员按依赖清单安装。"))
    else:
        ocr_engine, ocr_error = load_ocr_engine()
        checks.append((
            "OCR 图片转文字",
            ocr_engine is not None,
            "组件已安装，引擎可以正常加载；OCR 始终可用。" if ocr_engine is not None else "组件已安装，但引擎加载失败：" + ocr_error,
        ))
    checks.append((
        "API 请求依赖",
        importlib.util.find_spec("requests") is not None,
        "requests 可用" if importlib.util.find_spec("requests") is not None else "缺少 requests，请安装 requirements.txt",
    ))
    device_ok = DEVICE_EDITION_URL.startswith(("http://", "https://"))
    checks.append(("设备版入口", device_ok, DEVICE_EDITION_URL or "未配置 SHIZHI_DEVICE_URL"))
    cloud_url = current_cloud_url()
    checks.append(("当前云版地址", bool(cloud_url), cloud_url or "本次请求没有 Host；请在浏览器地址栏查看当前网址"))
    return checks


def normalize_server_url(text):
    """规范化用户填写的云端服务器地址，只接受 http/https，非法返回空字符串。"""
    value = str(text or "").strip()
    if not value:
        return ""
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    return value.rstrip("/")


def test_cloud_server(url):
    """尝试访问用户填写的云端服务器地址，返回（是否可达，说明）。"""
    try:
        response = requests.get(url, timeout=8, allow_redirects=True)
        ok = 200 <= response.status_code < 500
        return ok, f"服务器返回 HTTP {response.status_code}" + ("，地址可用。" if ok else "，请检查地址。")
    except requests.RequestException as exc:
        return False, f"连接失败（{exc.__class__.__name__}），请检查地址或网络。"


def show_cloud_server_switch(prefix):
    """画出云端服务器地址填写、保存测试和打开入口，供登录页与设置页复用。"""
    default_url = current_cloud_url() or "https://shizhi-cloud.streamlit.app"
    st.caption("填写别人/自己部署的云端版地址即可切换服务器；本页面不会迁移两边的数据。")
    chosen_url = st.text_input(
        "云端服务器地址",
        value=default_url,
        placeholder="https://你的服务器地址",
        key=f"{prefix}_cloud_server_url",
    )
    normalized = normalize_server_url(chosen_url)
    col_test, col_open = st.columns(2)
    if col_test.button("测试连接", key=f"{prefix}_test_cloud_server"):
        if not normalized:
            st.warning("请填写 http:// 或 https:// 开头的云端服务器地址。")
        else:
            ok, message = test_cloud_server(normalized)
            (st.success if ok else st.error)(message)
    if normalized:
        col_open.link_button("打开这个云端服务器", normalized, use_container_width=True)
    else:
        col_open.button("打开这个云端服务器", disabled=True, key=f"{prefix}_open_disabled")


def show_app_downloads(prefix):
    """画出两个 APK 的下载按钮（设备离线版 + 可配置服务器的云版）。"""
    show_wechat_apk_notice()
    st.markdown("#### 📱 下载 App（两个版本）")
    st.caption("Android 安装包：设备版离线可用；云版首次启动可填写公共云地址或自己的服务器地址。测试签名，安装时需允许未知来源。")
    col_device, col_cloud = st.columns(2)
    for column, label, filename in (
        (col_device, "下载设备版 APK（离线）", "shizhi-device.apk"),
        (col_cloud, "下载云版 APK（可填服务器）", "shizhi-cloud.apk"),
    ):
        path = APP_DIR / "web" / "downloads" / filename
        if path.exists():
            column.download_button(label, data=path.read_bytes(), file_name=filename,
                                   mime="application/vnd.android.package-archive",
                                   key=f"{prefix}_download_{filename}", use_container_width=True)
        else:
            column.warning(f"安装包 {filename} 尚未部署到当前服务器。")


def _backup_data_url(data, mime):
    """把附件字节编码成 data URL，供 JSON 备份内嵌。"""
    return "data:" + (mime or "application/octet-stream") + ";base64," + base64.b64encode(data).decode("ascii")


def export_backup_json(user_id):
    """导出当前用户全部资料（含附件 base64）为设备版兼容的 JSON 备份。"""
    items = []
    for record in list_records(user_id):
        item = {
            "type": record["type"],
            "title": record["title"],
            "summary": record["summary"],
            "content": record["content"] if record["type"] == "text" else "",
            "tags": split_list(record.get("tags") or ""),
            "createdAt": record.get("created_at") or "",
            "inbox": bool(record.get("inbox")),
        }
        if record["type"] != "text":
            path_text = record.get("content") or ""
            try:
                path = (DATA_DIR / path_text).resolve()
                path.relative_to(DATA_DIR.resolve())
                data = path.read_bytes()
                mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                item["fileName"] = Path(path_text).name
                item["mimeType"] = mime
                item["blobData"] = _backup_data_url(data, mime)
            except (OSError, ValueError):
                item["fileMissing"] = True
        if record.get("source_image"):
            try:
                source = (DATA_DIR / record["source_image"]).resolve()
                source.relative_to(DATA_DIR.resolve())
                mime = mimetypes.guess_type(source.name)[0] or "application/octet-stream"
                item["sourceImageData"] = _backup_data_url(source.read_bytes(), mime)
            except (OSError, ValueError):
                pass
        if record.get("source_url"):
            item["sourceUrl"] = record["source_url"]
        items.append(item)
    return {
        "format": "shizhi-web-backup",
        "version": 1,
        "exportedAt": datetime.now().astimezone().isoformat(),
        "items": items,
    }


def import_backup_json(user_id, raw_text):
    """把设备版/云版 JSON 备份追加导入当前账号，返回（新增数、跳过数、错误示例）。"""
    try:
        parsed = json.loads(raw_text)
    except (TypeError, ValueError):
        return 0, 0, ["这不是有效的 JSON 文件。"]
    if not isinstance(parsed, dict) or parsed.get("format") != "shizhi-web-backup" or not isinstance(parsed.get("items"), list):
        return 0, 0, ["这不是拾知的 JSON 备份文件（需要 format=shizhi-web-backup）。"]
    if len(parsed["items"]) > 5000:
        return 0, 0, ["单次备份最多导入 5000 条，请拆分后再试。"]
    added = 0
    skipped = 0
    notes = []
    for raw in parsed["items"]:
        try:
            if not isinstance(raw, dict) or raw.get("type") not in TYPE_NAMES:
                raise ValueError("类型无效")
            record_type = raw["type"]
            title = str(raw.get("title") or "").strip()[:100]
            if not title:
                raise ValueError("缺少标题")
            content = str(raw.get("content") or "").strip()
            summary = str(raw.get("summary") or "").strip()
            relative_path = ""
            if record_type == "text":
                if not content:
                    raise ValueError("文本资料正文为空")
            else:
                blob_data = raw.get("blobData")
                if not isinstance(blob_data, str) or not blob_data.startswith("data:") or ";base64," not in blob_data:
                    raise ValueError("附件缺少 base64 数据")
                header, encoded = blob_data.split(",", 1)
                mime = header[5:].split(";")[0] or raw.get("mimeType") or "application/octet-stream"
                data = base64.b64decode(encoded, validate=True)
                if len(data) > 100 * 1024 * 1024:
                    raise ValueError("附件超过 100MB 上限")
                safe_name = re.sub(r"[^A-Za-z0-9_.\-\u4e00-\u9fff]", "_", Path(str(raw.get("fileName") or "附件")).name) or "附件"
                filename = uuid4().hex + "_" + safe_name
                target_dir = VIDEOS_DIR if record_type == "video" else FILES_DIR
                target_dir.mkdir(parents=True, exist_ok=True)
                target = target_dir / filename
                target.write_bytes(data)
                relative_path = (Path("data") / ("videos" if record_type == "video" else "files") / filename).as_posix()
                content = relative_path
                if not summary:
                    summary = str(raw.get("content") or "").strip()[:500]
            tags = raw.get("tags") if isinstance(raw.get("tags"), list) else split_list(str(raw.get("tags") or ""))
            tag_list = []
            for tag in tags:
                tag = str(tag).strip()
                if tag and tag not in tag_list:
                    tag_list.append(tag)
            tag_list = tag_list[:20]
            inbox_flag = 1 if raw.get("inbox") else 0
            if inbox_flag:
                tag_list = []
            created_at = str(raw.get("createdAt") or "").strip()[:40] or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with closing(sqlite3.connect(DB_PATH)) as conn:
                for tag in tag_list:
                    conn.execute("INSERT OR IGNORE INTO tags (user_id, name, description, keywords) VALUES (?, ?, '', '')", (user_id, tag))
                conn.execute(
                    "INSERT INTO records (user_id, type, content, title, category, created_at, tags, summary, source_url, inbox) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        user_id, record_type, content, title, tag_list[0] if tag_list else "",
                        created_at, ",".join(tag_list), summary, str(raw.get("sourceUrl") or "")[:500], inbox_flag,
                    ),
                )
                conn.commit()
            added += 1
        except Exception as exc:
            skipped += 1
            if len(notes) < 5:
                notes.append(str(exc)[:120])
    return added, skipped, notes


DEFAULT_TAGS = [
    ("课程", "放课表、上课安排、课程通知", "课表,上课,课程,通知"),
    ("作业", "放作业要求、截止时间、提交方式", "作业,要求,截止,提交"),
    ("知识点", "放概念、定义、公式、定理", "概念,定义,公式,定理"),
    ("报错", "放程序报错、错误信息", "报错,错误,异常,error,exception,traceback"),
    ("其他", "放不属于以上几类的其他学习资料", ""),
]
BLOCKED_WORDS = [
    "暴力", "杀人", "砍人", "殴打", "绑架", "炸弹", "枪支",
    "色情", "裸体", "裸聊", "强奸", "嫖娼", "约炮",
    "赌博", "博彩", "赌球", "六合彩", "百家乐", "下注",
    "毒品", "吸毒", "贩毒", "冰毒", "海洛因", "大麻",
    "诈骗", "刷单", "洗钱", "冒充客服", "钓鱼网站",
]
REPORT_TYPE_NAMES = {
    "share": "分享",
    "share_comment": "分享评论",
    "post": "帖子",
    "post_comment": "帖子评论",
}
HEAT_FORMULA = "热度 = 浏览 + 点赞×2 + 收藏×3 + 评论×2"
VIDEO_MAX_BYTES = 100 * 1024 * 1024
SHARE_TITLE_MAX = 60
SHARE_IMAGE_MAX_BYTES = 10 * 1024 * 1024
SHARE_FILE_MAX_BYTES = 50 * 1024 * 1024
SHARE_VIDEO_MAX_BYTES = 100 * 1024 * 1024
SHARE_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp")
SHARE_VIDEO_EXTS = (".mp4", ".webm")
SHARE_CONFIRM_TEXT = (
    "本条内容（标题、摘要、正文/图片/视频）将被上传并存放在你部署的云服务器上，"
    "用于在分享区公开展示。是否确认？"
)
SHARE_UNAVAILABLE_TEXT = "目前此功能还在规划，使用时间待定"
DEFAULT_THEME = "black"
DEFAULT_FONT_SIZE = "medium"
THEME_LABELS = {
    "black": "黑", "white": "白", "blue": "蓝", "green": "绿",
    "red": "红", "orange": "橙", "yellow": "黄", "purple": "紫", "custom": "自定义",
}
THEME_LABEL_TO_KEY = {label: key for key, label in THEME_LABELS.items()}
FONT_SIZE_LABELS = {"small": "小", "medium": "中", "large": "大"}
FONT_SIZE_LABEL_TO_KEY = {label: key for key, label in FONT_SIZE_LABELS.items()}
FONT_SIZE_PX = {"small": 14, "medium": 16, "large": 19}
CUSTOM_THEME_KEYS = ("bg", "panel", "primary", "text", "muted")
CUSTOM_THEME_LABEL_LIST = {
    "bg": "背景色", "panel": "面板/卡片色", "primary": "主色",
    "text": "正文颜色", "muted": "辅助文字颜色",
}
CUSTOM_THEME_DEFAULT = {
    "bg": "#0f1115", "panel": "#171c24", "primary": "#60a5fa",
    "text": "#f5f7fa", "muted": "#b8c4d4",
}
THEME_COLORS = {
    "black": {
        "bg": "#0f1115", "panel": "#171c24", "sidebar": "#121821", "text": "#f5f7fa",
        "muted": "#b8c4d4", "border": "#3b485c", "primary": "#60a5fa",
        "primary_fg": "#0b1220", "input": "#111827", "button": "#243244",
        "button_fg": "#f5f7fa", "scheme": "dark",
    },
    "white": {
        "bg": "#ffffff", "panel": "#f8fafc", "sidebar": "#f3f4f6", "text": "#111827",
        "muted": "#4b5563", "border": "#cbd5e1", "primary": "#2563eb",
        "primary_fg": "#ffffff", "input": "#ffffff", "button": "#e5e7eb",
        "button_fg": "#111827", "scheme": "light",
    },
    "blue": {
        "bg": "#eaf3ff", "panel": "#ffffff", "sidebar": "#dbeafe", "text": "#0b2545",
        "muted": "#31557c", "border": "#94b8de", "primary": "#1d4ed8",
        "primary_fg": "#ffffff", "input": "#ffffff", "button": "#dbeafe",
        "button_fg": "#0b2545", "scheme": "light",
    },
    "green": {
        "bg": "#edf8f0", "panel": "#ffffff", "sidebar": "#d1fae5", "text": "#11351f",
        "muted": "#3e6650", "border": "#86c9a1", "primary": "#15803d",
        "primary_fg": "#ffffff", "input": "#ffffff", "button": "#d1fae5",
        "button_fg": "#11351f", "scheme": "light",
    },
    "red": {
        "bg": "#fff1f2", "panel": "#ffffff", "sidebar": "#ffe4e6", "text": "#3b0a0a",
        "muted": "#7f1d1d", "border": "#e8a3a3", "primary": "#b91c1c",
        "primary_fg": "#ffffff", "input": "#ffffff", "button": "#fee2e2",
        "button_fg": "#3b0a0a", "scheme": "light",
    },
    "orange": {
        "bg": "#fff7ed", "panel": "#ffffff", "sidebar": "#ffedd5", "text": "#3b1a05",
        "muted": "#7c4a1e", "border": "#f0b27a", "primary": "#c2410c",
        "primary_fg": "#ffffff", "input": "#ffffff", "button": "#ffedd5",
        "button_fg": "#3b1a05", "scheme": "light",
    },
    "yellow": {
        "bg": "#fffbeb", "panel": "#ffffff", "sidebar": "#fef3c7", "text": "#332a00",
        "muted": "#6b5600", "border": "#e5c76b", "primary": "#a16207",
        "primary_fg": "#ffffff", "input": "#ffffff", "button": "#fef3c7",
        "button_fg": "#332a00", "scheme": "light",
    },
    "purple": {
        "bg": "#f5f3ff", "panel": "#ffffff", "sidebar": "#ede9fe", "text": "#2e1065",
        "muted": "#5b3f8f", "border": "#c4b5fd", "primary": "#6d28d9",
        "primary_fg": "#ffffff", "input": "#ffffff", "button": "#ede9fe",
        "button_fg": "#2e1065", "scheme": "light",
    },
}

USAGE_TEXT = r"""
## 🧭 两个版本与数据归属
- **当前页面是自托管云版**：账号、资料、上传附件、分享、评论、反馈、渠道配置只保存在部署者设置的 `SHIZHI_DATA_DIR`（Docker 数据卷）中，不写开发者电脑，也不依赖某个固定的云服务商。
- **设备版**是纯静态 PWA：数据只存在使用者自己的手机或电脑浏览器 IndexedDB，没有云端账号和分享区。侧栏「打开拾知 · 设备版」可打开它。
- 两版不自动同步；设备版和云版「我的资料」都能导出/导入 JSON 备份（四类型含附件）。云端「设置 → 云端服务器填写」可填别的服务器地址并测试连接。

## 📚 资料库
- **位置**：左侧导航「我的资料」。
- **作用**：保存、搜索、筛选和管理当前登录账号自己的学习资料。
- **用法**：填标题、摘要、标签，粘贴文本或上传图片/文件/视频；可先用「自动整理」或「AI 整理」回填，再点保存。列表可搜索、按标签筛选、导出 Markdown 或 JSON 备份，可导入设备版/云版 JSON 备份（追加、不覆盖），可分享或删除。
- **注意**：标题和内容至少填一项；文本和普通上传二选一。你只能看到和修改自己的资料。删除资料时会删除原文件和 OCR 原图；已经公开的分享副本是独立副本。

## 🏷️ 标签管理
- **位置**：「我的资料」→「🏷️ 标签管理」。
- **作用**：自定义类别、说明和关键词，用于规则整理、分类热度和思维导图。
- **用法**：填新标签名、说明、关键词（逗号分隔），点「新增标签」；已有标签可改说明/关键词后保存。删除前要确认。
- **注意**：删除标签不删资料，只会摘掉资料上的该标签；同名标签在一个账号下不可重复。

## 🪄 自动整理与 AI 整理
- **位置**：「我的资料」添加区。
- **作用**：本地关键词规则（自动整理）或当前 API 渠道（AI 整理）根据正文推荐标题、摘要、标签。
- **用法**：输入文本后先点自动整理或 AI 整理，结果可修改，点保存才入库。AI 渠道到「设置 → 模型与 API」里新增和选择。
- **注意**：没有 API Key、网络不通、Key/模型错误、超时或返回格式不对会提示原因并退回本地规则；AI 整理只回填输入框。API Key 只保存在部署者服务器的数据库里，密码框输入、不回显、不写日志、不导出。

## 🧠 思维导图
- **位置**：左侧导航「思维导图」。
- **作用**：把当前账号资料按「标签 → 其他标签/命中关键词/未分类 → 标题」建成树形大纲。
- **用法**：打开自动生成，可导出 .md/.html；最近 24 小时新增的标题前带「新」。
- **注意**：每次打开从服务器数据库重建，不需要手动刷新。

## 🌐 分享区
- **位置**：左侧导航「分享区」。
- **作用**：浏览其他用户公开分享的文本、图片、文件、视频，并进行点赞、收藏、关注作者、评论、转发链接等互动。
- **用法**：顶部可切换「总热度区」「类热度区」「最新」或搜索。分享区顶部只有一份「📤 上传分享（文本 / 图片 / 文件 / 视频）」表单：类型可选，标题必填（≤60 字），正文/说明与标签可选；图片 png/jpg/jpeg/gif/webp/bmp ≤10MB，文件任意类型 ≤50MB，视频 mp4/webm ≤100MB。确认后写入分享表并保存附件；列表按类型用 st.write/st.image/st.download_button/st.video 展示。
- **注意**：文本、图片、文件、视频的分享附件保存在部署者服务器的 `data/share_uploads/`（在 SHIZHI_DATA_DIR 数据卷里）。热度 = 浏览 + 点赞×2 + 收藏×3 + 评论×2。作者可隐藏/取消隐藏自己的分享；浏览数每会话每条计一次；取消分享会清理评论、点赞、收藏和文件副本；关注是账号级。
- **分享前确认**：提交后出现确认框：「本条内容（标题、摘要、正文/图片/视频）将被上传并存放在你部署的云服务器上，用于在分享区公开展示。是否确认？」只有「确认」「取消」；确认才写库、落盘附件；取消不写入、不报错。

## 🏠 个人主页
- **位置**：左侧导航「个人主页」。
- **作用**：查看自己或别人的主页、帖子、资料分享和上传视频；可发帖（带图）、评论、删除自己的内容、关注作者。
- **注意**：主页内容是部署者服务器数据库里的数据；别人的帖子不能删除但可以举报。

## 🧰 功能运行
- **位置**：左侧导航「功能运行」。
- **作用**：悬浮窗、图片转文字、翻译、链接总结，共四个工具。
- **悬浮窗**：桌面 Edge/Chrome 点「打开画中画悬浮窗」会打开真正的置顶小窗（Document Picture-in-Picture，短时令牌免重新登录）。小窗有「快速存放」和「全屏识别」两个页签：快速存放可写文本、上传图片/文件/视频（可多选），都直接进「我的资料 → 待分类」，不自动分类；全屏识别授权共享整个屏幕后自动提取屏幕文字，只进入未保存草稿，点确认后才保存到待分类。电脑浏览器不支持时可用「备用：页面内速记窗」；手机 UA 会自动显示「📱 手机速记（页面内）」（同会话，存到待分类）。要真正悬浮在其他应用上方，需安卓云版 App 的「原生悬浮窗」；它保存到 App 本地「悬浮记录」，不同步云版待分类，权限由系统设置授予。
- **用法**：OCR 选图片后识别，可修改并保存；翻译输入文本后点翻译，可把译文保存为资料；链接总结粘贴公开网页链接，抓取后生成摘要/要点可修改保存。
- **注意**：翻译/链接总结走当前 API 渠道，失败退回原文或本地规则摘要；链接总结只抓公开网页，拒绝本机和内网地址，不绕过付费。

## ⚙️ 设置
- **位置**：左侧导航「设置」。
- **作用**：个人头像、外观、模型与 API 渠道、部署与配置自检、云端服务器填写/切换、设备版入口、两个 APK 下载入口。
- **用法**：头像 png/jpg ≤2MB；「模型与 API」可新增/编辑/删除/设为当前渠道并测试连接；渠道默认 DeepSeek 地址、deepseek-flash；Key 留空表示不修改。设置保存后按账号存服务器数据库。「云端服务器填写」填 http/https 地址可测试连接和打开其他服务器。

## 🎨 外观
- **位置**：「设置」→「🎨 外观」。
- **作用**：主题预设：黑、白、蓝、绿、红、橙、黄、紫；还可选择「自定义」组合 背景色、面板/卡片色、主色、正文颜色、辅助文字颜色。
- **用法**：选预设直接保存。自定义时调 5 个 color_picker，点保存；边框/侧栏/输入/按钮/主色上文字自动推导。字体大小可小/中/大。
- **注意**：保存前检查关键文字对比度，至少 4.5:1 才允许保存；默认黑色 + 中号字；外观按账号保存在服务器数据库。

## 💬 意见反馈
- **位置**：左侧导航「意见反馈」；设置页底部可导出我的反馈。
- **作用**：提交功能建议/问题反馈/其他意见（只保存在部署者服务器数据库，不对外发送）。
- **用法**：选择类型，填标题（≤50 字）、内容（≤1000 字）、联系方式、是否匿名；提交后会清空。普通用户只看自己的反馈和状态；管理员看全部并可改状态/写管理员备注。

## 👤 账号
- **位置**：未登录时的登录/注册页。
- **作用**：账号只存在部署者服务器的数据库；密码只存随机盐 + PBKDF2 哈希，不存明文。
- **用法**：首次部署空数据库时，先由「创建管理员」设置管理员用户名和密码；之后可在「注册」页注册普通用户，再登录。
- **注意**：管理员拥有反馈处理等权限，请不要在公开服务器使用弱密码；不提供任何默认管理员密码。

## 📱 手机使用与设备版
- 公开云端版：https://shizhi-cloud.streamlit.app 可在手机浏览器打开；用「设置 → 云端服务器填写」切换自己的自托管服务器地址。
- **两个 APK**：设备版 APK 离线用（数据在本机）；云版 APK 启动时可填公共云或自己的云端服务器。下载入口在云版登录页/「设置」/「功能运行」，也在设备版页面「安装 App」区。测试签名，安装时允许「安装未知应用」。APK 内已可直接下载另一版本/更新并拉起安装器。
- 设备版：在电脑或手机打开设备版网页（侧栏「打开拾知 · 设备版」或 GitHub Pages `/web/`），是 PWA，可安装到主屏幕；和云版不互通，可用 JSON 备份迁移。
- 云版是服务器版，需要联网访问服务器；不提供“手机访问电脑上的本机版”。
"""


def split_list(value):
    """把逗号分隔的文本拆成去空白、去重后的列表。"""
    items = []
    for item in (value or "").replace("，", ",").split(","):
        item = item.strip()
        if item and item not in items:
            items.append(item)
    return items


def valid_hex_color(value, fallback=None):
    """校验 #RRGGBB 颜色，合法返回小写值，否则返回 fallback 或空字符串。"""
    text = str(value or "").strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", text):
        return text.lower()
    return fallback if fallback is not None else ""


def hex_to_rgb(value):
    """把 #RRGGBB 颜色转成 0–255 的三通道元组。"""
    text = valid_hex_color(value, "#000000").lstrip("#")
    return tuple(int(text[index:index + 2], 16) for index in (0, 2, 4))


def rgb_to_hex(rgb):
    """把 0–255 的三通道转成 #rrggbb。"""
    return "#" + "".join(f"{max(0, min(255, round(value))):02x}" for value in rgb)


def mix_color(first, second, ratio):
    """把 second 按 ratio(0–1) 混入 first，返回 #rrggbb。"""
    left = hex_to_rgb(first)
    right = hex_to_rgb(second)
    return rgb_to_hex(tuple(a * (1 - ratio) + b * ratio for a, b in zip(left, right)))


def relative_luminance(value):
    """按 WCAG 相对亮度公式返回颜色的亮度。"""
    channels = []
    for part in hex_to_rgb(value):
        channel = part / 255
        channels.append(channel / 12.92 if channel <= 0.03928 else ((channel + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast_ratio(first, second):
    """返回两种颜色的 WCAG 对比度。"""
    high, low = sorted((relative_luminance(first), relative_luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def best_text_on(color):
    """在深色/白色正文色中挑选与底色对比度更高的一个。"""
    dark = "#111827"
    light = "#ffffff"
    return dark if contrast_ratio(dark, color) >= contrast_ratio(light, color) else light


def parse_custom_theme(raw):
    """把 custom_theme 列表或 JSON 文本解析成五色字典，缺失或非法颜色回退默认。"""
    if isinstance(raw, dict):
        data = raw
    else:
        try:
            data = json.loads(raw or "{}")
        except (TypeError, ValueError):
            data = {}
    if not isinstance(data, dict):
        data = {}
    return {
        key: valid_hex_color(data.get(key), CUSTOM_THEME_DEFAULT[key])
        for key in CUSTOM_THEME_KEYS
    }


def build_custom_theme(raw):
    """从 5 个自定义颜色推导侧栏、边框、输入、按钮等完整主题色。"""
    colors = parse_custom_theme(raw)
    background = colors["bg"]
    panel = colors["panel"]
    primary = colors["primary"]
    text = colors["text"]
    return {
        "bg": background,
        "panel": panel,
        "sidebar": mix_color(panel, background, 0.40),
        "text": text,
        "muted": colors["muted"],
        "border": mix_color(panel, text, 0.28),
        "primary": primary,
        "primary_fg": best_text_on(primary),
        "input": mix_color(panel, background, 0.15),
        "button": panel,
        "button_fg": text,
        "scheme": "light" if relative_luminance(background) > 0.4 else "dark",
    }


def validate_custom_theme(raw):
    """检查自定义五色的格式和关键文字对比度，返回错误列表（空表示合格）。"""
    if not isinstance(raw, dict):
        return ["自定义配色数据无效。"]
    errors = []
    for key in CUSTOM_THEME_KEYS:
        if not valid_hex_color(raw.get(key)):
            errors.append(f"{CUSTOM_THEME_LABEL_LIST[key]}需要 #RRGGBB 格式。")
    if errors:
        return errors
    colors = build_custom_theme(raw)
    checks = [
        ("正文/背景", colors["text"], colors["bg"]),
        ("正文/面板", colors["text"], colors["panel"]),
        ("辅助文字/背景", colors["muted"], colors["bg"]),
        ("辅助文字/面板", colors["muted"], colors["panel"]),
        ("主色按钮文字/主色", colors["primary_fg"], colors["primary"]),
        ("按钮文字/按钮", colors["button_fg"], colors["button"]),
    ]
    for label, foreground, background in checks:
        ratio = contrast_ratio(foreground, background)
        if ratio < 4.5:
            errors.append(f"{label}对比度不足（{ratio:.2f}:1，需要至少 4.5:1）。")
    return errors


def resolve_theme_colors(theme=None, custom_theme=None):
    """返回最终使用的完整色板；自定义色不合法时回退默认黑色。"""
    if theme == "custom":
        try:
            colors = parse_custom_theme(custom_theme)
            if not validate_custom_theme(colors):
                return build_custom_theme(colors)
        except (TypeError, ValueError):
            pass
        return THEME_COLORS[DEFAULT_THEME]
    return THEME_COLORS.get(theme, THEME_COLORS[DEFAULT_THEME])


def appearance_css(theme=None, font_size=None, custom_theme=None):
    """返回按账号主题色和字体大小生成的注入 CSS，不修改 config.toml。"""
    theme_key = theme if theme in THEME_LABELS else DEFAULT_THEME
    size_key = font_size if font_size in FONT_SIZE_PX else DEFAULT_FONT_SIZE
    color = resolve_theme_colors(theme_key, custom_theme)
    px = FONT_SIZE_PX[size_key]
    return f"""<style>
:root, .stApp {{
  --primary-color: {color['primary']};
  --background-color: {color['bg']};
  --secondary-background-color: {color['panel']};
  --text-color: {color['text']};
}}
html {{ font-size: {px}px !important; }}
html, body, .stApp, [data-testid="stAppViewContainer"] {{ background-color: {color['bg']} !important; color: {color['text']} !important; font-size: {px}px !important; }}
[data-testid="stHeader"] {{ background-color: {color['bg']} !important; }}
[data-testid="stSidebar"] {{ background-color: {color['sidebar']} !important; border-right: 1px solid {color['border']} !important; }}
[data-testid="stSidebar"] > div:first-child {{ background-color: {color['sidebar']} !important; }}
[data-testid="stMarkdownContainer"], [data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] li, .stApp label, .stApp h1, .stApp h2, .stApp h3, .stApp h4 {{ color: {color['text']} !important; }}
[data-testid="stCaptionContainer"], .stApp small {{ color: {color['muted']} !important; }}
.stApp a {{ color: {color['primary']} !important; }}
.stApp input, .stApp textarea, .stApp [contenteditable="true"], .stApp [data-baseweb="input"] > div, .stApp [data-baseweb="textarea"] > div, .stApp [data-baseweb="select"] > div {{ background-color: {color['input']} !important; color: {color['text']} !important; border-color: {color['border']} !important; }}
.stApp [data-baseweb="select"] * {{ color: {color['text']} !important; }}
.stApp [data-baseweb="menu"] {{ background-color: {color['panel']} !important; color: {color['text']} !important; }}
.stApp [data-testid="stFileUploaderDropzone"] {{ background-color: {color['input']} !important; color: {color['text']} !important; border-color: {color['border']} !important; }}
.stApp .stButton > button, .stApp .stDownloadButton > button, .stApp .stFormSubmitButton > button, .stApp .stLinkButton > a {{ background-color: {color['button']} !important; color: {color['button_fg']} !important; border: 1px solid {color['border']} !important; }}
.stApp .stButton > button:hover, .stApp .stDownloadButton > button:hover, .stApp .stFormSubmitButton > button:hover, .stApp .stLinkButton > a:hover {{ background-color: {color['primary']} !important; color: {color['primary_fg']} !important; }}
.stApp button[kind="primary"] {{ background-color: {color['primary']} !important; color: {color['primary_fg']} !important; border-color: {color['primary']} !important; }}
.stApp [data-testid="stAlert"], .stApp [data-testid="stAlertContainer"] {{ background-color: {color['panel']} !important; color: {color['text']} !important; border: 1px solid {color['border']} !important; }}
.stApp [data-testid="stAlert"] *, .stApp [data-testid="stAlertContainer"] * {{ color: {color['text']} !important; }}
.stApp [data-testid="stExpander"] details {{ background-color: {color['panel']} !important; border-color: {color['border']} !important; }}
.stApp [data-baseweb="tab-list"] {{ background-color: {color['panel']} !important; }}
.stApp [data-baseweb="tab"] {{ color: {color['muted']} !important; }}
.stApp [aria-selected="true"] {{ color: {color['text']} !important; }}
.stApp [data-baseweb="tab-highlight"] {{ background-color: {color['primary']} !important; }}
.stApp label, .stApp input, .stApp textarea, .stApp button, .stApp select {{ font-size: {px}px !important; }}
</style>"""


def save_appearance(user_id, theme, font_size, custom_theme=None):
    """把账号的主题色、字号和自定义五色存进 users 表，非法自定义色不保存。"""
    theme = theme if theme in THEME_LABELS else DEFAULT_THEME
    font_size = font_size if font_size in FONT_SIZE_PX else DEFAULT_FONT_SIZE
    custom_json = None
    if theme == "custom":
        if validate_custom_theme(custom_theme or {}):
            return False
        custom_json = json.dumps(parse_custom_theme(custom_theme), ensure_ascii=False)
    elif custom_theme is not None:
        custom_json = json.dumps(parse_custom_theme(custom_theme), ensure_ascii=False)
    with closing(sqlite3.connect(DB_PATH)) as conn:
        if custom_json is None:
            cursor = conn.execute(
                "UPDATE users SET theme = ?, font_size = ? WHERE id = ?",
                (theme, font_size, user_id),
            )
        else:
            cursor = conn.execute(
                "UPDATE users SET theme = ?, font_size = ?, custom_theme = ? WHERE id = ?",
                (theme, font_size, custom_json, user_id),
            )
        conn.commit()
        return cursor.rowcount > 0


def apply_appearance(user=None):
    """按当前账号的 theme/font_size/custom_theme 注入 CSS；未设置用黑色主题、中号字。"""
    theme = user.get("theme") if isinstance(user, dict) else DEFAULT_THEME
    font_size = user.get("font_size") if isinstance(user, dict) else DEFAULT_FONT_SIZE
    custom_theme = user.get("custom_theme") if isinstance(user, dict) else None
    st.markdown(appearance_css(theme, font_size, custom_theme), unsafe_allow_html=True)


def _ocr_error_detail(exc):
    """把 OCR 加载异常压成短诊断文本，不暴露内部堆栈。"""
    return f"{type(exc).__name__}: " + str(exc).replace("\n", " ")[:240]


def load_ocr_engine():
    """延迟加载 RapidOCR 引擎，返回引擎及可诊断的错误文本。"""
    global _OCR_ENGINE
    if _OCR_ENGINE is not None:
        return _OCR_ENGINE, ""
    if importlib.util.find_spec("rapidocr_onnxruntime") is None:
        return None, "当前运行环境没有安装 OCR 组件，请部署管理员按 requirements.txt 安装。"
    try:
        from rapidocr_onnxruntime import RapidOCR
    except Exception as exc:
        hint = "（服务器缺少 OpenGL 运行库）" if "libGL" in str(exc) else ""
        return None, "OCR 组件导入失败：" + _ocr_error_detail(exc) + hint
    try:
        _OCR_ENGINE = RapidOCR()
    except Exception as exc:
        hint = "（服务器缺少 OpenGL 运行库）" if "libGL" in str(exc) else ""
        return None, "OCR 引擎初始化失败：" + _ocr_error_detail(exc) + hint
    return _OCR_ENGINE, ""


def recognize_image(image_bytes):
    """识别图片字节里的文字，返回文字和错误提示，不把异常抛给用户。"""
    engine, error = load_ocr_engine()
    if engine is None:
        return "", error
    try:
        output = engine(image_bytes)
        raw = output[0] if isinstance(output, tuple) else output
        if raw is None:
            return "", ""
        if hasattr(raw, "txts"):
            texts = [str(item).strip() for item in raw.txts if str(item).strip()]
            return "\n".join(texts), ""
        texts = []
        for item in raw:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                text = item[1]
            elif isinstance(item, dict):
                text = item.get("txt") or item.get("text") or ""
            else:
                text = ""
            if isinstance(text, str) and text.strip():
                texts.append(text.strip())
        return "\n".join(texts), ""
    except Exception:
        return "", "OCR 识别失败，请换一张清晰的图片后重试。"


def validate_ocr_upload(upload):
    """校验 OCR 图片的类型、大小和非空，返回错误提示或空字符串。"""
    if upload is None:
        return "请先上传一张图片。"
    suffix = Path(upload.name or "").suffix.lower().lstrip(".")
    if suffix not in ("png", "jpg", "jpeg", "webp"):
        return "只支持 png / jpg / jpeg / webp 图片。"
    data = upload.getvalue()
    if not data:
        return "图片文件是空的，请换一张。"
    if len(data) > OCR_MAX_BYTES:
        return "图片不能超过 5MB。"
    return ""


def hash_password(password, salt):
    """用 PBKDF2-HMAC-SHA256 计算加盐密码哈希。"""
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt), PBKDF2_ROUNDS
    ).hex()


def validate_username(username):
    """校验用户名格式，合法返回空字符串，否则返回提示。"""
    if not USERNAME_PATTERN.fullmatch(username or ""):
        return "用户名需为 2–20 个字符，可用字母、数字、汉字或下划线。"
    return ""


def validate_password(password):
    """校验密码至少 8 位且同时包含字母和数字。"""
    if len(password or "") < 8 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "密码至少 8 位，且同时包含字母和数字。"
    return ""


def insert_user(conn, username, password, is_admin=0, seed=True):
    """在给定连接中插入用户并可选预置默认标签，返回新用户 id。"""
    salt = secrets.token_hex(16)
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor = conn.execute(
        "INSERT INTO users (username, password_hash, salt, is_admin, created_at) VALUES (?, ?, ?, ?, ?)",
        (username, hash_password(password, salt), salt, int(is_admin), created_at),
    )
    user_id = cursor.lastrowid
    if seed:
        conn.executemany(
            "INSERT OR IGNORE INTO tags (user_id, name, description, keywords) VALUES (?, ?, ?, ?)",
            [(user_id, name, description, keywords) for name, description, keywords in DEFAULT_TAGS],
        )
    return user_id


def create_user(username, password, is_admin=0):
    """注册新用户并预置默认标签，输入不合法时抛出 ValueError。"""
    username = (username or "").strip()
    error = validate_username(username) or validate_password(password or "")
    if error:
        raise ValueError(error)
    with closing(sqlite3.connect(DB_PATH)) as conn:
        exists = conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone()
        if exists:
            raise ValueError("用户名已被注册。")
        user_id = insert_user(conn, username, password, is_admin=is_admin)
        ensure_default_channel(conn, user_id)
        conn.commit()
    return user_id


def login_user(username, password):
    """校验用户名和密码，成功返回用户字典，否则返回 None。"""
    username = (username or "").strip()
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    if row is None:
        return None
    if secrets.compare_digest(row["password_hash"], hash_password(password or "", row["salt"])):
        return dict(row)
    return None


def get_user(user_id):
    """按 id 返回用户字典，不存在时返回 None。"""
    if user_id is None:
        return None
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def ensure_default_channel(conn, user_id):
    """确保账号至少有一个默认 DeepSeek 渠道，并让当前渠道保持有效。"""
    channel = conn.execute(
        "SELECT id FROM api_channels WHERE user_id = ? ORDER BY id LIMIT 1", (user_id,)
    ).fetchone()
    if channel is None:
        created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor = conn.execute(
            "INSERT INTO api_channels "
            "(user_id, name, kind, base_url, model, api_key, created_at) "
            "VALUES (?, ?, ?, ?, ?, '', ?)",
            (
                user_id,
                DEFAULT_CHANNEL_NAME,
                "deepseek",
                DEFAULT_CHANNEL_BASE_URL,
                DEFAULT_CHANNEL_MODEL,
                created_at,
            ),
        )
        channel_id = cursor.lastrowid
    else:
        channel_id = channel[0]
    row = conn.execute("SELECT current_channel_id FROM users WHERE id = ?", (user_id,)).fetchone()
    current_id = row[0] if row else 0
    valid = None
    if current_id:
        valid = conn.execute(
            "SELECT 1 FROM api_channels WHERE id = ? AND user_id = ?", (current_id, user_id)
        ).fetchone()
    if valid is None:
        conn.execute("UPDATE users SET current_channel_id = ? WHERE id = ?", (channel_id, user_id))


def seed_default_channels(conn):
    """给还没有 API 渠道的每个用户补一个预置 DeepSeek 渠道。"""
    for row in conn.execute("SELECT id FROM users ORDER BY id").fetchall():
        ensure_default_channel(conn, row[0])


def list_channels(user_id):
    """返回账号的渠道列表，不包含 API Key 明文，只带是否已填写标记。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT c.id, c.user_id, c.name, c.kind, c.base_url, c.model, c.created_at, "
            "CASE WHEN c.api_key != '' THEN 1 ELSE 0 END AS has_key, "
            "CASE WHEN c.id = COALESCE(u.current_channel_id, 0) THEN 1 ELSE 0 END AS is_current "
            "FROM api_channels c JOIN users u ON u.id = c.user_id "
            "WHERE c.user_id = ? ORDER BY c.id",
            (user_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_channel(channel_id, user_id=None):
    """按 id 返回渠道完整记录，仅供内部发起请求或编辑时使用。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        if user_id is None:
            row = conn.execute("SELECT * FROM api_channels WHERE id = ?", (channel_id,)).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM api_channels WHERE id = ? AND user_id = ?",
                (channel_id, user_id),
            ).fetchone()
    return dict(row) if row else None


def get_current_channel(user_id):
    """返回账号当前选中的 API 渠道完整记录，没有则返回 None。"""
    if user_id is None:
        return None
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT c.* FROM api_channels c JOIN users u ON u.id = c.user_id "
            "WHERE u.id = ? AND u.current_channel_id = c.id",
            (user_id,),
        ).fetchone()
    return dict(row) if row else None


def channel_api_url(base_url):
    """把 Base URL 规范成 OpenAI 兼容的 chat/completions 地址。"""
    url = (base_url or "").strip().rstrip("/")
    if not url:
        return ""
    if url.endswith("/chat/completions"):
        return url
    return url + "/chat/completions"


def channel_chat(channel, messages, timeout=30, max_tokens=None, response_format=None):
    """向指定渠道发消息，返回回复文本和原因；任何失败都不抛异常。"""
    if not channel:
        return "", "还没有可用的 API 渠道。"
    api_key = (channel.get("api_key") or "").strip()
    if not api_key:
        return "", "当前渠道还没有填写 API Key。"
    url = channel_api_url(channel.get("base_url") or "")
    if not url:
        return "", "当前渠道的 API 地址为空。"
    payload = {
        "model": (channel.get("model") or "").strip(),
        "messages": messages,
        "stream": False,
    }
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens
    if response_format is not None:
        payload["response_format"] = response_format
    try:
        response = requests.post(
            url,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=timeout,
        )
    except requests.Timeout:
        return "", "网络不通：请求超时。"
    except requests.ConnectionError:
        return "", "网络不通：连不上 API 地址。"
    except requests.RequestException:
        return "", "网络请求失败，请检查 API 地址。"
    if response.status_code >= 400:
        status = response.status_code
        if status in (401, 403):
            return "", "API Key 错误或没有权限。"
        if status == 404:
            return "", "模型名不对，或者 API 地址/接口路径不对。"
        if status == 429:
            return "", "请求太频繁或额度不足。"
        if status == 400:
            if "model" in (response.text or "").lower():
                return "", "模型名不对。"
            return "", "请求参数有误，可能是模型名不对。"
        return "", f"API 返回错误（HTTP {status}）。"
    try:
        data = response.json()
        content = data["choices"][0]["message"]["content"]
    except Exception:
        return "", "API 返回内容解析失败。"
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") if isinstance(part, dict) else str(part) for part in content
        )
    if not isinstance(content, str) or not content.strip():
        return "", "API 返回了空回复。"
    return content.strip(), ""


def add_channel(user_id, name, kind, base_url, model, api_key):
    """新增一个 API 渠道并返回 id；参数不合法时抛出 ValueError。"""
    name = (name or "").strip()
    base_url = (base_url or "").strip()
    model = (model or "").strip()
    if not name or not base_url or not model:
        raise ValueError("渠道名称、API 地址和模型名都要填写。")
    if kind not in API_TYPE_LABELS:
        raise ValueError("渠道类型不正确。")
    if not base_url.startswith(("http://", "https://")):
        raise ValueError("API 地址需以 http:// 或 https:// 开头。")
    with closing(sqlite3.connect(DB_PATH)) as conn:
        exists = conn.execute(
            "SELECT 1 FROM api_channels WHERE user_id = ? AND lower(name) = lower(?)",
            (user_id, name),
        ).fetchone()
        if exists:
            raise ValueError("渠道名称已存在。")
        cursor = conn.execute(
            "INSERT INTO api_channels "
            "(user_id, name, kind, base_url, model, api_key, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                user_id,
                name,
                kind,
                base_url,
                model,
                (api_key or "").strip(),
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            ),
        )
        channel_id = cursor.lastrowid
        row = conn.execute("SELECT current_channel_id FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None or not row[0]:
            conn.execute("UPDATE users SET current_channel_id = ? WHERE id = ?", (channel_id, user_id))
        conn.commit()
    return channel_id


def update_channel(user_id, channel_id, name, kind, base_url, model, api_key=None):
    """编辑自己的渠道；API Key 留空表示保持原 Key 不变。"""
    name = (name or "").strip()
    base_url = (base_url or "").strip()
    model = (model or "").strip()
    if not name or not base_url or not model:
        raise ValueError("渠道名称、API 地址和模型名都要填写。")
    if kind not in API_TYPE_LABELS:
        raise ValueError("渠道类型不正确。")
    if not base_url.startswith(("http://", "https://")):
        raise ValueError("API 地址需以 http:// 或 https:// 开头。")
    with closing(sqlite3.connect(DB_PATH)) as conn:
        owned = conn.execute(
            "SELECT 1 FROM api_channels WHERE id = ? AND user_id = ?", (channel_id, user_id)
        ).fetchone()
        if owned is None:
            raise ValueError("渠道不存在。")
        duplicate = conn.execute(
            "SELECT 1 FROM api_channels WHERE user_id = ? AND lower(name) = lower(?) AND id != ?",
            (user_id, name, channel_id),
        ).fetchone()
        if duplicate:
            raise ValueError("渠道名称已存在。")
        conn.execute(
            "UPDATE api_channels SET name = ?, kind = ?, base_url = ?, model = ? "
            "WHERE id = ? AND user_id = ?",
            (name, kind, base_url, model, channel_id, user_id),
        )
        if api_key is not None and api_key.strip():
            conn.execute(
                "UPDATE api_channels SET api_key = ? WHERE id = ? AND user_id = ?",
                (api_key.strip(), channel_id, user_id),
            )
        conn.commit()


def delete_channel(user_id, channel_id):
    """删除自己的渠道；若删的是当前渠道，自动选择剩余的第一个渠道。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        owned = conn.execute(
            "SELECT 1 FROM api_channels WHERE id = ? AND user_id = ?", (channel_id, user_id)
        ).fetchone()
        if owned is None:
            return False
        conn.execute("DELETE FROM api_channels WHERE id = ? AND user_id = ?", (channel_id, user_id))
        row = conn.execute("SELECT current_channel_id FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is not None and row[0] == channel_id:
            first = conn.execute(
                "SELECT id FROM api_channels WHERE user_id = ? ORDER BY id LIMIT 1", (user_id,)
            ).fetchone()
            conn.execute(
                "UPDATE users SET current_channel_id = ? WHERE id = ?",
                (first[0] if first else 0, user_id),
            )
        conn.commit()
    return True


def set_current_channel(user_id, channel_id):
    """把自己的一个渠道设为当前使用，成功返回 True。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        row = conn.execute(
            "SELECT 1 FROM api_channels WHERE id = ? AND user_id = ?", (channel_id, user_id)
        ).fetchone()
        if row is None:
            return False
        conn.execute("UPDATE users SET current_channel_id = ? WHERE id = ?", (channel_id, user_id))
        conn.commit()
    return True


def init_db():
    """初始化全部数据表；新库不创建默认账号，由首次设置页创建管理员。"""
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    AVATARS_DIR.mkdir(parents=True, exist_ok=True)
    VIDEOS_DIR.mkdir(parents=True, exist_ok=True)
    SHARE_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB_PATH)) as conn:
        old_labels = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'labels'"
        ).fetchone() is not None
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                is_admin INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tags (
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                keywords TEXT NOT NULL DEFAULT '',
                UNIQUE(user_id, name)
            )
            """
        )
        user_cols = [row[1] for row in conn.execute("PRAGMA table_info(users)")]
        if "avatar_path" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN avatar_path TEXT NOT NULL DEFAULT ''")
        if "current_channel_id" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN current_channel_id INTEGER NOT NULL DEFAULT 0")
        if "theme" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN theme TEXT NOT NULL DEFAULT 'black'")
        if "font_size" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN font_size TEXT NOT NULL DEFAULT 'medium'")
        if "custom_theme" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN custom_theme TEXT NOT NULL DEFAULT ''")
        local = conn.execute("SELECT id FROM users WHERE username = ?", (LOCAL_USERNAME,)).fetchone()
        local_id = local[0] if local is not None else None
        if old_labels and local_id is not None:
            old = conn.execute("SELECT name, description, keywords FROM labels ORDER BY rowid").fetchall()
            conn.executemany(
                "INSERT OR IGNORE INTO tags (user_id, name, description, keywords) VALUES (?, ?, ?, ?)",
                [(local_id, row[0], row[1], row[2]) for row in old],
            )
            conn.execute("DROP TABLE labels")
        had_records = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'records'"
        ).fetchone() is not None
        if not had_records:
            conn.execute(
                """
                CREATE TABLE records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    type TEXT NOT NULL CHECK (type IN ('text', 'image', 'file', 'video')),
                    content TEXT NOT NULL,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    tags TEXT NOT NULL DEFAULT '',
                    summary TEXT NOT NULL DEFAULT '',
                    source_image TEXT NOT NULL DEFAULT '',
                    source_url TEXT NOT NULL DEFAULT '',
                    hidden INTEGER NOT NULL DEFAULT 0,
                    inbox INTEGER NOT NULL DEFAULT 0
                )
                """
            )
        else:
            migrate_records(conn, local_id)
            migrate_records_video(conn)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS shares (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                record_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                tags TEXT NOT NULL DEFAULT '',
                content TEXT NOT NULL,
                type TEXT NOT NULL DEFAULT 'text',
                created_at TEXT NOT NULL,
                likes INTEGER NOT NULL DEFAULT 0,
                hidden INTEGER NOT NULL DEFAULT 0,
                UNIQUE(user_id, record_id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS comments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                share_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                hidden INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        share_cols = [row[1] for row in conn.execute("PRAGMA table_info(shares)")]
        if "views" not in share_cols:
            conn.execute("ALTER TABLE shares ADD COLUMN views INTEGER NOT NULL DEFAULT 0")
        if "favorites" not in share_cols:
            conn.execute("ALTER TABLE shares ADD COLUMN favorites INTEGER NOT NULL DEFAULT 0")
        if "owner_hidden" not in share_cols:
            conn.execute("ALTER TABLE shares ADD COLUMN owner_hidden INTEGER NOT NULL DEFAULT 0")
        if "file_path" not in share_cols:
            conn.execute("ALTER TABLE shares ADD COLUMN file_path TEXT NOT NULL DEFAULT ''")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS share_favorites (
                share_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(share_id, user_id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS follows (
                follower_id INTEGER NOT NULL,
                author_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(follower_id, author_id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS share_likes (
                share_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                UNIQUE(share_id, user_id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS api_channels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'deepseek',
                base_url TEXT NOT NULL,
                model TEXT NOT NULL,
                api_key TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                content TEXT NOT NULL,
                image_path TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                hidden INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS post_comments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                post_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                hidden INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                target_type TEXT NOT NULL,
                target_id INTEGER NOT NULL,
                reporter_id INTEGER NOT NULL,
                reason TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                kind TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                contact TEXT NOT NULL DEFAULT '',
                anonymous INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT '未处理',
                admin_note TEXT NOT NULL DEFAULT ''
            )
            """
        )
        feedback_cols = [row[1] for row in conn.execute("PRAGMA table_info(feedback)")]
        if "admin_note" not in feedback_cols:
            conn.execute("ALTER TABLE feedback ADD COLUMN admin_note TEXT NOT NULL DEFAULT ''")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_records_user ON records(user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tags_user ON tags(user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_shares_user ON shares(user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_api_channels_user ON api_channels(user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_comments_share ON comments(share_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_share_favorites_share ON share_favorites(share_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_follows_author ON follows(author_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_feedback_user ON feedback(user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_posts_user ON posts(user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_post_comments_post ON post_comments(post_id)")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS float_tokens (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                expires_at REAL NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_float_tokens_expires ON float_tokens(expires_at)")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS screen_ocr_drafts (
                user_id INTEGER PRIMARY KEY,
                content TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS remember_tokens (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                expires_at REAL NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_remember_tokens_user ON remember_tokens(user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_remember_tokens_expires ON remember_tokens(expires_at)")
        seed_default_channels(conn)
        conn.commit()


def migrate_records(conn, local_id):
    """给旧 records 表补列，并把还没归属的记录交给 local 账号。"""
    cols = [row[1] for row in conn.execute("PRAGMA table_info(records)")]
    if "tags" not in cols:
        conn.execute("ALTER TABLE records ADD COLUMN tags TEXT NOT NULL DEFAULT ''")
        conn.execute("UPDATE records SET tags = category")
    if "summary" not in cols:
        conn.execute("ALTER TABLE records ADD COLUMN summary TEXT NOT NULL DEFAULT ''")
        conn.execute("UPDATE records SET summary = substr(content, 1, 60) WHERE type = 'text'")
    if "user_id" not in cols:
        conn.execute("ALTER TABLE records ADD COLUMN user_id INTEGER NOT NULL DEFAULT 0")
    if "source_image" not in cols:
        conn.execute("ALTER TABLE records ADD COLUMN source_image TEXT NOT NULL DEFAULT ''")
    if "source_url" not in cols:
        conn.execute("ALTER TABLE records ADD COLUMN source_url TEXT NOT NULL DEFAULT ''")
    if "hidden" not in cols:
        conn.execute("ALTER TABLE records ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0")
    if local_id is not None:
        conn.execute("UPDATE records SET user_id = ? WHERE user_id IS NULL OR user_id = 0", (local_id,))


def migrate_records_video(conn):
    """旧 records 的 CHECK 不含 video 时重建表（保留全部列和 id），并确保 hidden 列存在。"""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'records'"
    ).fetchone()
    sql = row[0] if row and row[0] else ""
    if "'video'" not in sql:
        old_cols = [item[1] for item in conn.execute("PRAGMA table_info(records)")]
        conn.execute("ALTER TABLE records RENAME TO records_old")
        conn.execute(
            """
            CREATE TABLE records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                type TEXT NOT NULL CHECK (type IN ('text', 'image', 'file', 'video')),
                content TEXT NOT NULL,
                title TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                tags TEXT NOT NULL DEFAULT '',
                summary TEXT NOT NULL DEFAULT '',
                source_image TEXT NOT NULL DEFAULT '',
                source_url TEXT NOT NULL DEFAULT '',
                hidden INTEGER NOT NULL DEFAULT 0,
                    inbox INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        wanted = [
            "id", "user_id", "type", "content", "title", "category", "created_at",
            "tags", "summary", "source_image", "source_url", "hidden",
        ]
        common = [name for name in wanted if name in old_cols]
        columns = ", ".join(common)
        conn.execute(f"INSERT INTO records ({columns}) SELECT {columns} FROM records_old")
        conn.execute("DROP TABLE records_old")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_records_user ON records(user_id)")
    cols = [item[1] for item in conn.execute("PRAGMA table_info(records)")]
    if "hidden" not in cols:
        conn.execute("ALTER TABLE records ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0")
    if "inbox" not in cols:
        conn.execute("ALTER TABLE records ADD COLUMN inbox INTEGER NOT NULL DEFAULT 0")


def get_tags(user_id):
    """按创建顺序返回指定用户的全部标签。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT name, description, keywords FROM tags WHERE user_id = ? ORDER BY rowid",
            (user_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def add_tag(user_id, name, description, keywords):
    """为指定用户新增标签，名称重复时由数据库报错。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute(
            "INSERT INTO tags (user_id, name, description, keywords) VALUES (?, ?, ?, ?)",
            (user_id, name.strip(), description.strip(), ",".join(split_list(keywords))),
        )
        conn.commit()


def update_tag(user_id, name, description, keywords):
    """按名称更新指定用户标签的说明和关键词。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute(
            "UPDATE tags SET description = ?, keywords = ? WHERE user_id = ? AND name = ?",
            (description.strip(), ",".join(split_list(keywords)), user_id, name),
        )
        conn.commit()


def delete_tag(user_id, name):
    """删除指定用户的标签并从他的记录中去掉它，记录本身保留。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute("DELETE FROM tags WHERE user_id = ? AND name = ?", (user_id, name))
        records = conn.execute(
            "SELECT id, tags FROM records WHERE user_id = ? ORDER BY id", (user_id,)
        ).fetchall()
        for record_id, tags in records:
            tag_list = split_list(tags)
            if name in tag_list:
                tag_list = [tag for tag in tag_list if tag != name]
                conn.execute(
                    "UPDATE records SET tags = ?, category = ? WHERE id = ? AND user_id = ?",
                    (",".join(tag_list), tag_list[0] if tag_list else "", record_id, user_id),
                )
        conn.commit()


def add_record(user_id, record_type, content, title, tags, summary="", source_image="", source_url="", inbox=False):
    """为指定用户存入一条带标签、摘要、可选原图和来源链接的记录并返回它的 id。"""
    if isinstance(tags, str) or tags is None:
        tag_list = split_list(tags)
    else:
        tag_list = [str(tag).strip() for tag in tags if str(tag).strip()]
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with closing(sqlite3.connect(DB_PATH)) as conn:
        cursor = conn.execute(
            "INSERT INTO records (user_id, type, content, title, category, created_at, tags, summary, "
            "source_image, source_url, inbox) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                user_id,
                record_type,
                content,
                title,
                tag_list[0] if tag_list else "",
                created_at,
                ",".join(tag_list),
                (summary or "").strip(),
                source_image or "",
                source_url or "",
                1 if inbox else 0,
            ),
        )
        conn.commit()
        return cursor.lastrowid


def classify_record(user_id, record_id, tags):
    """把待分类资料用选定标签归类，移出待分类；至少需要一个标签。"""
    tag_list = []
    for tag in (tags or []):
        name = str(tag).strip()
        if name and name not in tag_list:
            tag_list.append(name)
    if not tag_list:
        return False
    with closing(sqlite3.connect(DB_PATH)) as conn:
        owner = conn.execute(
            "SELECT 1 FROM records WHERE id = ? AND user_id = ?", (record_id, user_id)
        ).fetchone()
        if owner is None:
            return False
        conn.execute(
            "UPDATE records SET tags = ?, category = ?, inbox = 0 WHERE id = ? AND user_id = ?",
            (",".join(tag_list), tag_list[0], record_id, user_id),
        )
        conn.commit()
    return True


def move_record_to_inbox(user_id, record_id):
    """把一条自己的资料放回待分类，并清空自动标签。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        cursor = conn.execute(
            "UPDATE records SET inbox = 1, tags = '', category = '' WHERE id = ? AND user_id = ?",
            (record_id, user_id),
        )
        conn.commit()
        return cursor.rowcount > 0


def list_records(user_id):
    """按创建时间倒序返回指定用户的全部记录。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM records WHERE user_id = ? ORDER BY created_at DESC, id DESC",
            (user_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def search_records(user_id, keyword, label=None):
    """按关键词模糊匹配指定用户的标题、正文、标签，并可按标签筛选。"""
    pattern = f"%{keyword}%"
    sql = (
        "SELECT * FROM records WHERE user_id = ? "
        "AND (title LIKE ? OR content LIKE ? OR tags LIKE ?)"
    )
    params = [user_id, pattern, pattern, pattern]
    if label:
        sql += " AND instr(',' || tags || ',', ?) > 0"
        params.append(f",{label},")
    sql += " ORDER BY created_at DESC, id DESC"
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(sql, params).fetchall()
    return [dict(row) for row in rows]


def delete_record(user_id, record_id):
    """删除当前用户的一条记录及其原文件/OCR 原图，不属于该用户则不动并返回 False。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        row = conn.execute(
            "SELECT type, content, source_image FROM records WHERE id = ? AND user_id = ?",
            (record_id, user_id),
        ).fetchone()
        if row is None:
            return False
        conn.execute("DELETE FROM records WHERE id = ? AND user_id = ?", (record_id, user_id))
        conn.commit()
    paths = []
    if row[0] in ("image", "file"):
        paths.append((FILES_DIR, row[1]))
    elif row[0] == "video":
        paths.append((VIDEOS_DIR, row[1]))
    if row[2]:
        paths.append((FILES_DIR, row[2]))
    for directory, value in paths:
        (directory / Path(value).name).unlink(missing_ok=True)
    return True


def copy_upload(upload):
    """把上传的文件复制进 data/files 并返回相对路径和类型。"""
    record_type = "image" if (upload.type or "").startswith("image/") else "file"
    filename = f"{uuid4().hex}_{Path(upload.name).name}"
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    (FILES_DIR / filename).write_bytes(upload.getvalue())
    return (Path("data") / "files" / filename).as_posix(), record_type


def copy_video_upload(upload):
    """把上传的视频保存到 data/videos，返回相对路径。"""
    filename = f"{uuid4().hex}_{Path(upload.name).name}"
    VIDEOS_DIR.mkdir(parents=True, exist_ok=True)
    (VIDEOS_DIR / filename).write_bytes(upload.getvalue())
    return (Path("data") / "videos" / filename).as_posix()


def set_record_hidden(user_id, record_id, hidden):
    """隐藏或取消隐藏自己的资料；只改 hidden 标记，不删除数据。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        cursor = conn.execute(
            "UPDATE records SET hidden = ? WHERE id = ? AND user_id = ?",
            (1 if hidden else 0, record_id, user_id),
        )
        conn.commit()
        return cursor.rowcount > 0


def organize(text, user_id=None):
    """用指定用户的本地关键词规则整理文本，返回标题、摘要、标签和命中词。"""
    clean = (text or "").strip()
    uid = user_id if user_id is not None else st.session_state.get("user_id")
    parts = [part.strip() for part in re.split(r"[。？！\n]", clean) if part.strip()]
    title = (parts[0] if parts else clean)[:20]
    scored = []
    tags = get_tags(uid) if uid else []
    for label in tags:
        keywords = split_list(label["keywords"])
        hits = [word for word in keywords if word.lower() in clean.lower()]
        if hits:
            scored.append((len(hits), label["name"], hits))
    scored.sort(key=lambda item: item[0], reverse=True)
    chosen = scored[:2]
    return {
        "title": title,
        "summary": clean[:60],
        "tags": [item[1] for item in chosen],
        "hits": [word for item in chosen for word in item[2]],
    }


def has_api_key(user_id=None):
    """返回当前账号选中的 API 渠道是否已填写 API Key。"""
    uid = user_id if user_id is not None else st.session_state.get("user_id")
    channel = get_current_channel(uid) if uid else None
    return bool(channel and (channel.get("api_key") or "").strip())


def organize_with_ai(text, user_id=None):
    """用当前账号选中的 API 渠道整理文本，失败返回空结果和原因。"""
    uid = user_id if user_id is not None else st.session_state.get("user_id")
    channel = get_current_channel(uid) if uid else None
    if not channel:
        return None, "还没有可用的 API 渠道"
    labels = get_tags(uid) if uid else []
    names = [label["name"] for label in labels]
    label_text = "；".join(
        f"{label['name']}（说明：{label['description']}；关键词：{label['keywords']}）"
        for label in labels
    )
    prompt = (
        "请整理下面的学习资料文本，只返回一个 JSON 对象，不要输出其他文字。"
        'JSON 格式为：{"title":"...","summary":"...","tags":["..."]}。'
        f"title 不超过 20 字，summary 不超过 60 字；tags 只能从这些已有标签里选，"
        f"不许新造标签：{names}。标签说明：{label_text}\n\n文本：\n{text}"
    )
    content, error = channel_chat(
        channel,
        [
            {"role": "system", "content": "你是学习资料整理助手，只输出合法 JSON。"},
            {"role": "user", "content": prompt},
        ],
        timeout=30,
        response_format={"type": "json_object"},
    )
    if error:
        return None, error
    try:
        content = content.strip()
        if content.startswith("```"):
            content = content.strip("`").strip()
            if content.lower().startswith("json"):
                content = content[4:].strip()
        data = json.loads(content)
        title, summary, tags = data["title"], data["summary"], data["tags"]
        if not isinstance(title, str) or not isinstance(summary, str) or not isinstance(tags, list):
            raise ValueError("返回字段类型不对")
        valid_tags = []
        for tag in tags:
            if isinstance(tag, str) and tag in names and tag not in valid_tags:
                valid_tags.append(tag)
        return {"title": title.strip()[:20], "summary": summary.strip()[:60], "tags": valid_tags}, ""
    except Exception:
        return None, "AI 返回解析失败"


def translate_text(text, target_language, user_id, source_language="自动检测"):
    """用当前账号选中的 API 渠道翻译文字，返回译文和原因。"""
    text = (text or "").strip()
    target = (target_language or "").strip() or "英语"
    source = (source_language or "").strip() or "自动检测"
    if not text:
        return "", "请先输入需要翻译的文字。"
    channel = get_current_channel(user_id)
    if source == "自动检测":
        direction = f"请先判断原文语言，再把下面文字翻译成{target}"
    else:
        direction = f"请把下面的{source}文字翻译成{target}"
    prompt = direction + "，只输出译文，不要解释。\n\n" + text
    return channel_chat(
        channel,
        [
            {"role": "system", "content": "你是翻译助手，只输出翻译后的文字。"},
            {"role": "user", "content": prompt},
        ],
        timeout=30,
    )


def validate_public_url(url):
    """校验是否公开 http(s) 网页地址，拒绝本机和内网地址。"""
    text = (url or "").strip()
    if not text:
        return "请先粘贴一个公开网页链接。"
    if len(text) > 2048:
        return "链接太长，请粘贴单个网页链接。"
    try:
        parsed = urlparse(text)
    except ValueError:
        return "链接格式不正确。"
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return "只支持 http:// 或 https:// 开头的公开网页链接。"
    host = parsed.hostname.lower().strip(".")
    if host == "localhost" or host.endswith(".localhost") or host.endswith(".local"):
        return "只抓取公开网页，不能访问本机或内网地址。"
    try:
        literal_ip = ipaddress.ip_address(host)
    except ValueError:
        literal_ip = None
    if literal_ip is not None:
        addresses = [str(literal_ip)]
    else:
        try:
            addresses = [info[4][0] for info in socket.getaddrinfo(host, None)]
        except OSError:
            addresses = []
    for address in addresses:
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            continue
        if (
            ip.is_private or ip.is_loopback or ip.is_link_local
            or ip.is_reserved or ip.is_multicast or ip.is_unspecified
        ):
            return "只抓取公开网页，不能访问本机或内网地址。"
    return ""


def extract_page_content(html_text, url=""):
    """从 HTML 提取标题和正文纯文本，并去掉脚本、样式和标签。"""
    raw = html_text or ""
    title = ""
    match = re.search(r"<title[^>]*>(.*?)</title>", raw, flags=re.I | re.S)
    if match:
        title = html.unescape(re.sub(r"<[^>]+>", " ", match.group(1)))
        title = re.sub(r"\s+", " ", title).strip()
    body_match = re.search(r"<body[^>]*>(.*?)</body>", raw, flags=re.I | re.S)
    body_source = body_match.group(1) if body_match else raw
    cleaned = re.sub(
        r"<(script|style|noscript|svg|template)[^>]*>.*?</\1\s*>",
        " ", body_source, flags=re.I | re.S,
    )
    cleaned = re.sub(r"<!--.*?-->", " ", cleaned, flags=re.S)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not title:
        title = cleaned[:50] or url or "网页总结"
    return title[:100], cleaned[:20000]


def fetch_public_page(url):
    """用 requests 逐次抓取公开网页（15 秒超时），返回标题正文或错误提示。"""
    problem = validate_public_url(url)
    if problem:
        return None, problem
    try:
        response = requests.get(
            url.strip(),
            timeout=15,
            allow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 (compatible; ShiZhi/1.0)"},
        )
    except requests.Timeout:
        return None, "抓取超时（15 秒），请稍后重试。"
    except requests.ConnectionError:
        return None, "网络不通，抓取网页失败。"
    except requests.RequestException:
        return None, "网页抓取失败，请检查链接或网络。"
    if response.status_code >= 400:
        return None, f"网页返回错误（HTTP {response.status_code}）。"
    final_url = response.url or url.strip()
    redirect_problem = validate_public_url(final_url)
    if redirect_problem:
        return None, redirect_problem
    content_type = (response.headers.get("Content-Type") or "").lower()
    if content_type and "html" not in content_type:
        return None, "只支持公开的 HTML 网页，不下载视频或文件。"
    raw = (response.text or "")[:2_000_000]
    title, body = extract_page_content(raw, final_url)
    if len(body) < 20:
        return None, "网页正文太少，无法总结。"
    return {"url": final_url, "title": title, "text": body}, ""


def local_link_summary(text):
    """AI 不可用时用前几句正文生成本地规则摘要和要点。"""
    clean = re.sub(r"\s+", " ", (text or "")).strip()
    sentences = [
        part.strip() for part in re.split(r"(?<=[。！？.!?])\s*", clean) if part.strip()
    ]
    summary = " ".join(sentences[:2])[:200] if sentences else clean[:200]
    points = [sentence[:160] for sentence in sentences[:3]]
    return {"summary": summary, "points": points}


def ai_summarize_link(user_id, url, title, text):
    """用当前 API 渠道把网页标题和正文总结为摘要与要点。"""
    channel = get_current_channel(user_id)
    if not channel:
        return None, "还没有可用的 API 渠道。"
    prompt = (
        "请总结下面这个公开网页，只返回一个 JSON 对象，不要输出其他文字。"
        '格式：{"summary":"摘要","points":["要点1","要点2"]}。'
        "用中文写，summary 不超过 120 字，points 3–5 条。\n\n"
        f"链接：{url}\n标题：{title}\n正文：\n{(text or '')[:6000]}"
    )
    content, error = channel_chat(
        channel,
        [
            {"role": "system", "content": "你是网页摘要助手，只输出合法 JSON。"},
            {"role": "user", "content": prompt},
        ],
        timeout=30,
        response_format={"type": "json_object"},
    )
    if error:
        return None, error
    try:
        content = content.strip()
        if content.startswith("```"):
            content = content.strip("`").strip()
            if content.lower().startswith("json"):
                content = content[4:].strip()
        data = json.loads(content)
        summary = str(data.get("summary") or "").strip()
        raw_points = data.get("points") or []
        if isinstance(raw_points, str):
            raw_points = [raw_points]
        points = [str(point).strip() for point in raw_points if str(point).strip()][:5]
        if not summary and points:
            summary = points[0]
        if not summary:
            raise ValueError("摘要为空")
        return {"summary": summary[:500], "points": points}, ""
    except Exception:
        return None, "AI 摘要解析失败"


def copy_text_to_clipboard(text):
    """把文本写入 Windows 剪贴板，成功返回 True，失败不抛异常。"""
    try:
        script = "Set-Clipboard -Value @'\n" + text + "\n'@"
        encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            capture_output=True,
            timeout=15,
        )
        return result.returncode == 0
    except Exception:
        return False


def add_feedback(user_id, kind, title, content, contact="", anonymous=False):
    """校验并保存一条意见反馈，返回是否成功和提示；失败不抛异常。"""
    kind = (kind or "").strip()
    title = (title or "").strip()
    content = (content or "").strip()
    contact = (contact or "").strip()
    if kind not in FEEDBACK_KINDS:
        return False, "请选择反馈类型。"
    if not title:
        return False, "请填写反馈标题。"
    if len(title) > FEEDBACK_TITLE_MAX:
        return False, f"反馈标题不能超过 {FEEDBACK_TITLE_MAX} 个字。"
    if not content:
        return False, "请填写反馈内容。"
    if len(content) > FEEDBACK_CONTENT_MAX:
        return False, f"反馈内容不能超过 {FEEDBACK_CONTENT_MAX} 个字。"
    try:
        with closing(sqlite3.connect(DB_PATH)) as conn:
            conn.execute(
                "INSERT INTO feedback "
                "(user_id, kind, title, content, contact, anonymous, created_at, status, admin_note) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, '未处理', '')",
                (user_id, kind, title, content, contact, 1 if anonymous else 0, now_text()),
            )
            conn.commit()
    except sqlite3.Error as exc:
        return False, f"提交失败：{exc}"
    return True, "反馈已提交，感谢你的意见！"


def list_feedback(viewer_id, is_admin=False):
    """返回管理员可见的全部反馈，或普通用户自己的反馈；匿名不返回用户名。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        sql = (
            "SELECT f.*, CASE WHEN f.anonymous = 1 THEN '' ELSE u.username END AS username "
            "FROM feedback f LEFT JOIN users u ON u.id = f.user_id "
        )
        if is_admin:
            rows = conn.execute(sql + "ORDER BY f.created_at DESC, f.id DESC").fetchall()
        else:
            rows = conn.execute(
                sql + "WHERE f.user_id = ? ORDER BY f.created_at DESC, f.id DESC", (viewer_id,)
            ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        if not is_admin:
            item["contact"] = ""
        result.append(item)
    return result


def admin_update_feedback(admin_id, feedback_id, status, admin_note):
    """管理员更新反馈状态和备注，成功返回 True；非管理员不能操作。"""
    if status not in FEEDBACK_STATUSES:
        return False
    with closing(sqlite3.connect(DB_PATH)) as conn:
        admin = conn.execute(
            "SELECT 1 FROM users WHERE id = ? AND is_admin = 1", (admin_id,)
        ).fetchone()
        if admin is None:
            return False
        cursor = conn.execute(
            "UPDATE feedback SET status = ?, admin_note = ? WHERE id = ?",
            (status, (admin_note or "").strip(), feedback_id),
        )
        conn.commit()
        return cursor.rowcount > 0


def export_my_feedback_txt(user_id):
    """把当前用户自己的反馈和状态导出为纯文本，不包含联系方式。"""
    items = list_feedback(user_id, is_admin=False)
    lines = ["拾知 - 我的意见反馈", f"导出时间：{now_text()}", f"共 {len(items)} 条", ""]
    for item in items:
        lines.extend([
            f"#{item['id']} [{item['kind']}] {item['title']}",
            f"提交时间：{item['created_at']}",
            f"状态：{item['status']}",
            f"匿名：{'是' if item['anonymous'] else '否'}",
            f"内容：{item['content']}",
        ])
        if item.get("admin_note"):
            lines.append(f"管理员备注：{item['admin_note']}")
        lines.extend(["", "-" * 50, ""])
    if not items:
        lines.append("还没有提交过反馈。")
    return "\n".join(lines)


def export_markdown(records):
    """把记录列表拼成含标题、标签、摘要和正文的 Markdown 文本。"""
    blocks = []
    for record in records:
        tags_text = "、".join(split_list(record["tags"] or "")) or "无"
        blocks.append(
            f"# {record['title']}\n\n"
            f"- 标签：{tags_text}\n"
            f"- 摘要：{record['summary'] or ''}\n"
            f"- 来源：{record.get('source_url') or '无'}\n\n"
            f"## 正文\n\n{record['content']}\n"
        )
    return "\n---\n\n".join(blocks)


def build_mindmap(user_id, record_id=None, tag=None):
    """为指定用户按某条记录或某标签下的全部记录生成标签到标题的 Markdown 大纲。"""
    if record_id is not None:
        with closing(sqlite3.connect(DB_PATH)) as conn:
            conn.row_factory = sqlite3.Row
            record = conn.execute(
                "SELECT * FROM records WHERE id = ? AND user_id = ?", (record_id, user_id)
            ).fetchone()
        if record is None:
            return ""
        lines = [f"# {record['title']}", ""]
        for tag_name in split_list(record["tags"]) or ["未标签"]:
            lines += [f"## {tag_name}", f"- {record['title']}", ""]
        return "\n".join(lines).strip() + "\n"
    if tag:
        records = search_records(user_id, "", tag)
        if not records:
            return ""
        lines = [f"# {tag}", ""]
        for record in records:
            lines.append(f"- {record['title']}")
        return "\n".join(lines) + "\n"
    return ""


def mindmap_html(markdown):
    """把 Markdown 大纲包装成可离线打开的静态 HTML 树形图。"""
    parts = []
    in_list = False
    for raw in markdown.splitlines():
        line = raw.strip()
        if line.startswith("- "):
            if not in_list:
                parts.append("<ul>")
                in_list = True
            title_text = line[2:]
            css_class = ' class="new"' if title_text.startswith("新 ") else ""
            parts.append(f"<li{css_class}>{html.escape(title_text)}</li>")
        else:
            if in_list:
                parts.append("</ul>")
                in_list = False
            if line.startswith("## "):
                parts.append(f"<h2>{html.escape(line[3:])}</h2>")
            elif line.startswith("# "):
                parts.append(f"<h1>{html.escape(line[2:])}</h1>")
    if in_list:
        parts.append("</ul>")
    body = "\n".join(parts)
    return (
        "<!doctype html>\n<html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
        "<title>学习资料思维导图</title><style>"
        "body{font-family:'Microsoft YaHei',system-ui,sans-serif;background:#f4f7fc;color:#1f2937;padding:28px;}"
        ".tree{max-width:860px;margin:auto;background:white;border-radius:16px;padding:24px 32px;"
        "box-shadow:0 8px 30px rgba(30,64,175,.12);}"
        "h1{color:#1d4ed8;border-left:8px solid #60a5fa;padding-left:14px;}"
        "h2{color:#334155;margin-bottom:6px;}"
        "ul{margin-top:4px;border-left:2px solid #bae6fd;padding-left:26px;}"
        "li{padding:4px 0;font-size:17px;}"
        "li.new{color:#b91c1c;font-weight:bold;}"
        "</style></head><body><div class=\"tree\">\n"
        + body
        + "\n</div></body></html>"
    )


def record_is_recent(created_at, hours=24):
    """判断记录创建时间是否在最近 24 小时内。"""
    try:
        created = datetime.strptime(created_at or "", "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return False
    return 0 <= (datetime.now() - created).total_seconds() <= hours * 3600


def pick_second_level(record, top_tag, tags, valid_names):
    """为记录选二级分组：其他有效标签、命中关键词，没有就用未分类。"""
    record_tags = split_list(record.get("tags") or "")
    others = [name for name in record_tags if name != top_tag and name in valid_names]
    if others:
        return others[0]
    text = record.get("title") or ""
    if record.get("type") == "text":
        text += " " + (record.get("content") or "")
    lower_text = text.lower()
    ordered = []
    if top_tag in valid_names:
        ordered = [tag for tag in tags if tag["name"] == top_tag]
    ordered += [tag for tag in tags if tag["name"] != top_tag]
    for tag in ordered:
        for word in split_list(tag.get("keywords") or ""):
            if word.lower() in lower_text:
                return word
    return "未分类"


def build_dynamic_mindmap(user_id):
    """每次从数据库重建「标签→二级标签或关键词→标题」的 Markdown 导图。"""
    records = list_records(user_id)
    tags = get_tags(user_id)
    valid_names = {tag["name"] for tag in tags}
    lines = []
    for top_tag in tags:
        groups = {}
        for record in records:
            if top_tag["name"] not in split_list(record.get("tags") or ""):
                continue
            second = pick_second_level(record, top_tag["name"], tags, valid_names)
            prefix = "新 " if record_is_recent(record.get("created_at")) else ""
            groups.setdefault(second, []).append(prefix + str(record.get("title") or "无标题"))
        if not groups:
            continue
        lines.append(f"# {top_tag['name']}")
        for second, titles in groups.items():
            lines.append(f"## {second}")
            for title in titles:
                lines.append(f"- {title}")
    unmatched = [
        record for record in records
        if not any(name in valid_names for name in split_list(record.get("tags") or ""))
    ]
    if unmatched:
        groups = {}
        for record in unmatched:
            second = pick_second_level(record, None, tags, valid_names)
            prefix = "新 " if record_is_recent(record.get("created_at")) else ""
            groups.setdefault(second, []).append(prefix + str(record.get("title") or "无标题"))
        lines.append("# 未分类")
        for second, titles in groups.items():
            lines.append(f"## {second}")
            for title in titles:
                lines.append(f"- {title}")
    if not lines:
        return ""
    return "\n".join(lines) + "\n"


def now_text():
    """返回当前本地时间字符串。"""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def contains_blocked(text):
    """检查文本是否命中本地审核关键词，命中返回该词，否则返回空字符串。"""
    lower_text = (text or "").lower()
    for word in BLOCKED_WORDS:
        if word.lower() in lower_text:
            return word
    return ""


def list_users():
    """返回全部用户的 id、用户名、头像路径和管理员标记。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT id, username, is_admin, avatar_path FROM users ORDER BY id"
        ).fetchall()
    return [dict(row) for row in rows]


def avatar_color(username):
    """按用户名生成稳定的头像色块颜色。"""
    palette = ["#e57373", "#f06292", "#ba68c8", "#9575cd", "#7986cb", "#64b5f6",
               "#4fc3f7", "#4db6ac", "#66bb6a", "#ffb74d", "#ff8a65", "#a1887f"]
    return palette[hashlib.sha256((username or "").encode("utf-8")).digest()[0] % len(palette)]


def validate_avatar_upload(upload):
    """校验头像图片类型和 2MB 大小，合格返回空字符串，否则返回提示。"""
    if upload is None:
        return "请先选择一张头像图片。"
    if Path(upload.name or "").suffix.lower() not in (".png", ".jpg"):
        return "头像只支持 png / jpg 图片。"
    data = upload.getvalue()
    if not data:
        return "头像图片是空的，请换一张。"
    if len(data) > AVATAR_MAX_BYTES:
        return "头像不能超过 2MB。"
    return ""


def save_avatar(user_id, upload):
    """把上传的头像保存到 data/avatars 并把路径写入 users.avatar_path。"""
    problem = validate_avatar_upload(upload)
    if problem:
        return False, problem
    ext = Path(upload.name).suffix.lower()
    AVATARS_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"avatar_{user_id}_{uuid4().hex}{ext}"
    target = AVATARS_DIR / filename
    try:
        target.write_bytes(upload.getvalue())
        relative = f"data/avatars/{filename}"
        with closing(sqlite3.connect(DB_PATH)) as conn:
            row = conn.execute("SELECT avatar_path FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is None:
                target.unlink(missing_ok=True)
                return False, "当前用户不存在。"
            conn.execute("UPDATE users SET avatar_path = ? WHERE id = ?", (relative, user_id))
            conn.commit()
        old = (row[0] or "").strip()
        if old and old != relative:
            old_path = DATA_DIR / old
            try:
                old_path.resolve().relative_to(AVATARS_DIR.resolve())
                old_path.unlink(missing_ok=True)
            except (ValueError, OSError):
                pass
        return True, "头像已更新。"
    except OSError:
        target.unlink(missing_ok=True)
        return False, "头像保存失败，请检查 data/avatars 是否可写。"
    except sqlite3.Error:
        target.unlink(missing_ok=True)
        return False, "头像保存失败，请稍后重试。"


def avatar_html(user_id, size=30):
    """返回用户头像的 HTML：有头像显示图片，没有则显示用户名首字色块。"""
    user = get_user(user_id)
    if not user:
        return ""
    username = user.get("username") or "?"
    initial = (username.strip() or "?")[0].upper()
    relative = (user.get("avatar_path") or "").strip()
    if relative:
        path = DATA_DIR / relative
        try:
            data = path.read_bytes()
            mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
            encoded = base64.b64encode(data).decode("ascii")
            return (
                f"<img src='data:{mime};base64,{encoded}' alt='{html.escape(username)} 的头像' "
                f"style='width:{size}px;height:{size}px;border-radius:50%;object-fit:cover;"
                "vertical-align:middle;display:inline-block;margin-right:6px;'>"
            )
        except OSError:
            pass
    color = avatar_color(username)
    return (
        f"<span style='display:inline-flex;width:{size}px;height:{size}px;border-radius:50%;"
        f"background:{color};color:white;align-items:center;justify-content:center;"
        f"font-size:{max(12, size // 2)}px;font-weight:bold;vertical-align:middle;"
        f"margin-right:6px;'>{html.escape(initial)}</span>"
    )


def create_share(user_id, record_id):
    """把自己的资料复制成一条公开分享，返回是否成功和提示。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        record = conn.execute(
            "SELECT * FROM records WHERE id = ? AND user_id = ?", (record_id, user_id)
        ).fetchone()
        if record is None:
            return False, "找不到这条资料，或它不属于你。"
        exists = conn.execute(
            "SELECT 1 FROM shares WHERE user_id = ? AND record_id = ?", (user_id, record_id)
        ).fetchone()
        if exists:
            return False, "这条资料已经分享过了。"
    blocked = contains_blocked(
        " ".join(str(record[key] or "") for key in ("title", "summary", "tags", "content"))
    )
    if blocked:
        return False, f"内容包含不当关键词「{blocked}」，不能分享到公开区。"
    share_content = record["content"]
    if record["type"] in ("image", "file"):
        source = DATA_DIR / record["content"]
        if not source.exists():
            return False, "原文件不存在，不能分享。"
        FILES_DIR.mkdir(parents=True, exist_ok=True)
        copy_name = f"share_{uuid4().hex}_{source.name}"
        shutil.copy2(source, FILES_DIR / copy_name)
        share_content = (Path("data") / "files" / copy_name).as_posix()
    elif record["type"] == "video":
        source = DATA_DIR / record["content"]
        if not source.exists():
            return False, "视频原文件不存在，不能分享。"
        VIDEOS_DIR.mkdir(parents=True, exist_ok=True)
        copy_name = f"share_{uuid4().hex}_{source.name}"
        shutil.copy2(source, VIDEOS_DIR / copy_name)
        share_content = (Path("data") / "videos" / copy_name).as_posix()
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute(
            "INSERT INTO shares (record_id, user_id, title, summary, tags, content, type, created_at, likes, hidden) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0)",
            (
                record_id,
                user_id,
                record["title"],
                record["summary"],
                record["tags"],
                share_content,
                record["type"],
                now_text(),
            ),
        )
        conn.commit()
    if record["hidden"]:
        return True, f"已分享「{record['title']}」（该资料当前已隐藏，取消隐藏后别人才可见）。"
    return True, f"已分享「{record['title']}」。"


def cancel_share(user_id, share_id):
    """取消自己的一条分享，并删除它的评论、点赞和文件副本。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        share = conn.execute(
            "SELECT * FROM shares WHERE id = ? AND user_id = ?", (share_id, user_id)
        ).fetchone()
        if share is None:
            return False
        comment_ids = [row[0] for row in conn.execute(
            "SELECT id FROM comments WHERE share_id = ?", (share_id,)
        )]
        conn.execute("DELETE FROM reports WHERE target_type = 'share' AND target_id = ?", (share_id,))
        for comment_id in comment_ids:
            conn.execute(
                "DELETE FROM reports WHERE target_type = 'share_comment' AND target_id = ?", (comment_id,)
            )
        conn.execute("DELETE FROM comments WHERE share_id = ?", (share_id,))
        conn.execute("DELETE FROM share_likes WHERE share_id = ?", (share_id,))
        conn.execute("DELETE FROM share_favorites WHERE share_id = ?", (share_id,))
        conn.execute("DELETE FROM shares WHERE id = ? AND user_id = ?", (share_id, user_id))
        conn.commit()
    attachment = (share["file_path"] or "").strip()
    if attachment:
        (SHARE_UPLOADS_DIR / Path(attachment).name).unlink(missing_ok=True)
    elif share["type"] in ("image", "file"):
        (FILES_DIR / Path(share["content"]).name).unlink(missing_ok=True)
    elif share["type"] == "video":
        (VIDEOS_DIR / Path(share["content"]).name).unlink(missing_ok=True)
    return True


def set_share_owner_hidden(user_id, share_id, hidden):
    """分享作者隐藏或取消隐藏自己的分享；不改管理员 hidden 标记。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        cursor = conn.execute(
            "UPDATE shares SET owner_hidden = ? WHERE id = ? AND user_id = ?",
            (1 if hidden else 0, share_id, user_id),
        )
        conn.commit()
        return cursor.rowcount > 0


def list_shares(keyword=""):
    """按关键词搜索未隐藏的公开分享，匹配标题、正文、标签和作者名。"""
    pattern = f"%{keyword}%"
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT s.*, u.username, COALESCE(r.hidden, 0) AS record_hidden, "
            "(SELECT COUNT(*) FROM comments c WHERE c.share_id = s.id AND c.hidden = 0) AS comment_count "
            "FROM shares s JOIN users u ON u.id = s.user_id "
            "LEFT JOIN records r ON r.id = s.record_id AND r.user_id = s.user_id "
            "WHERE s.hidden = 0 AND s.owner_hidden = 0 AND COALESCE(r.hidden, 0) = 0 "
            "AND (s.title LIKE ? OR s.content LIKE ? OR s.tags LIKE ? OR u.username LIKE ?) "
            "ORDER BY s.created_at DESC, s.id DESC",
            (pattern, pattern, pattern, pattern),
        ).fetchall()
    return [dict(row) for row in rows]


def list_user_shares(user_id, include_hidden=False):
    """返回某用户发布的分享，可选包含已被隐藏的分享。"""
    sql = (
        "SELECT s.*, u.username, COALESCE(r.hidden, 0) AS record_hidden, "
        "(SELECT COUNT(*) FROM comments c WHERE c.share_id = s.id AND c.hidden = 0) AS comment_count "
        "FROM shares s JOIN users u ON u.id = s.user_id "
        "LEFT JOIN records r ON r.id = s.record_id AND r.user_id = s.user_id WHERE s.user_id = ?"
    )
    if not include_hidden:
        sql += " AND s.hidden = 0 AND s.owner_hidden = 0 AND COALESCE(r.hidden, 0) = 0"
    sql += " ORDER BY s.created_at DESC, s.id DESC"
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(sql, (user_id,)).fetchall()
    return [dict(row) for row in rows]


def share_heat(share):
    """按「热度 = 浏览 + 点赞×2 + 收藏×3 + 评论×2」计算一条分享的热度。"""
    if not isinstance(share, dict):
        share = dict(share)
    return (
        int(share.get("views") or 0)
        + int(share.get("likes") or 0) * 2
        + int(share.get("favorites") or 0) * 3
        + int(share.get("comment_count") or 0) * 2
    )


def increment_share_views(share_id):
    """给一条未隐藏的分享增加一次浏览数。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute(
            "UPDATE shares SET views = views + 1 WHERE id = ? AND hidden = 0", (share_id,)
        )
        conn.commit()


def mark_share_viewed(share):
    """同一浏览器会话里每条分享只计一次浏览，返回更新后的分享字典。"""
    if share.get("hidden") or share.get("owner_hidden") or share.get("record_hidden"):
        return share
    seen = st.session_state.get("viewed_share_ids")
    if not isinstance(seen, set):
        seen = set(seen or [])
    if share["id"] not in seen:
        increment_share_views(share["id"])
        seen.add(share["id"])
        st.session_state.viewed_share_ids = seen
        share["views"] = int(share.get("views") or 0) + 1
    return share


def has_favorited(user_id, share_id):
    """返回指定用户是否已经收藏这条分享。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        return conn.execute(
            "SELECT 1 FROM share_favorites WHERE user_id = ? AND share_id = ?",
            (user_id, share_id),
        ).fetchone() is not None


def toggle_favorite(user_id, share_id):
    """切换对一条公开分享的收藏状态，返回新状态和提示。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        share = conn.execute("SELECT id, hidden FROM shares WHERE id = ?", (share_id,)).fetchone()
        if share is None or share["hidden"]:
            return False, "这条分享不存在或已被隐藏。"
        existing = conn.execute(
            "SELECT 1 FROM share_favorites WHERE share_id = ? AND user_id = ?",
            (share_id, user_id),
        ).fetchone()
        if existing:
            conn.execute(
                "DELETE FROM share_favorites WHERE share_id = ? AND user_id = ?",
                (share_id, user_id),
            )
            conn.execute(
                "UPDATE shares SET favorites = CASE WHEN favorites > 0 THEN favorites - 1 ELSE 0 END "
                "WHERE id = ?",
                (share_id,),
            )
            conn.commit()
            return False, "已取消收藏。"
        cursor = conn.execute(
            "INSERT OR IGNORE INTO share_favorites (share_id, user_id, created_at) VALUES (?, ?, ?)",
            (share_id, user_id, now_text()),
        )
        if cursor.rowcount:
            conn.execute("UPDATE shares SET favorites = favorites + 1 WHERE id = ?", (share_id,))
        conn.commit()
        return cursor.rowcount > 0, "已收藏。"


def is_following(follower_id, author_id):
    """返回指定用户是否已关注该作者。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        return conn.execute(
            "SELECT 1 FROM follows WHERE follower_id = ? AND author_id = ?",
            (follower_id, author_id),
        ).fetchone() is not None


def toggle_follow(follower_id, author_id):
    """切换关注作者状态，返回新状态和提示；不能关注自己。"""
    if follower_id == author_id:
        return False, "不能关注自己。"
    with closing(sqlite3.connect(DB_PATH)) as conn:
        if conn.execute("SELECT 1 FROM users WHERE id = ?", (author_id,)).fetchone() is None:
            return False, "作者不存在。"
        existing = conn.execute(
            "SELECT 1 FROM follows WHERE follower_id = ? AND author_id = ?",
            (follower_id, author_id),
        ).fetchone()
        if existing:
            conn.execute(
                "DELETE FROM follows WHERE follower_id = ? AND author_id = ?",
                (follower_id, author_id),
            )
            conn.commit()
            return False, "已取消关注。"
        conn.execute(
            "INSERT OR IGNORE INTO follows (follower_id, author_id, created_at) VALUES (?, ?, ?)",
            (follower_id, author_id, now_text()),
        )
        conn.commit()
        return True, "已关注作者。"


def follower_count(author_id):
    """返回作者的关注者数量。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM follows WHERE author_id = ?", (author_id,)
        ).fetchone()[0]


def build_share_link(share_id):
    """生成一条能直接打开指定分享的转发链接。"""
    host = "localhost:8501"
    try:
        header_host = st.context.headers.get("Host") or st.context.headers.get("host")
        if header_host:
            host = str(header_host)
    except Exception:
        pass
    return f"http://{host}/?share={int(share_id)}"


def validate_video_upload(upload):
    """校验视频格式 mp4/webm 和不超过 100MB，合格返回空字符串。"""
    if upload is None:
        return "请先选择一个视频文件。"
    if Path(upload.name or "").suffix.lower() not in (".mp4", ".webm"):
        return "视频只支持 mp4 / webm 格式。"
    data = upload.getvalue()
    if not data:
        return "视频文件是空的，请换一个。"
    if len(data) > VIDEO_MAX_BYTES:
        return "视频不能超过 100MB。"
    return ""


def create_video_share(user_id, title, description, filename, data):
    """把视频存进 data/videos 并创建一条展示在个人主页和分享区的分享记录。"""
    title = (title or "").strip()
    description = (description or "").strip()
    if not title:
        return False, "请填写视频标题。"
    suffix = Path(filename or "").suffix.lower()
    if suffix not in (".mp4", ".webm"):
        return False, "视频只支持 mp4 / webm 格式。"
    if not data:
        return False, "视频文件是空的，请换一个。"
    if len(data) > VIDEO_MAX_BYTES:
        return False, "视频不能超过 100MB。"
    blocked = contains_blocked(title + " " + description)
    if blocked:
        return False, f"内容包含不当关键词「{blocked}」，不能发布。"
    VIDEOS_DIR.mkdir(parents=True, exist_ok=True)
    disk_name = f"{uuid4().hex}_{Path(filename).name}"
    target = VIDEOS_DIR / disk_name
    try:
        target.write_bytes(data)
    except OSError:
        target.unlink(missing_ok=True)
        return False, "视频保存失败，请检查 data/videos 是否可写。"
    relative = f"data/videos/{disk_name}"
    try:
        with closing(sqlite3.connect(DB_PATH)) as conn:
            row = conn.execute(
                "SELECT COALESCE(MIN(record_id), 0) FROM shares WHERE user_id = ? AND record_id < 0",
                (user_id,),
            ).fetchone()
            min_record_id = int(row[0] or 0)
            new_record_id = min_record_id - 1 if min_record_id < 0 else -1
            conn.execute(
                "INSERT INTO shares (record_id, user_id, title, summary, tags, content, type, "
                "created_at, likes, hidden, views, favorites) "
                "VALUES (?, ?, ?, ?, '', ?, 'video', ?, 0, 0, 0, 0)",
                (new_record_id, user_id, title, description, relative, now_text()),
            )
            conn.commit()
    except sqlite3.Error:
        target.unlink(missing_ok=True)
        return False, "视频分享保存失败，请稍后重试。"
    return True, f"视频「{title}」已发布到分享区，并展示在个人主页。"


def share_attachment_path(share):
    """返回分享附件的相对路径：新上传分享用 file_path，旧分享回退 content。"""
    if not isinstance(share, dict):
        share = dict(share)
    file_path = (share.get("file_path") or "").strip()
    if file_path:
        return file_path
    if share.get("type") in ("image", "file", "video"):
        return (share.get("content") or "").strip()
    return ""


def share_upload_display_name(relative_path):
    """从分享附件路径得到下载文件名，去掉保存时加的 UUID 前缀。"""
    name = Path(relative_path or "").name
    candidate = name[6:] if name.startswith("share_") else name
    prefix, separator, rest = candidate.partition("_")
    if separator and len(prefix) == 32 and all(ch in "0123456789abcdef" for ch in prefix.lower()) and rest:
        return rest
    return name or "下载文件"


def validate_share_file(kind, filename, data):
    """校验图片/文件/视频分享的扩展名、非空和大小上限，合格返回空字符串。"""
    if kind not in ("image", "file", "video"):
        return "请选择分享类型。"
    data = data or b""
    if not data:
        return f"{TYPE_NAMES[kind]}文件是空的，请换一个。"
    suffix = Path(filename or "").suffix.lower()
    if kind == "image":
        if suffix not in SHARE_IMAGE_EXTS:
            return "图片只支持 png / jpg / jpeg / gif / webp / bmp 格式。"
        if len(data) > SHARE_IMAGE_MAX_BYTES:
            return "图片不能超过 10MB。"
    elif kind == "file":
        if len(data) > SHARE_FILE_MAX_BYTES:
            return "文件不能超过 50MB。"
    else:
        if suffix not in SHARE_VIDEO_EXTS:
            return "视频只支持 mp4 / webm 格式。"
        if len(data) > SHARE_VIDEO_MAX_BYTES:
            return "视频不能超过 100MB。"
    return ""


def validate_share_upload(kind, title, content, upload):
    """校验统一分享表单：标题必填≤60字，文本需正文，上传类需合格文件。"""
    title = (title or "").strip()
    if kind not in TYPE_NAMES:
        return "请选择分享类型。"
    if not title:
        return "请填写标题。"
    if len(title) > SHARE_TITLE_MAX:
        return f"标题不能超过 {SHARE_TITLE_MAX} 个字。"
    if kind == "text":
        if upload is not None:
            return "文本分享不需要上传文件。"
        if not (content or "").strip():
            return "请填写文本正文。"
        return ""
    if upload is None:
        return f"请选择要分享的{TYPE_NAMES[kind]}文件。"
    return validate_share_file(kind, upload.name, upload.getvalue())


def create_uploaded_share(user_id, kind, title, content="", filename="", data=b"", tags=""):
    """把用户上传的文本/图片/文件/视频写入分享表，上传类附件存 data/share_uploads。"""
    title = (title or "").strip()
    content = (content or "").strip()
    tags_text = ", ".join(split_list(tags))
    if kind not in TYPE_NAMES:
        return False, "请选择分享类型。"
    if not title:
        return False, "请填写标题。"
    if len(title) > SHARE_TITLE_MAX:
        return False, f"标题不能超过 {SHARE_TITLE_MAX} 个字。"
    if kind == "text":
        if not content:
            return False, "请填写文本正文。"
    else:
        problem = validate_share_file(kind, filename, data)
        if problem:
            return False, problem
    blocked = contains_blocked(" ".join((title, content, tags_text)))
    if blocked:
        return False, f"内容包含不当关键词「{blocked}」，不能发布。"
    relative = ""
    target = None
    if kind != "text":
        SHARE_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
        disk_name = f"{uuid4().hex}_{Path(filename or 'upload').name}"
        target = SHARE_UPLOADS_DIR / disk_name
        try:
            target.write_bytes(data)
        except OSError:
            target.unlink(missing_ok=True)
            return False, "附件保存失败，请检查 data/share_uploads 是否可写。"
        relative = (Path("data") / "share_uploads" / disk_name).as_posix()
    try:
        with closing(sqlite3.connect(DB_PATH)) as conn:
            row = conn.execute(
                "SELECT COALESCE(MIN(record_id), 0) FROM shares WHERE user_id = ? AND record_id < 0",
                (user_id,),
            ).fetchone()
            min_record_id = int(row[0] or 0)
            new_record_id = min_record_id - 1 if min_record_id < 0 else -1
            conn.execute(
                "INSERT INTO shares (record_id, user_id, title, summary, tags, content, file_path, type, "
                "created_at, likes, hidden, views, favorites, owner_hidden) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, 0, 0)",
                (
                    new_record_id,
                    user_id,
                    title,
                    content[:60],
                    tags_text,
                    content,
                    relative,
                    kind,
                    now_text(),
                ),
            )
            conn.commit()
    except sqlite3.Error:
        if target is not None:
            target.unlink(missing_ok=True)
        return False, "分享保存失败，请稍后重试。"
    return True, f"{TYPE_NAMES[kind]}分享「{title}」已发布到分享区。"


def has_liked(user_id, share_id):
    """返回指定用户是否已经点赞过这条分享。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        return conn.execute(
            "SELECT 1 FROM share_likes WHERE user_id = ? AND share_id = ?", (user_id, share_id)
        ).fetchone() is not None


def like_share(user_id, share_id):
    """给未隐藏的分享点赞一次，成功返回 True。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        visible = conn.execute(
            "SELECT 1 FROM shares WHERE id = ? AND hidden = 0", (share_id,)
        ).fetchone()
        if visible is None:
            return False
        cursor = conn.execute(
            "INSERT OR IGNORE INTO share_likes (share_id, user_id) VALUES (?, ?)", (share_id, user_id)
        )
        if cursor.rowcount:
            conn.execute("UPDATE shares SET likes = likes + 1 WHERE id = ?", (share_id,))
        conn.commit()
        return cursor.rowcount > 0


def add_share_comment(user_id, share_id, content):
    """给公开分享添加评论，返回是否成功和提示。"""
    content = (content or "").strip()
    if not content:
        return False, "评论不能为空。"
    blocked = contains_blocked(content)
    if blocked:
        return False, f"评论包含不当关键词「{blocked}」，不能发表。"
    with closing(sqlite3.connect(DB_PATH)) as conn:
        share = conn.execute("SELECT hidden FROM shares WHERE id = ?", (share_id,)).fetchone()
        if share is None or share[0]:
            return False, "这条分享不存在或已被隐藏。"
        conn.execute(
            "INSERT INTO comments (share_id, user_id, content, created_at, hidden) VALUES (?, ?, ?, ?, 0)",
            (share_id, user_id, content, now_text()),
        )
        conn.commit()
    return True, "评论已发表。"


def list_share_comments(share_id):
    """按时间正序返回一条分享下未隐藏的评论和作者名。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT c.*, u.username FROM comments c JOIN users u ON u.id = c.user_id "
            "WHERE c.share_id = ? AND c.hidden = 0 ORDER BY c.created_at, c.id",
            (share_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def delete_share_comment(user_id, comment_id):
    """评论作者或分享主人可删除一条分享评论。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT c.user_id AS comment_user, s.user_id AS owner FROM comments c "
            "JOIN shares s ON s.id = c.share_id WHERE c.id = ?",
            (comment_id,),
        ).fetchone()
        if row is None or user_id not in (row["comment_user"], row["owner"]):
            return False
        conn.execute(
            "DELETE FROM reports WHERE target_type = 'share_comment' AND target_id = ?", (comment_id,)
        )
        conn.execute("DELETE FROM comments WHERE id = ?", (comment_id,))
        conn.commit()
    return True


def create_post(user_id, content, image_path=""):
    """发表一条帖子（可选一张图片），返回是否成功和提示。"""
    content = (content or "").strip()
    if not content:
        return False, "帖子内容不能为空。"
    blocked = contains_blocked(content)
    if blocked:
        return False, f"内容包含不当关键词「{blocked}」，不能发布。"
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute(
            "INSERT INTO posts (user_id, content, image_path, created_at, hidden) VALUES (?, ?, ?, ?, 0)",
            (user_id, content, image_path, now_text()),
        )
        conn.commit()
    return True, "帖子已发布。"


def list_posts(user_id, include_hidden=False):
    """返回某个用户主页的帖子，可选包含已隐藏的帖子。"""
    sql = "SELECT p.*, u.username FROM posts p JOIN users u ON u.id = p.user_id WHERE p.user_id = ?"
    if not include_hidden:
        sql += " AND p.hidden = 0"
    sql += " ORDER BY p.created_at DESC, p.id DESC"
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(sql, (user_id,)).fetchall()
    return [dict(row) for row in rows]


def delete_post(user_id, post_id):
    """帖子作者可删除自己的帖子、帖子评论和帖子图片。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        post = conn.execute("SELECT * FROM posts WHERE id = ? AND user_id = ?", (post_id, user_id)).fetchone()
        if post is None:
            return False
        comment_ids = [row[0] for row in conn.execute(
            "SELECT id FROM post_comments WHERE post_id = ?", (post_id,)
        )]
        conn.execute("DELETE FROM reports WHERE target_type = 'post' AND target_id = ?", (post_id,))
        for comment_id in comment_ids:
            conn.execute(
                "DELETE FROM reports WHERE target_type = 'post_comment' AND target_id = ?", (comment_id,)
            )
        conn.execute("DELETE FROM post_comments WHERE post_id = ?", (post_id,))
        conn.execute("DELETE FROM posts WHERE id = ? AND user_id = ?", (post_id, user_id))
        conn.commit()
    if post["image_path"]:
        (FILES_DIR / Path(post["image_path"]).name).unlink(missing_ok=True)
    return True


def add_post_comment(user_id, post_id, content):
    """给帖子添加评论，返回是否成功和提示。"""
    content = (content or "").strip()
    if not content:
        return False, "评论不能为空。"
    blocked = contains_blocked(content)
    if blocked:
        return False, f"评论包含不当关键词「{blocked}」，不能发表。"
    with closing(sqlite3.connect(DB_PATH)) as conn:
        post = conn.execute("SELECT hidden FROM posts WHERE id = ?", (post_id,)).fetchone()
        if post is None or post[0]:
            return False, "帖子不存在或已被隐藏。"
        conn.execute(
            "INSERT INTO post_comments (post_id, user_id, content, created_at, hidden) VALUES (?, ?, ?, ?, 0)",
            (post_id, user_id, content, now_text()),
        )
        conn.commit()
    return True, "评论已发表。"


def list_post_comments(post_id):
    """按时间正序返回一条帖子下未隐藏的评论和作者名。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT c.*, u.username FROM post_comments c JOIN users u ON u.id = c.user_id "
            "WHERE c.post_id = ? AND c.hidden = 0 ORDER BY c.created_at, c.id",
            (post_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def delete_post_comment(user_id, comment_id):
    """评论作者或帖子主人可删除一条帖子评论。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT c.user_id AS comment_user, p.user_id AS owner FROM post_comments c "
            "JOIN posts p ON p.id = c.post_id WHERE c.id = ?",
            (comment_id,),
        ).fetchone()
        if row is None or user_id not in (row["comment_user"], row["owner"]):
            return False
        conn.execute(
            "DELETE FROM reports WHERE target_type = 'post_comment' AND target_id = ?", (comment_id,)
        )
        conn.execute("DELETE FROM post_comments WHERE id = ?", (comment_id,))
        conn.commit()
    return True


def get_report_target(target_type, target_id):
    """返回被举报内容的作者、标题、正文和隐藏状态，不存在返回 None。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        if target_type == "share":
            row = conn.execute(
                "SELECT s.title AS title, s.content AS content, s.hidden AS hidden, u.username AS author "
                "FROM shares s JOIN users u ON u.id = s.user_id WHERE s.id = ?",
                (target_id,),
            ).fetchone()
        elif target_type == "share_comment":
            row = conn.execute(
                "SELECT ('分享《' || s.title || '》的评论') AS title, c.content AS content, "
                "c.hidden AS hidden, u.username AS author FROM comments c "
                "JOIN users u ON u.id = c.user_id JOIN shares s ON s.id = c.share_id WHERE c.id = ?",
                (target_id,),
            ).fetchone()
        elif target_type == "post":
            row = conn.execute(
                "SELECT '帖子' AS title, p.content AS content, p.hidden AS hidden, u.username AS author "
                "FROM posts p JOIN users u ON u.id = p.user_id WHERE p.id = ?",
                (target_id,),
            ).fetchone()
        elif target_type == "post_comment":
            row = conn.execute(
                "SELECT '帖子评论' AS title, c.content AS content, c.hidden AS hidden, u.username AS author "
                "FROM post_comments c JOIN users u ON u.id = c.user_id WHERE c.id = ?",
                (target_id,),
            ).fetchone()
        else:
            row = None
    return dict(row) if row else None


def add_report(reporter_id, target_type, target_id, reason=""):
    """举报一条分享、帖子或评论，返回是否成功和提示。"""
    if target_type not in REPORT_TYPE_NAMES:
        return False, "无效的举报类型。"
    if get_report_target(target_type, target_id) is None:
        return False, "被举报的内容不存在。"
    with closing(sqlite3.connect(DB_PATH)) as conn:
        exists = conn.execute(
            "SELECT 1 FROM reports WHERE reporter_id = ? AND target_type = ? AND target_id = ? AND status = 'pending'",
            (reporter_id, target_type, target_id),
        ).fetchone()
        if exists:
            return False, "你已经举报过这条内容了。"
        conn.execute(
            "INSERT INTO reports (target_type, target_id, reporter_id, reason, status, created_at) "
            "VALUES (?, ?, ?, ?, 'pending', ?)",
            (target_type, target_id, reporter_id, reason.strip(), now_text()),
        )
        conn.commit()
    return True, "已提交举报，等待管理员处理。"


def list_reports():
    """返回全部举报记录，待审排在前，并带举报人用户名。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT r.*, u.username AS reporter FROM reports r JOIN users u ON u.id = r.reporter_id "
            "ORDER BY CASE WHEN r.status = 'pending' THEN 0 ELSE 1 END, r.id DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def set_target_hidden(target_type, target_id, hidden=1):
    """设置被举报内容的隐藏状态，成功返回 True。"""
    tables = {
        "share": "shares",
        "share_comment": "comments",
        "post": "posts",
        "post_comment": "post_comments",
    }
    table = tables.get(target_type)
    if table is None:
        return False
    with closing(sqlite3.connect(DB_PATH)) as conn:
        cursor = conn.execute(f"UPDATE {table} SET hidden = ? WHERE id = ?", (int(hidden), target_id))
        conn.commit()
    return cursor.rowcount > 0


def update_report_status(report_id, status):
    """更新一条举报的处理状态。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute("UPDATE reports SET status = ? WHERE id = ?", (status, report_id))
        conn.commit()


def show_flash():
    """显示并清除 session_state 中上一条成功或警告提示。"""
    flash = st.session_state.pop("flash", None)
    if isinstance(flash, tuple):
        getattr(st, flash[0])(flash[1])
    elif flash:
        st.success(flash)


def issue_remember_token(user_id):
    """签发 30 天自动登录 token，只把 SHA256 哈希写库。"""
    raw = secrets.token_urlsafe(32)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    now_ts = time.time()
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute("DELETE FROM remember_tokens WHERE expires_at <= ?", (now_ts,))
        conn.execute(
            "INSERT INTO remember_tokens (token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
            (digest, int(user_id), now_ts + REMEMBER_TOKEN_DAYS * 24 * 3600, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )
        conn.commit()
    return raw


def resolve_remember_token(raw_token):
    """校验自动登录 cookie token，返回用户；无效/过期返回 None。"""
    token = str(raw_token or "").strip()
    if not token or len(token) > 200:
        return None
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with closing(sqlite3.connect(DB_PATH)) as conn:
        row = conn.execute(
            "SELECT user_id, expires_at FROM remember_tokens WHERE token_hash = ?", (digest,)
        ).fetchone()
    if row is None or float(row[1]) <= time.time():
        return None
    return get_user(row[0])


def revoke_remember_token(raw_token):
    """退出时只撤销当前浏览器设备的自动登录 token。"""
    token = str(raw_token or "").strip()
    if not token:
        return
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute("DELETE FROM remember_tokens WHERE token_hash = ?", (digest,))
        conn.commit()


def read_remember_cookie():
    """从请求 cookie（含 Cookie 头回退）读取自动登录 token。"""
    try:
        token = str(st.context.cookies.get(REMEMBER_COOKIE_NAME, "") or "").strip()
        if token:
            return token
    except Exception:
        pass
    try:
        header = st.context.headers.get("Cookie") or st.context.headers.get("cookie") or ""
        for part in str(header).split(";"):
            if "=" not in part:
                continue
            name, value = part.split("=", 1)
            if name.strip() == REMEMBER_COOKIE_NAME:
                return value.strip().strip('"')
    except Exception:
        pass
    return ""


def write_remember_cookie(token):
    """通过同源 iframe 写入/清除 30 天自动登录 cookie（不写账号密码）。"""
    if token:
        value = json.dumps(REMEMBER_COOKIE_NAME + "=" + token + "; Max-Age=" + str(REMEMBER_TOKEN_DAYS * 24 * 3600) + "; Path=/; SameSite=Lax")
        clear = "false"
    else:
        value = json.dumps(REMEMBER_COOKIE_NAME + "=; Max-Age=0; Path=/; SameSite=Lax")
        clear = "true"
    if token:
        storage = "try{localStorage.setItem('shizhi_remember'," + json.dumps(token) + ");}catch(e){}"
    else:
        storage = "try{localStorage.removeItem('shizhi_remember');}catch(e){}"
    script = "<script>" + storage + "document.cookie = " + value + " + (location.protocol === 'https:' ? '; Secure' : '');</script>"
    st.iframe(script, height=1)


def announce_cloud_gateway_ready(nonce):
    """云版在入口页 iframe 中实际运行后，向外层入口页报告“已加载出来”。"""
    if not nonce:
        return
    script = (
        "<script>setTimeout(function(){try{window.top.postMessage("
        "{type:'shizhi-cloud-ready',nonce:" + json.dumps(nonce) + "},'*');"
        "}catch(e){}},120);</script>"
    )
    st.iframe(script, height=1)


def show_auth():
    """未登录时：空库先创建首个管理员，之后显示登录和注册表单。"""
    if st.session_state.pop("remember_auth_failed", False):
        st.warning("检测到上次的自动登录凭据，但它已失效或已退出；请重新输入账号密码。")
    st.title("📚 拾知")
    with closing(sqlite3.connect(DB_PATH)) as conn:
        has_user = conn.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None
    if not has_user:
        st.caption("这是你部署的自托管云版。请先创建管理员账号；数据只会保存在你配置的服务器数据目录。")
        with st.form("first_admin_form"):
            first_name = st.text_input("管理员用户名", key="first_admin_username")
            first_password = st.text_input("管理员密码", type="password", key="first_admin_password")
            first_confirm = st.text_input("确认密码", type="password", key="first_admin_confirm")
            first_clicked = st.form_submit_button("创建管理员")
        if first_clicked:
            first_name = (first_name or "").strip()
            error = validate_username(first_name) or validate_password(first_password)
            if error:
                st.warning(error)
            elif first_password != first_confirm:
                st.warning("两次输入的密码不一致。")
            else:
                try:
                    create_user(first_name, first_password, is_admin=1)
                except ValueError as exc:
                    st.error(str(exc))
                except sqlite3.Error as exc:
                    st.error(f"创建管理员失败（原文：{exc}）")
                else:
                    st.success(f"管理员「{first_name}」已创建，请用该账号登录。")
                    st.rerun()
        return
    st.caption("请先登录或注册。")
    login_tab, register_tab = st.tabs(["登录", "注册"])

    with login_tab:
        with st.form("login_form"):
            login_name = st.text_input("用户名", key="login_username")
            login_password = st.text_input("密码", type="password", key="login_password")
            login_remember = st.checkbox("在这台设备上自动登录（30 天）", value=True, key="login_remember")
            login_clicked = st.form_submit_button("登录")
        if login_clicked:
            user = login_user(login_name, login_password)
            if user is None:
                st.error("用户名或密码不正确。")
            else:
                if login_remember:
                    remember_token = issue_remember_token(user["id"])
                    st.session_state.remember_cookie_set = remember_token
                    st.session_state.remember_token_raw = remember_token
                else:
                    st.session_state.remember_cookie_clear = True
                st.session_state.user_id = user["id"]
                st.session_state.username = user["username"]
                st.session_state.flash = f"欢迎回来，{user['username']}！"
                st.rerun()

    with register_tab:
        st.caption("用户名 2–20 个字符，可用字母、数字、汉字或下划线；密码至少 8 位，且同时包含字母和数字。")
        with st.form("register_form"):
            new_username = st.text_input("注册用户名", key="register_username")
            new_password = st.text_input("注册密码", type="password", key="register_password")
            confirm_password = st.text_input("确认密码", type="password", key="register_confirm")
            register_clicked = st.form_submit_button("注册")
        if register_clicked:
            new_username = new_username.strip()
            error = validate_username(new_username) or validate_password(new_password)
            if error:
                st.warning(error)
            elif new_password != confirm_password:
                st.warning("两次输入的密码不一致。")
            else:
                try:
                    create_user(new_username, new_password)
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    st.success(f"注册成功，请使用「{new_username}」登录。")
    st.divider()
    with st.expander("🌐 云端服务器填写 / 切换"):
        show_cloud_server_switch("auth")
    show_app_downloads("auth")


def show_sidebar(user):
    """显示当前用户、退出登录确认和页面导航，返回选中的页面。"""
    with st.sidebar:
        st.markdown("### 📚 拾知")
        st.markdown(
            f"{avatar_html(user['id'], 28)} **{html.escape(user['username'])}**",
            unsafe_allow_html=True,
        )
        pages = ["我的资料", "分享区", "个人主页", "思维导图", "功能运行", "设置", "意见反馈", "使用说明"]
        if user["is_admin"]:
            pages.append("管理")
        nav_request = st.session_state.pop("nav_request", None)
        if nav_request in pages:
            st.session_state["main_nav"] = nav_request
        page = st.radio("导航", pages, key="main_nav")
        st.divider()
        if st.session_state.get("pending_logout"):
            st.warning("确定退出登录吗？")
            col_yes, col_no = st.columns(2)
            if col_yes.button("确认退出", key="confirm_logout"):
                st.session_state.do_logout = True
                st.rerun()
            if col_no.button("取消", key="cancel_logout"):
                st.session_state.pop("pending_logout", None)
                st.rerun()
        elif st.button("退出登录", key="logout_button"):
            st.session_state.pending_logout = True
            st.rerun()
        st.divider()
        st.markdown("**🌐 另一个版本**")
        st.link_button("打开拾知 · 设备版", DEVICE_EDITION_URL, use_container_width=True)
        st.markdown(f'<a href="{DEVICE_EDITION_URL}" target="_self">如果打不开新标签，点这里在同一页打开设备版</a>', unsafe_allow_html=True)
        st.caption("设备版网址：" + DEVICE_EDITION_URL)
        st.caption("设备版是离线个人资料库，数据只保存在使用者自己的设备，不连接本服务器。")
    return page


def show_tag_manager(user_id, labels):
    """画出标签管理：新增、改说明和关键词、确认删除。"""
    version = st.session_state.get("tags_version", 0)
    st.caption("删除标签不会删除记录，只会去掉记录上的这个标签。")

    with st.form(f"add_label_form_{version}", enter_to_submit=False):
        col_name, col_desc, col_kw = st.columns([1, 2, 2])
        new_name = col_name.text_input("新标签名")
        new_desc = col_desc.text_input("新标签说明")
        new_keywords = col_kw.text_input("新标签关键词（逗号分隔）")
        add_clicked = st.form_submit_button("新增标签")

    if add_clicked:
        new_name = new_name.strip()
        if not new_name:
            st.warning("请填写标签名称。")
        elif "," in new_name or "，" in new_name:
            st.warning("标签名称不能包含逗号。")
        else:
            try:
                add_tag(user_id, new_name, new_desc, new_keywords)
            except sqlite3.IntegrityError:
                st.warning("标签名称已存在，请换一个。")
            else:
                st.session_state.tags_version = version + 1
                st.session_state.form_version = st.session_state.get("form_version", 0) + 1
                st.session_state.flash = f"已新增标签「{new_name}」。"
                st.rerun()

    for label in labels:
        with st.container(border=True):
            st.markdown(f"**{label['name']}**")
            description = st.text_input(
                "说明", value=label["description"], key=f"label_desc_{label['name']}_{version}"
            )
            keywords = st.text_input(
                "关键词（逗号分隔）", value=label["keywords"], key=f"label_kw_{label['name']}_{version}"
            )
            col_save, col_delete, _ = st.columns([1, 1, 4])
            if col_save.button("保存标签", key=f"save_label_{label['name']}_{version}"):
                update_tag(user_id, label["name"], description, keywords)
                st.session_state.tags_version = version + 1
                st.session_state.flash = f"已更新标签「{label['name']}」。"
                st.rerun()
            if col_delete.button("删除标签", key=f"delete_label_{label['name']}_{version}"):
                st.session_state.pending_delete_label = label["name"]
                st.rerun()

    pending = st.session_state.get("pending_delete_label")
    if pending:
        st.warning(f"确定删除标签「{pending}」吗？已存记录不会删除，只会去掉这个标签。")
        col_yes, col_no, _ = st.columns([1, 1, 4])
        if col_yes.button("确认删除", key="confirm_delete_label"):
            delete_tag(user_id, pending)
            st.session_state.pop("pending_delete_label", None)
            st.session_state.tags_version = version + 1
            st.session_state.form_version = st.session_state.get("form_version", 0) + 1
            st.session_state.flash = f"已删除标签「{pending}」，相关记录只去掉了这个标签。"
            st.rerun()
        if col_no.button("取消", key="cancel_delete_label"):
            st.session_state.pop("pending_delete_label", None)
            st.session_state.flash = "已取消删除标签。"
            st.rerun()


def show_inbox_records(user_id, inbox_records, label_names):
    """画出我的资料里的待分类区块，允许预览并选择标签后确认归类。"""
    st.subheader(f"📥 待分类（{len(inbox_records)}）")
    if not inbox_records:
        st.caption("还没有待分类资料。悬浮速记、全屏识别草稿确认后，会先进入这里。")
        return
    st.caption("这些资料还没有分类，不会出现在下面的正式资料列表。确认归类后才会进入资料列表。")
    for record in inbox_records:
        with st.container(border=True):
            st.markdown(f"**{html.escape(record['title'])}**")
            st.caption(f"{TYPE_NAMES.get(record['type'], record['type'])} · {record['created_at']} · 待分类")
            if record["type"] == "text":
                text_preview = record["content"] if len(record["content"]) <= 1600 else record["content"][:1600] + "…"
                st.write(text_preview)
                if record.get("source_image"):
                    source_path = DATA_DIR / record["source_image"]
                    if source_path.exists():
                        st.image(str(source_path), width=220, caption="原图")
            elif record["type"] == "image":
                path = DATA_DIR / record["content"]
                if path.exists():
                    st.image(str(path), width=260)
                else:
                    st.warning("图片文件不存在。")
            elif record["type"] == "video":
                path = DATA_DIR / record["content"]
                if path.exists():
                    st.video(str(path))
                else:
                    st.warning("视频文件不存在。")
            else:
                path = DATA_DIR / record["content"]
                if path.exists():
                    st.download_button(
                        "⬇ 下载原文件",
                        data=path.read_bytes(),
                        file_name=record["title"],
                        mime="application/octet-stream",
                        key=f"inbox_download_{record['id']}",
                    )
                else:
                    st.warning("附件文件不存在。")
            if record.get("summary"):
                st.caption("说明：" + record["summary"])
            if label_names:
                chosen = st.multiselect(
                    "选择分类标签（可多选）", label_names, key=f"inbox_tags_{record['id']}"
                )
                if st.button("确认归类", key=f"inbox_classify_{record['id']}"):
                    if not chosen:
                        st.warning("请至少选择一个标签，再确认归类。")
                    elif classify_record(user_id, record["id"], chosen):
                        st.session_state.flash = ("success", "已归类：" + record["title"])
                        st.rerun()
            else:
                st.info("还没有标签，请先在「标签管理」里新增，再回来归类。")


def show_my_records(user):
    """画出当前登录用户的「我的资料」页。"""
    user_id = user["id"]
    labels = get_tags(user_id)
    label_names = [label["name"] for label in labels]

    st.title("📚 我的资料")
    st.caption(f"当前用户：{user['username']} · 已登录你部署的自托管云版")
    if labels:
        intro = "；".join(f"{label['name']}：{label['description'] or '暂无说明'}" for label in labels)
        st.caption("标签说明：" + intro)
    else:
        st.caption("标签说明：还没有标签，请在下面的「标签管理」里新增。")

    inbox_records = [record for record in list_records(user_id) if record.get("inbox")]
    show_inbox_records(user_id, inbox_records, label_names)
    st.divider()

    with st.expander("🏷️ 标签管理"):
        show_tag_manager(user_id, labels)

    version = st.session_state.get("form_version", 0)
    tag_version = st.session_state.get("tags_version", 0)
    pending = st.session_state.pop("pending_fill", None)
    if pending is not None:
        st.session_state[f"title_{version}"] = pending["title"]
        st.session_state[f"summary_{version}"] = pending["summary"]
        st.session_state[f"tags_{version}"] = [t for t in pending["tags"] if t in label_names]
        if "text" in pending:
            st.session_state[f"text_{version}"] = pending["text"]

    with st.form(f"add_form_{version}", enter_to_submit=False):
        st.subheader("添加资料")
        title = st.text_input("标题", key=f"title_{version}")
        summary = st.text_area("摘要", key=f"summary_{version}", height=80)
        tags = st.multiselect("标签", label_names, key=f"tags_{version}")
        text = st.text_area("粘贴文本", key=f"text_{version}")
        upload = st.file_uploader("或上传一张图片 / 一个文件", key=f"upload_{version}")
        video_upload = st.file_uploader(
            "或上传视频（mp4 / webm，≤100MB）",
            type=["mp4", "webm"],
            key=f"record_video_upload_{version}",
            help="视频保存到 data/videos，单条不超过 100MB；保存后用 st.video 播放。",
        )
        col_rule, col_ai, col_save, _ = st.columns([1, 1, 1, 3])
        rule_clicked = col_rule.form_submit_button("自动整理")
        ai_clicked = col_ai.form_submit_button("AI 整理")
        submitted = col_save.form_submit_button("保存")

    notice = st.session_state.pop("organize_notice", None)
    if notice:
        getattr(st, notice[0])(notice[1])

    if rule_clicked:
        if not text.strip():
            st.warning("请先粘贴文本，再点自动整理。")
        else:
            result = organize(text, user_id)
            st.session_state.pending_fill = result
            if result["hits"]:
                reason = f"出现了 {'、'.join(result['hits'])}，所以推荐 {'、'.join(result['tags'])}"
            else:
                reason = "没有命中关键词，没有推荐标签。"
            st.session_state.organize_notice = ("info", reason)
            st.rerun()
    elif ai_clicked:
        if not text.strip():
            st.warning("请先粘贴文本，再点 AI 整理。")
        else:
            result, error = organize_with_ai(text, user_id)
            if result is None:
                fallback = organize(text, user_id)
                st.session_state.pending_fill = fallback
                message = f"AI 整理失败（{error}），已退回规则整理结果。"
                if fallback["hits"]:
                    message += f" 出现了 {'、'.join(fallback['hits'])}，所以推荐 {'、'.join(fallback['tags'])}。"
                st.session_state.organize_notice = ("warning", message)
            else:
                st.session_state.pending_fill = result
                st.session_state.organize_notice = ("success", "AI 整理完成，可修改后保存。")
            st.rerun()

    if submitted:
        title = title.strip()
        summary = summary.strip()
        text = text.strip()
        tags = [tag for tag in tags if tag in label_names]
        if upload is not None and video_upload is None and Path(upload.name or "").suffix.lower() in (".mp4", ".webm"):
            video_upload = upload
            upload = None
        if not title:
            st.warning("请填写标题。")
        elif text and (upload or video_upload):
            st.warning("文本和上传文件请二选一。")
        elif text:
            add_record(user_id, "text", text, title, tags, summary)
            st.session_state.flash = "已保存文本资料。"
            st.session_state.form_version = version + 1
            st.rerun()
        elif upload and video_upload:
            st.warning("普通上传和视频请二选一。")
        elif upload:
            content, record_type = copy_upload(upload)
            add_record(user_id, record_type, content, title, tags, summary)
            st.session_state.flash = "已保存上传的资料。"
            st.session_state.form_version = version + 1
            st.rerun()
        elif video_upload:
            problem = validate_video_upload(video_upload)
            if problem:
                st.warning(problem)
            else:
                content = copy_video_upload(video_upload)
                add_record(user_id, "video", content, title, tags, summary)
                st.session_state.flash = "已保存视频资料。"
                st.session_state.form_version = version + 1
                st.rerun()
        else:
            st.warning("请粘贴文本、上传图片 / 文件 / 视频。")

    st.divider()
    col_search, col_filter = st.columns([3, 1])
    keyword = col_search.text_input("搜索", placeholder="输入关键词，搜索标题、正文、标签").strip()
    selected_label = col_filter.selectbox("按标签筛选", ["全部"] + label_names, key=f"filter_{tag_version}")
    tag_filter = None if selected_label == "全部" else selected_label
    records = [record for record in search_records(user_id, keyword, tag_filter) if not record.get("inbox")]
    my_shares = {share["record_id"]: share for share in list_user_shares(user_id, include_hidden=True)}

    col_title, col_export, col_json = st.columns([4, 1, 1])
    col_title.subheader(f"资料列表（{len(records)} 条）")
    col_export.download_button(
        "导出 Markdown",
        data=export_markdown(records),
        file_name="学习资料.md",
        mime="text/markdown",
        key="export_markdown",
        disabled=not records,
    )
    col_json.download_button(
        "导出 JSON 备份",
        data=json.dumps(export_backup_json(user_id), ensure_ascii=False, indent=2).encode("utf-8"),
        file_name="拾知云版备份.json",
        mime="application/json",
        key="export_json_backup",
        disabled=not records,
    )
    with st.expander("⬆️ 导入 JSON 备份（兼容设备版备份）"):
        st.caption("追加导入设备版或云版导出的 .json 备份；含图片/文件/视频附件，不覆盖现有资料。")
        backup_upload = st.file_uploader("选择 JSON 备份文件", type=["json"], key="backup_json_upload")
        if st.button("导入 JSON 备份", key="import_json_button"):
            if backup_upload is None:
                st.warning("请先选择 JSON 备份文件。")
            else:
                try:
                    backup_text = backup_upload.getvalue().decode("utf-8-sig")
                except UnicodeDecodeError:
                    st.error("备份文件不是 UTF-8 文本，无法读取。")
                else:
                    added, skipped, notes = import_backup_json(user_id, backup_text)
                    if added or skipped:
                        detail = f"新增 {added} 条" + (f"，跳过 {skipped} 条" if skipped else "")
                        if notes:
                            detail += "（" + "；".join(notes[:2]) + "）"
                        st.session_state.flash = ("success" if added else "warning", "JSON 备份导入完成：" + detail)
                        st.rerun()
                    else:
                        st.error("导入失败：" + (notes[0] if notes else "没有可导入的资料。"))

    if not records:
        st.info("没有找到资料。" if keyword or tag_filter else "还没有资料，先添加一条吧。")

    for record in records:
        with st.container(border=True):
            left, right = st.columns([7, 2])
            with left:
                st.subheader(record["title"])
                tags_text = "、".join(split_list(record["tags"] or "")) or "无"
                st.caption(
                    f"类型：{TYPE_NAMES[record['type']]}（{record['type']}） · 分类：{record['category'] or '无'}"
                    f" · 时间：{record['created_at']} · 标签：{tags_text}"
                    + (" · 已隐藏（仅自己可见）" if record.get("hidden") else "")
                )
                st.write("摘要：" + (record["summary"] or "暂无摘要"))
                if record["type"] == "text":
                    st.write(record["content"])
                    if record.get("source_image"):
                        source_path = DATA_DIR / record["source_image"]
                        if source_path.exists():
                            st.image(str(source_path), width=320, caption="OCR 原图")
                        else:
                            st.warning("OCR 原图文件不存在。")
                elif record["type"] == "image":
                    image_path = DATA_DIR / record["content"]
                    if image_path.exists():
                        st.image(str(image_path), width=320)
                    else:
                        st.warning("图片文件不存在。")
                elif record["type"] == "video":
                    video_path = DATA_DIR / record["content"]
                    if video_path.exists():
                        st.video(str(video_path))
                    else:
                        st.warning("视频文件不存在。")
                else:
                    st.write(f"文件路径：{record['content']}")
                if record.get("source_url"):
                    st.markdown(f"来源：{record['source_url']}")
            share = my_shares.get(record["id"])
            if share:
                if right.button("取消分享", key=f"unshare_{record['id']}"):
                    cancel_share(user_id, share["id"])
                    st.session_state.flash = ("success", "已取消分享。")
                    st.rerun()
                share_marks = []
                if share["hidden"]:
                    share_marks.append("已被管理员隐藏")
                if share.get("owner_hidden"):
                    share_marks.append("已隐藏分享")
                if share.get("record_hidden"):
                    share_marks.append("资料已隐藏")
                right.caption(" · ".join(share_marks) if share_marks else "已分享")
            else:
                if right.button("分享", key=f"share_{record['id']}"):
                    st.session_state.pending_share_record = record["id"]
                    st.rerun()
            if right.button("取消隐藏" if record.get("hidden") else "隐藏", key=f"toggle_record_hidden_{record['id']}"):
                new_hidden = not bool(record.get("hidden"))
                if set_record_hidden(user_id, record["id"], new_hidden):
                    message = "已隐藏这条资料；分享区、搜索、热度榜、别人主页不再显示，自己仍可见。"
                    if not new_hidden:
                        message = "已取消隐藏这条资料。"
                    st.session_state.flash = ("info", message)
                st.rerun()
            if right.button("删除", key=f"delete_{record['id']}"):
                delete_record(user_id, record["id"])
                st.rerun()


def render_share_card(user, share, key_prefix=""):
    """画出一条分享卡片：作者头像、浏览/热度、点赞收藏关注转发和评论区。"""
    user_id = user["id"]
    scope = f"{key_prefix}{share['id']}"
    share = mark_share_viewed(share)
    comment_count = int(share.get("comment_count") or 0)
    with st.container(border=True):
        st.subheader(share["title"])
        st.markdown(
            f"{avatar_html(share['user_id'], 28)} **{html.escape(share['username'])}**"
            f" · {share['created_at']}",
            unsafe_allow_html=True,
        )
        tags_text = "、".join(split_list(share["tags"] or "")) or "无"
        st.caption(
            f"标签：{tags_text} · 浏览：{share['views']} · 点赞：{share['likes']} · "
            f"收藏：{share['favorites']} · 评论：{comment_count} · 热度：{share_heat(share)}"
        )
        st.write("摘要：" + (share["summary"] or "暂无摘要"))
        if share["type"] == "video":
            video_path = DATA_DIR / share_attachment_path(share)
            if video_path.exists():
                st.video(str(video_path))
            else:
                st.warning("视频文件不存在。")
        col_like, col_fav, col_follow, col_forward, col_report, col_own = st.columns(
            [1, 1, 1.2, 1.2, 0.8, 1.2]
        )
        if has_liked(user_id, share["id"]):
            col_like.caption(f"👍 已点赞（{share['likes']}）")
        elif col_like.button(f"👍 点赞（{share['likes']}）", key=f"like_{scope}"):
            if like_share(user_id, share["id"]):
                st.session_state.flash = ("success", "点赞成功。")
            st.rerun()
        favorited = has_favorited(user_id, share["id"])
        favorite_label = "⭐ 已收藏（点击取消）" if favorited else f"⭐ 收藏（{share['favorites']}）"
        if col_fav.button(favorite_label, key=f"fav_{scope}"):
            new_state, message = toggle_favorite(user_id, share["id"])
            st.session_state.flash = ("success" if new_state else "info", message)
            st.rerun()
        if share["user_id"] != user_id:
            following = is_following(user_id, share["user_id"])
            follow_label = "已关注（点击取消）" if following else "关注作者"
            if col_follow.button(
                f"{follow_label}（{follower_count(share['user_id'])}）",
                key=f"follow_{scope}",
            ):
                new_state, message = toggle_follow(user_id, share["user_id"])
                st.session_state.flash = ("success" if new_state else "info", message)
                st.rerun()
        else:
            col_follow.caption("自己的分享")
        if col_forward.button("转发分享链接", key=f"forward_share_{scope}"):
            link = build_share_link(share["id"])
            if copy_text_to_clipboard(link):
                st.session_state.flash = ("success", f"已复制分享链接：{link}")
            else:
                st.session_state.flash = ("info", f"分享链接：{link}")
            st.rerun()
        if share["user_id"] == user_id:
            if col_own.button("隐藏分享", key=f"hide_share_{scope}"):
                if set_share_owner_hidden(user_id, share["id"], True):
                    st.session_state.flash = ("info", "已隐藏这条分享；可在个人主页取消隐藏。")
                st.rerun()
            if col_own.button("取消分享", key=f"sharezone_unshare_{scope}"):
                cancel_share(user_id, share["id"])
                st.session_state.flash = ("success", "已取消分享。")
                st.rerun()
        elif not share["hidden"] and col_report.button("举报", key=f"report_share_{scope}"):
            reported, message = add_report(user_id, "share", share["id"])
            st.session_state.flash = ("info" if reported else "warning", message)
            st.rerun()
        with st.expander("查看详情 / 评论"):
            if share["type"] == "text":
                st.write(share["content"])
            elif share["type"] == "image":
                image_path = DATA_DIR / share_attachment_path(share)
                if image_path.exists():
                    st.image(str(image_path), width=320)
                else:
                    st.warning("图片文件不存在。")
            elif share["type"] == "video":
                st.caption("视频在上方播放。")
            elif share["type"] == "file":
                attachment = share_attachment_path(share)
                file_path = DATA_DIR / attachment if attachment else None
                if file_path is None or not file_path.exists():
                    st.warning("文件不存在。")
                else:
                    display_name = share_upload_display_name(attachment)
                    try:
                        file_bytes = file_path.read_bytes()
                    except OSError:
                        st.warning("文件读取失败，请稍后重试。")
                    else:
                        st.download_button(
                            f"⬇ 下载 {display_name}",
                            data=file_bytes,
                            file_name=display_name,
                            mime=mimetypes.guess_type(display_name)[0] or "application/octet-stream",
                            key=f"share_download_{scope}",
                        )
            else:
                st.write(share["content"])
            st.markdown("**评论**")
            comments = list_share_comments(share["id"])
            if not comments:
                st.caption("还没有评论。")
            for comment in comments:
                col_text, col_del, col_rep = st.columns([6, 1, 1])
                col_text.markdown(
                    f"{avatar_html(comment['user_id'], 24)} **{html.escape(comment['username'])}**"
                    f" · {comment['created_at']}",
                    unsafe_allow_html=True,
                )
                col_text.write(comment["content"])
                if comment["user_id"] == user_id or share["user_id"] == user_id:
                    if col_del.button("删除", key=f"delete_share_comment_{scope}_{comment['id']}"):
                        delete_share_comment(user_id, comment["id"])
                        st.session_state.flash = ("success", "已删除评论。")
                        st.rerun()
                if comment["user_id"] != user_id:
                    if col_rep.button("举报", key=f"report_share_comment_{scope}_{comment['id']}"):
                        reported, message = add_report(user_id, "share_comment", comment["id"])
                        st.session_state.flash = ("info" if reported else "warning", message)
                        st.rerun()
            with st.form(f"share_comment_form_{scope}", enter_to_submit=False):
                new_comment = st.text_input("写评论", key=f"share_comment_input_{scope}")
                comment_clicked = st.form_submit_button(
                    "发表评论", key=f"share_comment_submit_{scope}"
                )
            if comment_clicked:
                posted, message = add_share_comment(user_id, share["id"], new_comment)
                st.session_state.flash = ("success" if posted else "warning", message)
                if posted:
                    st.session_state.clear_comment_key = f"share_comment_input_{scope}"
                st.rerun()


def show_share_zone(user, focus_id=None):
    """画出分享区：总热度/类热度/最新、搜索、互动、统一分享上传和转发链接详情。"""
    user_id = user["id"]
    st.title("🌐 分享区")
    if focus_id is not None:
        if st.button("← 返回分享区", key="back_from_share_link"):
            st.query_params.clear()
            st.rerun()
        target_shares = [share for share in list_shares("") if share["id"] == focus_id]
        if not target_shares:
            st.warning("这条分享不存在或已被隐藏。")
        else:
            st.caption("你正在通过转发链接打开这条分享。")
            render_share_card(user, target_shares[0])
        return
    sort_mode = st.radio(
        "排序方式",
        ["总热度区", "类热度区", "最新"],
        horizontal=True,
        key="share_sort_mode",
    )
    keyword = st.text_input("搜索分享", placeholder="搜标题、正文、标签、作者名").strip()
    shares = list_shares(keyword)
    st.caption(f"{sort_mode}（{len(shares)} 条） · {HEAT_FORMULA}")
    with st.expander("📤 上传分享（文本 / 图片 / 文件 / 视频）"):
        st.caption(
            "图片 png/jpg/jpeg/gif/webp/bmp ≤10MB；文件任意类型 ≤50MB；视频 mp4/webm ≤100MB。"
            "确认后会写入分享表，图片/文件/视频存进 data/share_uploads。"
        )
        show_share_upload_form(user)
    if not shares:
        st.info("没有找到分享。" if keyword else "还没有公开分享。")
    elif sort_mode == "类热度区":
        categories = {}
        for share in shares:
            tag_list = split_list(share["tags"] or "") or ["未分类"]
            for tag in tag_list:
                categories.setdefault(tag, []).append(share)
        ordered = sorted(
            categories.items(),
            key=lambda pair: (sum(share_heat(item) for item in pair[1]), pair[0]),
            reverse=True,
        )
        for tag, items in ordered:
            total_heat = sum(share_heat(item) for item in items)
            st.subheader(f"🏷️ {tag}（类热度 {total_heat}）")
            for share in sorted(
                items,
                key=lambda item: (
                    share_heat(item), item["likes"], item["views"], item["id"]
                ),
                reverse=True,
            ):
                render_share_card(
                    user, share, key_prefix=f"cat_{hashlib.md5(tag.encode('utf-8')).hexdigest()[:8]}_"
                )
    elif sort_mode == "最新":
        for share in sorted(shares, key=lambda item: (item["created_at"], item["id"]), reverse=True):
            render_share_card(user, share)
    else:
        for share in sorted(
            shares,
            key=lambda item: (
                share_heat(item), item["likes"], item["views"], item["id"]
            ),
            reverse=True,
        ):
            render_share_card(user, share)


def show_home(user):
    """画出个人主页：浏览用户、发帖评论、上传视频、查看分享和关注作者。"""
    st.title("🏠 个人主页")
    users = list_users()
    usernames = [item["username"] for item in users]
    default_index = usernames.index(user["username"]) if user["username"] in usernames else 0
    viewed_name = st.selectbox("查看谁的主页", usernames, index=default_index, key="homepage_user")
    viewed = next(item for item in users if item["username"] == viewed_name)
    viewed_id = viewed["id"]
    is_self = viewed_id == user["id"]
    can_moderate = bool(user["is_admin"])
    st.markdown(
        f"<div style='display:flex;align-items:center;gap:14px;'>"
        f"{avatar_html(viewed_id, 64)}"
        f"<div><div style='font-size:24px;font-weight:bold;'>{html.escape(viewed['username'])}</div>"
        f"<div style='color:gray;'>公开主页 · 帖子与分享</div></div></div>",
        unsafe_allow_html=True,
    )
    st.caption(f"关注者：{follower_count(viewed_id)}")
    if not is_self:
        following = is_following(user["id"], viewed_id)
        if st.button(
            "已关注（点击取消关注）" if following else "关注作者",
            key=f"profile_follow_{viewed_id}",
        ):
            new_state, message = toggle_follow(user["id"], viewed_id)
            st.session_state.flash = ("success" if new_state else "info", message)
            st.rerun()

    if is_self:
        post_version = st.session_state.get("post_version", 0)
        with st.form(f"new_post_form_{post_version}", enter_to_submit=False):
            post_text = st.text_area("写点什么", key=f"post_text_{post_version}", height=80)
            post_image = st.file_uploader(
                "可选一张图片", type=["png", "jpg", "jpeg", "gif", "webp", "bmp"],
                key=f"post_image_{post_version}",
            )
            post_clicked = st.form_submit_button("发布帖子")
        if post_clicked:
            content = post_text.strip()
            blocked = contains_blocked(content)
            if not content:
                st.warning("请写点内容再发布。")
            elif blocked:
                st.warning(f"内容包含不当关键词「{blocked}」，不能发布。")
            else:
                image_path = ""
                if post_image is not None:
                    image_path, _ = copy_upload(post_image)
                posted, message = create_post(user["id"], content, image_path)
                if posted:
                    st.session_state.post_version = post_version + 1
                    st.session_state.flash = ("success", message)
                    st.rerun()
                st.warning(message)
        with st.expander("🎬 上传视频到个人主页（mp4 / webm，≤100MB）"):
            st.caption(
                "视频会存进 data/videos，确认后同时展示在个人主页和分享区，用 st.video 播放并显示浏览数。"
            )
            show_video_upload_form(user)

    posts = list_posts(viewed_id, include_hidden=is_self or can_moderate)
    st.subheader(f"帖子（{len(posts)} 条）")
    if not posts:
        st.info("还没有帖子。")
    for post in posts:
        with st.container(border=True):
            st.markdown(
                f"{avatar_html(post['user_id'], 28)} **{html.escape(post['username'])}** · {post['created_at']}"
                + (" · 已被管理员隐藏" if post["hidden"] else ""),
                unsafe_allow_html=True,
            )
            st.write(post["content"])
            if post["image_path"]:
                image_path = DATA_DIR / post["image_path"]
                if image_path.exists():
                    st.image(str(image_path), width=320)
                else:
                    st.warning("帖子图片不存在。")
            col_del, col_report, _ = st.columns([1, 1, 5])
            if post["user_id"] == user["id"]:
                if col_del.button("删除帖子", key=f"delete_post_{post['id']}"):
                    delete_post(user["id"], post["id"])
                    st.session_state.flash = ("success", "已删除帖子。")
                    st.rerun()
            elif not post["hidden"] and col_report.button("举报", key=f"report_post_{post['id']}"):
                reported, message = add_report(user["id"], "post", post["id"])
                st.session_state.flash = ("info" if reported else "warning", message)
                st.rerun()
            st.markdown("**评论**")
            comments = list_post_comments(post["id"])
            if not comments:
                st.caption("还没有评论。")
            for comment in comments:
                col_text, col_del, col_rep = st.columns([6, 1, 1])
                col_text.markdown(
                    f"{avatar_html(comment['user_id'], 24)} **{html.escape(comment['username'])}**"
                    f" · {comment['created_at']}",
                    unsafe_allow_html=True,
                )
                col_text.write(comment["content"])
                if comment["user_id"] == user["id"] or post["user_id"] == user["id"]:
                    if col_del.button("删除", key=f"delete_post_comment_{comment['id']}"):
                        delete_post_comment(user["id"], comment["id"])
                        st.session_state.flash = ("success", "已删除评论。")
                        st.rerun()
                if comment["user_id"] != user["id"]:
                    if col_rep.button("举报", key=f"report_post_comment_{comment['id']}"):
                        reported, message = add_report(user["id"], "post_comment", comment["id"])
                        st.session_state.flash = ("info" if reported else "warning", message)
                        st.rerun()
            if not post["hidden"]:
                with st.form(f"post_comment_form_{post['id']}", enter_to_submit=False):
                    new_comment = st.text_input("写评论", key=f"post_comment_input_{post['id']}")
                    comment_clicked = st.form_submit_button("发表评论")
                if comment_clicked:
                    posted, message = add_post_comment(user["id"], post["id"], new_comment)
                    st.session_state.flash = ("success" if posted else "warning", message)
                    if posted:
                        st.session_state.clear_comment_key = f"post_comment_input_{post['id']}"
                    st.rerun()

    shares = list_user_shares(viewed_id, include_hidden=is_self or can_moderate)
    st.subheader(f"分享的资料（{len(shares)} 条）")
    if not shares:
        st.info("还没有分享资料。")
    for share in shares:
        share = mark_share_viewed(share)
        with st.container(border=True):
            st.markdown(f"**{share['title']}**")
            tags_text = "、".join(split_list(share["tags"] or "")) or "无"
            st.caption(
                f"标签：{tags_text} · {share['created_at']} · 浏览：{share['views']} · "
                f"👍 {share['likes']} · ⭐ {share['favorites']} · 热度：{share_heat(share)}"
                + (" · 已被管理员隐藏" if share["hidden"] else "")
                + (" · 已隐藏" if share.get("owner_hidden") else "")
                + (" · 资料已隐藏" if share.get("record_hidden") else "")
            )
            st.write("摘要：" + (share["summary"] or "暂无摘要"))
            if share["type"] == "video":
                video_path = DATA_DIR / share["content"]
                if video_path.exists():
                    st.video(str(video_path))
                else:
                    st.warning("视频文件不存在。")
            if share["user_id"] == user["id"]:
                owner_hidden = bool(share.get("owner_hidden"))
                if st.button(
                    "取消隐藏" if owner_hidden else "隐藏分享",
                    key=f"home_share_hide_{share['id']}",
                ):
                    set_share_owner_hidden(user["id"], share["id"], not owner_hidden)
                    st.session_state.flash = (
                        "info",
                        "已取消隐藏这条分享。" if owner_hidden else "已隐藏这条分享；你自己仍能看到并恢复。",
                    )
                    st.rerun()


def show_admin(user):
    """画出管理员待审举报页，可隐藏被举报内容或忽略举报。"""
    st.title("🛡️ 管理")
    if not user["is_admin"]:
        st.error("只有管理员可以进入管理页。")
        return
    st.caption("演示级审核：本地关键词拦截 + 用户举报 + 管理员人工隐藏。")
    reports = list_reports()
    pending = [report for report in reports if report["status"] == "pending"]
    st.subheader(f"待审举报（{len(pending)} 条）")
    if not pending:
        st.info("暂无待审举报。")
    for report in pending:
        target = get_report_target(report["target_type"], report["target_id"])
        with st.container(border=True):
            st.caption(
                f"举报 #{report['id']} · {REPORT_TYPE_NAMES.get(report['target_type'], report['target_type'])}"
                f" · 举报人：{report['reporter']} · {report['created_at']}"
            )
            if target is None:
                st.warning("被举报内容已不存在。")
            else:
                st.write(
                    f"作者：{target['author']} · 标题：{target['title']}"
                    + (" · 已隐藏" if target["hidden"] else "")
                )
                st.write("内容：" + target["content"][:300])
            col_hide, col_ignore, _ = st.columns([1, 1, 4])
            if col_hide.button("隐藏内容", key=f"hide_report_{report['id']}", disabled=target is None):
                set_target_hidden(report["target_type"], report["target_id"], 1)
                update_report_status(report["id"], "hidden")
                st.session_state.flash = ("success", "已隐藏被举报内容。")
                st.rerun()
            if col_ignore.button("忽略", key=f"ignore_report_{report['id']}"):
                update_report_status(report["id"], "ignored")
                st.session_state.flash = ("info", "已忽略该举报。")
                st.rerun()
    processed = [report for report in reports if report["status"] != "pending"]
    with st.expander(f"已处理举报（{len(processed)} 条）"):
        if not processed:
            st.caption("暂无。")
        for report in processed:
            status_name = {"hidden": "已隐藏", "ignored": "已忽略"}.get(report["status"], report["status"])
            st.caption(
                f"#{report['id']} · {REPORT_TYPE_NAMES.get(report['target_type'], report['target_type'])}"
                f" · {status_name} · 举报人：{report['reporter']} · {report['created_at']}"
            )


def show_mindmap(user):
    """每次打开都从 data.db 动态重建导图，可导出带时间戳的 .md 和 .html。"""
    user_id = user["id"]
    st.title("🧠 思维导图")
    st.caption("实时版：每次打开都从 data.db 重新构建。一级是标签，二级是记录的其他标签或命中关键词（没有就是「未分类」），叶子是记录标题。")
    records = list_records(user_id)
    if not records:
        st.info("还没有资料。先在「我的资料」添加一条，再回来打开导图。")
        return
    markdown = build_dynamic_mindmap(user_id)
    if not markdown:
        st.info("还没有可以生成的导图内容。")
        return
    st.caption("最近 24 小时新增的记录标题前带「新」，导图随资料库自动更新，不需要点重新生成。")
    st.subheader("树形大纲")
    st.markdown(markdown)
    with st.expander("查看 Markdown 原文"):
        st.code(markdown, language="markdown")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    col_md, col_html, _ = st.columns([1, 1, 5])
    col_md.download_button(
        "导出 .md", data=markdown, file_name=f"思维导图_{stamp}.md",
        mime="text/markdown", key="mindmap_md",
    )
    col_html.download_button(
        "导出 .html", data=mindmap_html(markdown), file_name=f"思维导图_{stamp}.html",
        mime="text/html", key="mindmap_html",
    )


def show_share_confirmation(user):
    """在上传分享数据前显示只有「确认」「取消」两个按钮的确认框。"""
    pending_record = st.session_state.get("pending_share_record")
    pending_video = st.session_state.get("pending_video_share")
    pending_upload = st.session_state.get("pending_upload_share")
    if pending_record is None and pending_video is None and pending_upload is None:
        return
    with st.container(border=True):
        st.warning(SHARE_CONFIRM_TEXT)
        if pending_record is not None:
            st.caption(f"待分享资料：记录 #{pending_record}")
        elif pending_upload is not None:
            upload_name = pending_upload.get("filename") or "无附件"
            st.caption(
                f"待分享{TYPE_NAMES.get(pending_upload.get('kind'), '内容')}："
                f"{pending_upload.get('title', '')}（{upload_name}）"
            )
        elif pending_video:
            st.caption(f"待分享视频：{pending_video.get('title', '')}")
        col_yes, col_no = st.columns(2)
        if col_yes.button("确认", key="share_confirm_yes"):
            if pending_record is not None:
                ok, message = create_share(user["id"], pending_record)
            elif pending_upload is not None:
                ok, message = create_uploaded_share(
                    user["id"],
                    pending_upload.get("kind", ""),
                    pending_upload.get("title", ""),
                    pending_upload.get("content", ""),
                    pending_upload.get("filename", ""),
                    pending_upload.get("data", b""),
                    pending_upload.get("tags", ""),
                )
            else:
                ok, message = create_video_share(
                    user["id"],
                    pending_video.get("title", ""),
                    pending_video.get("description", ""),
                    pending_video.get("filename", ""),
                    pending_video.get("data", b""),
                )
            st.session_state.pop("pending_share_record", None)
            st.session_state.pop("pending_video_share", None)
            st.session_state.pop("pending_upload_share", None)
            if ok and pending_record is None and pending_upload is None and pending_video is not None:
                st.session_state.video_upload_version = (
                    st.session_state.get("video_upload_version", 0) + 1
                )
            if ok and pending_upload is not None:
                st.session_state.share_upload_version = (
                    st.session_state.get("share_upload_version", 0) + 1
                )
            st.session_state.flash = ("success" if ok else "warning", message)
            st.rerun()
        if col_no.button("取消", key="share_confirm_no"):
            st.session_state.pop("pending_share_record", None)
            st.session_state.pop("pending_video_share", None)
            st.session_state.pop("pending_upload_share", None)
            st.session_state.flash = ("info", SHARE_UNAVAILABLE_TEXT)
            st.rerun()


def show_share_upload_form(user):
    """画出统一的分享上传表单，提交后先进入待确认状态，不直接写库。"""
    version = st.session_state.get("share_upload_version", 0)
    with st.form(f"share_upload_form_{version}", enter_to_submit=False):
        kind_label = st.selectbox(
            "分享类型",
            ["文本", "图片", "文件", "视频"],
            key=f"share_upload_kind_{version}",
        )
        title = st.text_input(
            "标题（必填，≤60 字）", key=f"share_upload_title_{version}"
        )
        content = st.text_area(
            "正文（文本必填；图片 / 文件 / 视频可填说明）",
            key=f"share_upload_content_{version}",
            height=110,
        )
        tags = st.text_input("标签（可选，用逗号分隔）", key=f"share_upload_tags_{version}")
        upload = st.file_uploader(
            "选择图片 / 文件 / 视频（文本分享不用选）",
            key=f"share_upload_file_{version}",
            help="图片 ≤10MB：png/jpg/jpeg/gif/webp/bmp；文件任意类型 ≤50MB；视频 mp4/webm ≤100MB。",
        )
        clicked = st.form_submit_button("分享")
    if not clicked:
        return
    kind = {"文本": "text", "图片": "image", "文件": "file", "视频": "video"}[kind_label]
    problem = validate_share_upload(kind, title, content, upload)
    if problem:
        st.warning(problem)
        return
    tags_text = ", ".join(split_list(tags))
    blocked = contains_blocked(" ".join((title.strip(), (content or "").strip(), tags_text)))
    if blocked:
        st.warning(f"内容包含不当关键词「{blocked}」，不能发布。")
        return
    st.session_state.pending_upload_share = {
        "kind": kind,
        "title": title.strip(),
        "content": (content or "").strip(),
        "tags": tags_text,
        "filename": upload.name if upload is not None else "",
        "data": upload.getvalue() if upload is not None else b"",
    }
    st.rerun()


def show_video_upload_form(user):
    """画出视频上传表单，提交后先进入上传确认框，不直接写分享表。"""
    version = st.session_state.get("video_upload_version", 0)
    with st.form(f"video_upload_form_{version}", enter_to_submit=False):
        video_title = st.text_input("视频标题", key=f"video_title_{version}")
        video_desc = st.text_area("视频简介（可选）", key=f"video_desc_{version}", height=60)
        video_upload = st.file_uploader(
            "上传视频（mp4 / webm，≤100MB）",
            type=["mp4", "webm"],
            key=f"video_upload_{version}",
        )
        video_clicked = st.form_submit_button("上传视频")
    if video_clicked:
        if not video_title.strip():
            st.warning("请填写视频标题。")
        else:
            problem = validate_video_upload(video_upload)
            if problem:
                st.warning(problem)
            else:
                blocked = contains_blocked(video_title + " " + video_desc)
                if blocked:
                    st.warning(f"内容包含不当关键词「{blocked}」，不能发布。")
                else:
                    st.session_state.pending_video_share = {
                        "title": video_title.strip(),
                        "description": (video_desc or "").strip(),
                        "filename": video_upload.name,
                        "data": video_upload.getvalue(),
                    }
                    st.rerun()


def issue_float_token(user_id):
    """生成只用于极简悬浮速记页的短时令牌，返回原始令牌。"""
    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    now_ts = time.time()
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute("DELETE FROM float_tokens WHERE expires_at <= ?", (now_ts,))
        conn.execute(
            "INSERT INTO float_tokens (token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
            (token_hash, int(user_id), now_ts + 6 * 60 * 60, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )
        conn.commit()
    return raw_token


def resolve_float_token(raw_token):
    """校验悬浮窗令牌并返回对应账号；无效或过期返回 None。"""
    token = str(raw_token or "").strip()
    if not token or len(token) > 200:
        return None
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT user_id, expires_at FROM float_tokens WHERE token_hash = ?", (digest,)).fetchone()
    if row is None or float(row["expires_at"]) <= time.time():
        return None
    return get_user(row["user_id"])


def request_user_agent():
    """读取本次请求的 User-Agent；拿不到时返回空字符串。"""
    try:
        headers = st.context.headers
        return str(headers.get("User-Agent") or headers.get("user-agent") or "")
    except Exception:
        return ""


def is_mobile_client():
    """根据本次请求的 User-Agent 粗略判断手机浏览器；拿不到 UA 时不当作手机。"""
    return bool(re.search(r"Android|iPhone|iPad|iPod|Mobile|IEMobile|Windows Phone", request_user_agent(), re.IGNORECASE))


def is_wechat_client():
    """判断是否在微信内置浏览器里打开。"""
    return "micromessenger" in request_user_agent().lower()


def show_wechat_apk_notice():
    """微信内置浏览器会拦截 APK 下载：提示改用系统浏览器并给下载说明页。"""
    if not is_wechat_client():
        return
    st.warning("你在微信里打开：微信会拦截 APK 下载，点按钮可能没有反应。请点右上角「···」→「在浏览器打开」，再点下载。")
    st.link_button("打开安卓 APK 下载说明页（可复制链接）", APK_DOWNLOAD_PAGE_URL, use_container_width=True)


def show_float_pip_button(user_id):
    """画出画中画悬浮窗入口：顶层启动页 + 短时令牌极简速记页。"""
    base_url = (current_cloud_url() or "https://shizhi-cloud.streamlit.app").rstrip("/")
    token = issue_float_token(user_id)
    cloud_static_prefix = "/~/+" if (urlparse(base_url).hostname or "").endswith(".streamlit.app") else ""
    launcher_url = (
        base_url + cloud_static_prefix + "/app/static/float-pip.html?server="
        + quote(base_url, safe="") + "&token=" + quote(token, safe="")
    )
    st.link_button("🪟 打开画中画悬浮窗", launcher_url, use_container_width=True)
    st.caption("点击会打开一个置顶小窗启动页（新标签）；在启动页点「开启画中画」就会弹出桌面置顶小窗。不要关闭启动页（关闭会同时关掉小窗）；小窗里无需重新登录。不支持画中画的浏览器请用下方页内速记。")


def _inbox_title(content, fallback):
    """为不分类速记生成短标题：取首行，空则用带时间的默认名。"""
    line = next((part.strip() for part in (content or "").splitlines() if part.strip()), "")
    if line:
        return line[:60]
    return fallback + " " + datetime.now().strftime("%m-%d %H:%M")


def _inbox_upload_type(upload):
    """根据上传的 MIME/扩展名判断记录类型。"""
    mime = (getattr(upload, "type", "") or "").lower()
    suffix = Path(getattr(upload, "name", "") or "").suffix.lower()
    if mime.startswith("image/"):
        return "image"
    if mime.startswith("video/") or suffix in (".mp4", ".webm"):
        return "video"
    return "file"


def _store_inbox_upload(user_id, upload, caption=""):
    """把上传附件保存到待分类并返回错误（成功为空字符串）。"""
    if upload is None:
        return "没有选择文件。"
    name = Path(getattr(upload, "name", "") or "附件").name or "附件"
    record_type = _inbox_upload_type(upload)
    data = upload.getvalue()
    if not data:
        return f"「{name}」是空文件，未保存。"
    if len(data) > 100 * 1024 * 1024:
        return f"「{name}」超过 100MB，未保存。"
    if record_type == "video":
        problem = validate_video_upload(upload)
        if problem:
            return f"「{name}」：{problem}"
        content = copy_video_upload(upload)
    else:
        content, _ = copy_upload(upload)
    add_record(user_id, record_type, content, name[:100], [], (caption or "")[:500], inbox=True)
    return ""


def show_float_capture_form(user_id, prefix):
    """悬浮速记快速存放：文本和任意附件都直接进待分类，不自动分类。"""
    st.caption("快速存放：文本、图片、视频或任意文件都直接进「我的资料 → 待分类」，不自动贴标签。")
    notice_key = f"float_capture_notice_{prefix}"
    notice = st.session_state.pop(notice_key, None)
    if notice:
        st.success(notice)
    version = st.session_state.get(f"float_capture_version_{prefix}", 0)
    note = st.text_area("文本 / 说明", key=f"float_text_{prefix}", height=130, placeholder="想到什么，随手写在这里；也可留空只上传文件。")
    uploads = st.file_uploader(
        "可选：图片、视频或任意文件（可多选，每个≤100MB）",
        accept_multiple_files=True,
        key=f"float_files_{prefix}_{version}",
    )
    if st.button("存进待分类", key=f"float_save_{prefix}", use_container_width=True):
        content = (note or "").strip()
        uploads = uploads or []
        if not content and not uploads:
            st.warning("请先写点文字，或至少选择一个文件。")
            return
        saved = 0
        errors = []
        if content:
            add_record(user_id, "text", content, _inbox_title(content, "速记"), [], "", inbox=True)
            saved += 1
        for upload in uploads:
            error = _store_inbox_upload(user_id, upload, content)
            if error:
                errors.append(error)
            else:
                saved += 1
        for error in errors[:6]:
            st.warning(error)
        if saved:
            st.session_state[notice_key] = f"已保存 {saved} 条到「我的资料 → 待分类」。"
            st.session_state[f"float_capture_version_{prefix}"] = version + 1
            st.session_state.pop(f"float_text_{prefix}", None)
            st.rerun()


def get_screen_draft(user_id):
    """读取该用户在云版保存的全屏识别未保存草稿。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        row = conn.execute(
            "SELECT content FROM screen_ocr_drafts WHERE user_id = ?", (user_id,)
        ).fetchone()
    return row[0] if row else ""


def save_screen_draft(user_id, content):
    """保存/更新该用户的全屏识别草稿（不新建资料）。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute(
            "INSERT INTO screen_ocr_drafts (user_id, content, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET content = excluded.content, updated_at = excluded.updated_at",
            (user_id, content, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )
        conn.commit()


def clear_screen_draft(user_id):
    """丢弃当前用户的全屏识别草稿。"""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute("DELETE FROM screen_ocr_drafts WHERE user_id = ?", (user_id,))
        conn.commit()


def merge_ocr_lines(existing, incoming):
    """把新识别的行去重追加到草稿，返回（合并后文本、新增行数）。"""
    lines = [line.strip() for line in (existing or "").splitlines() if line.strip()]
    seen = set(lines)
    added = 0
    for line in (incoming or "").splitlines():
        line = re.sub(r"\s+", " ", line).strip()
        if len(line) < 2 or len(line) > 300 or line in seen:
            continue
        seen.add(line)
        lines.append(line)
        added += 1
    return "\n".join(lines), added


def show_screen_ocr_panel(user):
    """在 PiP 中开启全屏屏幕 OCR：识别只进草稿，确认后才保存到待分类。"""
    user_id = user["id"]
    st.caption("全屏识别：授权共享整个屏幕后自动提取屏幕上的文字。识别结果只写成草稿，点「确认保存到待分类」前不会进入我的资料。")
    st.warning("请只在你有权摘录的屏幕内容上使用；聊天、密码、验证码、支付等私密画面请先暂停或结束。")
    notice = st.session_state.pop("screen_ocr_notice", None)
    if notice:
        st.success(notice)
    active = bool(st.session_state.get("screen_capture_active", False))
    event = screen_ocr_component(
        key="screen_ocr_component",
        args={"ack_seq": st.session_state.get("screen_ocr_ack_seq", 0)},
        default=None,
    )
    last_event = st.session_state.get("screen_ocr_last_event", "")
    if isinstance(event, dict):
        kind = str(event.get("type") or "")
        seq = int(event.get("seq") or 0) if str(event.get("seq") or "0").isdigit() else 0
        event_id = kind + ":" + str(seq)
        if event_id != last_event:
            st.session_state.screen_ocr_last_event = event_id
            if kind == "started":
                st.session_state.screen_capture_active = True
                st.session_state.screen_ocr_feed = []
                st.session_state.screen_ocr_last_at = ""
                st.rerun()
            elif kind == "stop":
                st.session_state.screen_capture_active = False
                st.rerun()
            elif kind == "frame":
                st.session_state.screen_capture_active = True
                st.session_state.screen_ocr_ack_seq = seq
                image = str(event.get("image") or "")
                if image.startswith("data:image/"):
                    try:
                        raw = base64.b64decode(image.split(",", 1)[1])
                        recognized, error = recognize_image(raw)
                        if error:
                            st.session_state.screen_ocr_error = error
                        else:
                            old_draft = get_screen_draft(user_id)
                            old_lines = set(old_draft.splitlines())
                            merged, added = merge_ocr_lines(old_draft, recognized)
                            if added:
                                save_screen_draft(user_id, merged)
                                st.session_state["screen_ocr_text"] = merged
                            new_lines = [line for line in merged.splitlines() if line not in old_lines]
                            seen_at = datetime.now().strftime("%H:%M:%S")
                            feed = list(st.session_state.get("screen_ocr_feed", []))
                            feed.insert(0, {"time": seen_at, "added": added, "lines": new_lines[:40]})
                            st.session_state.screen_ocr_feed = feed[:8]
                            st.session_state.screen_ocr_last_at = seen_at
                            st.session_state.screen_ocr_added = added
                    except Exception as exc:
                        st.session_state.screen_ocr_error = "屏幕帧处理失败：" + _ocr_error_detail(exc)
                st.rerun()
    active = bool(st.session_state.get("screen_capture_active", False))
    if st.session_state.get("screen_ocr_error"):
        st.error(st.session_state.pop("screen_ocr_error"))
    draft = get_screen_draft(user_id)
    if not active and "screen_ocr_text" not in st.session_state and draft:
        st.session_state["screen_ocr_text"] = draft
    feed = list(st.session_state.get("screen_ocr_feed", []))
    last_at = st.session_state.get("screen_ocr_last_at", "")
    if active:
        st.info("正在全屏识别 · 上次识别时间：" + (last_at or "等待第一帧") + " · 每约 3.5 秒自动读一帧。请用上方「■ 结束识别」查看草稿。")
    if feed:
        st.markdown("**🕒 实时识别记录（最新在上）**")
        for item in feed[:5]:
            lines = item.get("lines") or []
            with st.container(border=True):
                if lines:
                    st.caption("🕒 " + item["time"] + " · 新增 " + str(item["added"]) + " 行")
                    shown = "\n".join(lines[:18])
                    st.write(shown + ("\n… 还有更多，见下方草稿" if len(lines) > 18 else ""))
                else:
                    st.caption("🕒 " + item["time"] + " · 已抓帧，没有发现新的文字")
    elif active:
        st.caption("正在等待第一帧文字识别结果…")
    if active:
        st.caption("草稿累计约 " + str(len(draft)) + " 字；结束识别后可修改再确认保存。")
    if draft or "screen_ocr_text" in st.session_state:
        st.subheader("🔎 全屏识别草稿（未保存）")
        text = st.text_area("识别内容（结束识别后可修改）", key="screen_ocr_text", height=280, disabled=active)
        if not active:
            if st.session_state.get("screen_ocr_text") != draft:
                save_screen_draft(user_id, st.session_state.get("screen_ocr_text", ""))
            col_save, col_drop = st.columns(2)
            if col_save.button("✅ 确认保存到待分类", key="screen_ocr_save", disabled=not (text or "").strip()):
                content = (text or "").strip()
                if content:
                    add_record(user_id, "text", content, _inbox_title(content, "全屏识别"), [], "", inbox=True)
                    clear_screen_draft(user_id)
                    st.session_state.pop("screen_ocr_text", None)
                    st.session_state.pop("screen_capture_active", None)
                    st.session_state.pop("screen_ocr_feed", None)
                    st.session_state.pop("screen_ocr_last_at", None)
                    st.session_state.screen_ocr_notice = "已保存到「我的资料 → 待分类」。"
                    st.rerun()
            if col_drop.button("🗑 丢弃草稿", key="screen_ocr_discard"):
                clear_screen_draft(user_id)
                st.session_state.pop("screen_ocr_text", None)
                st.session_state.pop("screen_capture_active", None)
                st.session_state.pop("screen_ocr_feed", None)
                st.session_state.pop("screen_ocr_last_at", None)
                st.session_state.screen_ocr_notice = "已丢弃全屏识别草稿。"
                st.rerun()
    st.caption("仅桌面 Edge / Chrome 支持屏幕共享；受系统保护的窗口可能黑屏。默认不保存屏幕截图或录屏，只保存识别文字。")


def show_token_float_page(user):
    """画出带短时令牌的悬浮速记页：快速存放进待分类，以及全屏识别草稿。"""
    st.title("🪟 拾知 · 悬浮速记")
    st.caption(f"已通过悬浮窗短时令牌进入账号「{user['username']}」；此页不能进入云版其它页面。")
    tab_quick, tab_screen = st.tabs(["📥 快速存放", "🔎 全屏识别"])
    with tab_quick:
        show_float_capture_form(user["id"], "token")
    with tab_screen:
        show_screen_ocr_panel(user)
    raw_token = st.query_params.get("token", "")
    if isinstance(raw_token, list):
        raw_token = raw_token[0] if raw_token else ""
    if raw_token:
        normal_url = (current_cloud_url() or "https://shizhi-cloud.streamlit.app").rstrip("/") + "/?float=1&token=" + quote(str(raw_token), safe="")
        st.caption("小窗里点 Upload 若没有弹出文件选择器，可点下方在普通标签页打开同一个速记页（仍是同一账号）。")
        st.link_button("📎 在普通标签页打开上传", normal_url, use_container_width=True)
    st.caption("关掉此窗口即可关闭悬浮速记。令牌约 6 小时有效，过期后请回云版重新打开画中画。")


def show_quick_float_form(prefix):
    """同会话悬浮速记表单：也直接写入当前登录账号的待分类。"""
    st.caption("同会话悬浮速记：直接写进当前登录账号的「待分类」，不换网址、不重新登录、不需要 API Key。")
    show_float_capture_form(st.session_state.get("user_id"), prefix)


def show_ocr_panel(user):
    """功能运行页里的统一图片转文字面板：识别后可校对，再保存为资料。"""
    user_id = user["id"]
    st.caption("上传一张清晰截图，由服务器本地 RapidOCR 提取文字（不调用外部 AI）。识别后可修改，再保存进资料库。")
    version = st.session_state.get("ocr_page_version", 0)
    image = st.file_uploader(
        "上传图片（png / jpg / jpeg / webp，≤5MB）",
        type=["png", "jpg", "jpeg", "webp"],
        key=f"ocr_page_upload_{version}",
    )
    if image is not None:
        st.image(image.getvalue(), caption="待识别图片", width=360)
    clicked = st.button("识别图片文字", key=f"ocr_page_click_{version}", type="primary", use_container_width=True)
    if clicked:
        problem = validate_ocr_upload(image)
        if problem:
            st.warning(problem)
        else:
            recognized, error = recognize_image(image.getvalue())
            if error:
                st.error("OCR 暂不可用：" + error)
                st.caption("如果是部署环境问题，请到「设置 → 部署与配置自检」查看 OCR 条目；无需自己 pip install。")
            elif not recognized.strip():
                st.warning("没有识别出文字，请换一张更清晰、文字更大的图片。")
            else:
                st.session_state["ocr_page_text"] = recognized
                st.success("识别完成，请在下面核对文字并修改。")
    if "ocr_page_text" in st.session_state:
        content = st.text_area("识别出的文字（可修改）", key="ocr_page_text", height=260)
        if st.button("自动整理并保存", key=f"ocr_page_save_{version}", use_container_width=True):
            content = (content or "").strip()
            if not content:
                st.warning("识别文字不能为空。")
            elif image is None:
                st.warning("请保留/重新上传原图后再保存，才能保留 OCR 原图。")
            else:
                problem = validate_ocr_upload(image)
                if problem:
                    st.warning(problem)
                else:
                    source_image, _ = copy_upload(image)
                    result = organize(content, user_id)
                    add_record(user_id, "text", content, result["title"], result["tags"], result["summary"], source_image)
                    st.session_state.ocr_page_version = version + 1
                    st.session_state.pop("ocr_page_text", None)
                    st.session_state.flash = ("success", "已把识别文字存进资料库：" + result["title"])
                    st.rerun()
    st.caption("小贴士：这里只保留一个图片转文字入口；如需连续识别，可使用悬浮窗的「全屏识别」草稿。")


def show_tools(user):
    """画出「功能运行」页：悬浮窗、图片转文字、翻译和链接总结。"""
    user_id = user["id"]
    st.title("🧰 功能运行")
    st.caption("常用工具的集中入口。每个工具下面写了作用；AI 工具都走「设置」里当前选中的 API 渠道。")
    st.subheader("1. 🪟 悬浮窗")
    if is_mobile_client():
        st.caption("手机浏览器不支持电脑那种置顶画中画小窗；下面是手机上实际能用的两种方式。")
        st.markdown("#### 📱 手机速记（页面内）")
        st.caption("不置顶：切到别的 App 时看不到；保存后直接进「我的资料 → 待分类」。")
        show_quick_float_form("tools_mobile")
        st.caption("要真正悬浮在其他 App 上方：用【拾知 · 云版 APK】，打开后页面右下角有「🪟 原生悬浮窗」；首次需允许「显示在其他应用上层」和通知。原生悬浮记录保存在 App 本地，不同步云版待分类。")
        if is_wechat_client():
            show_wechat_apk_notice()
        else:
            st.link_button("下载云版 APK（原生悬浮窗，约 13MB）", APK_CLOUD_URL, use_container_width=True)
    else:
        st.caption("桌面 Edge/Chrome 点下面按钮可打开真正的置顶画中画小窗；不需要重新登录、不下载程序。")
        show_float_pip_button(user_id)
        with st.popover("备用：页面内速记窗", use_container_width=True):
            show_quick_float_form("tools")
        st.caption("手机安卓 App 内另有原生悬浮窗（可显示在其他应用上层）；权限由系统设置授予。")
    st.divider()
    st.subheader("2. 🖼️ 图片转文字")
    show_ocr_panel(user)
    st.divider()

    st.subheader("3. 🌐 翻译")
    st.caption("把一段文字翻译成目标语言；使用当前 API 渠道，译文可修改并保存成资料。")
    translate_input = st.text_area("要翻译的文字", key="tools_translate_input")
    source_col, target_col = st.columns(2)
    translate_source = source_col.selectbox("源语言", TRANSLATE_SOURCE_OPTIONS, key="tools_translate_source_select")
    translate_target_choice = target_col.selectbox("目标语言", TRANSLATE_LANGUAGE_OPTIONS, key="tools_translate_target_select")
    custom_target = ""
    if translate_target_choice == "其他语言（手动填写）":
        custom_target = st.text_input("请输入目标语言", key="tools_translate_custom_target").strip()
    translate_target = custom_target if translate_target_choice == "其他语言（手动填写）" else translate_target_choice
    st.caption("翻译使用当前 API 渠道；可指定源语言或自动检测，目标语言不再仅限中文。")
    if st.button("翻译", key="tools_translate_button"):
        content = translate_input.strip()
        if not content:
            st.warning("请先输入需要翻译的文字。")
        elif not translate_target:
            st.warning("请填写目标语言。")
        else:
            result, error = translate_text(content, translate_target, user_id, translate_source)
            if error:
                st.session_state.tools_translate_result = content
                st.session_state.tools_translate_notice = (
                    "warning",
                    f"翻译失败（{error}），已显示原文。",
                )
            else:
                st.session_state.tools_translate_result = result
                st.session_state.tools_translate_notice = (
                    "success",
                    f"翻译完成（{translate_source} → {translate_target}）。",
                )
    translate_notice = st.session_state.pop("tools_translate_notice", None)
    if translate_notice:
        getattr(st, translate_notice[0])(translate_notice[1])
    if "tools_translate_result" in st.session_state:
        st.text_area("翻译结果（可修改）", key="tools_translate_result")
        if st.button("存进资料库", key="tools_translate_save"):
            result = st.session_state.get("tools_translate_result", "").strip()
            if not result:
                st.warning("翻译结果为空，不能保存。")
            else:
                organized = organize(result, user_id)
                add_record(
                    user_id, "text", result,
                    organized["title"] or "翻译结果",
                    organized["tags"], organized["summary"],
                )
                st.session_state.flash = ("success", "翻译结果已存进资料库。")
                st.rerun()
    st.divider()

    st.subheader("4. 🔗 链接总结")
    st.caption(
        "粘贴公开网页链接，用 requests 取标题和正文，再走当前 API 渠道生成摘要与要点；"
        "只抓公开 HTML 页面，不模拟登录、不下载视频、不绕过付费，抓取超时 15 秒。"
    )
    link_input = st.text_input(
        "公开网页链接", key="tools_link_input", placeholder="https://example.com/article"
    )
    if st.button("抓取并总结", key="tools_link_button"):
        for stale_key in (
            "tools_link_title", "tools_link_summary", "tools_link_points",
            "tools_link_url", "tools_link_notice",
        ):
            st.session_state.pop(stale_key, None)
        page, error = fetch_public_page(link_input)
        if error:
            st.warning(error)
        else:
            result, ai_error = ai_summarize_link(
                user_id, page["url"], page["title"], page["text"]
            )
            if ai_error:
                result = local_link_summary(page["text"])
                st.session_state.tools_link_notice = (
                    "warning",
                    f"AI 总结失败（{ai_error}），已退回本地规则摘要。",
                )
            else:
                st.session_state.tools_link_notice = ("success", "链接总结完成，可修改后保存。")
            st.session_state.tools_link_title = page["title"]
            st.session_state.tools_link_summary = result["summary"]
            st.session_state.tools_link_points = "\n".join(result["points"])
            st.session_state.tools_link_url = page["url"]
    link_notice = st.session_state.pop("tools_link_notice", None)
    if link_notice:
        getattr(st, link_notice[0])(link_notice[1])
    if "tools_link_url" in st.session_state:
        st.text_input("网页标题（可修改）", key="tools_link_title")
        st.text_area("摘要（可修改）", key="tools_link_summary")
        st.text_area("要点（每行一条，可修改）", key="tools_link_points")
        link_url = st.session_state.get("tools_link_url", "")
        st.caption(f"来源：{link_url}")
        if st.button("保存为一条资料", key="tools_link_save"):
            title = st.session_state.get("tools_link_title", "").strip() or "网页总结"
            summary = st.session_state.get("tools_link_summary", "").strip()
            points = [
                line.strip().lstrip("-• ").strip()
                for line in st.session_state.get("tools_link_points", "").splitlines()
                if line.strip()
            ]
            content = summary
            if points:
                content += "\n\n要点：\n" + "\n".join(f"- {point}" for point in points)
            if not content.strip():
                st.warning("摘要和要点都是空的，不能保存。")
            else:
                organized = organize(content, user_id)
                add_record(
                    user_id, "text", content, title, organized["tags"], summary,
                    source_url=link_url,
                )
                st.session_state.flash = ("success", "网页总结已存进资料库，来源链接已记录。")
                st.rerun()
    st.divider()


def show_settings(user):
    """画出设置页：管理多个 API 渠道，选择一个当前使用并测试连接。"""
    user_id = user["id"]
    st.title("⚙️ 设置")
    st.caption("全接口配置中心：头像、外观、部署与配置自检、模型与 API 渠道、意见反馈导出、设备版入口。")
    st.subheader("个人头像")
    st.markdown(
        f"{avatar_html(user_id, 72)} <span style='font-size:20px;font-weight:bold;'>"
        f"{html.escape(user['username'])}</span>",
        unsafe_allow_html=True,
    )
    avatar_version = st.session_state.get("avatar_version", 0)
    with st.form(f"avatar_form_{avatar_version}", enter_to_submit=False):
        avatar_upload = st.file_uploader(
            "上传头像（png / jpg，≤2MB）",
            type=["png", "jpg"],
            key=f"avatar_upload_{avatar_version}",
        )
        avatar_clicked = st.form_submit_button("保存头像")
    if avatar_clicked:
        ok, message = save_avatar(user_id, avatar_upload)
        if ok:
            st.session_state.avatar_version = avatar_version + 1
            st.session_state.flash = ("success", message)
            st.rerun()
        else:
            st.warning(message)
    st.caption("没有头像时显示用户名首字色块；头像图片保存在你部署服务器的数据目录（data/avatars）。")
    st.divider()
    st.subheader("🎨 外观")
    current_theme_key = user.get("theme") if user.get("theme") in THEME_LABELS else DEFAULT_THEME
    current_font_key = user.get("font_size") if user.get("font_size") in FONT_SIZE_LABELS else DEFAULT_FONT_SIZE
    theme_options = [THEME_LABELS[key] for key in THEME_LABELS]
    font_options = [FONT_SIZE_LABELS[key] for key in FONT_SIZE_LABELS]
    current_custom = parse_custom_theme(user.get("custom_theme"))
    with st.form("appearance_form"):
        theme_label = st.selectbox(
            "主题颜色", theme_options, index=list(THEME_LABELS).index(current_theme_key),
            key="appearance_theme",
        )
        font_label = st.selectbox(
            "字体大小", font_options, index=list(FONT_SIZE_LABELS).index(current_font_key),
            key="appearance_font_size",
        )
        st.caption(
            "选择「自定义」时可组合下面五色（其它预设会忽略这些 picker）："
            "背景、面板/卡片、主色、正文、辅助文字。边框、侧栏、输入框、悬停等由主色和底色自动推导。"
        )
        custom_columns = st.columns(3)
        custom_inputs = {}
        for index, color_key in enumerate(CUSTOM_THEME_KEYS):
            custom_inputs[color_key] = custom_columns[index % 3].color_picker(
                CUSTOM_THEME_LABEL_LIST[color_key],
                value=current_custom[color_key],
                key=f"appearance_custom_{color_key}",
            )
        appearance_saved = st.form_submit_button("保存外观")
    if appearance_saved:
        chosen_theme = THEME_LABEL_TO_KEY[theme_label]
        errors = validate_custom_theme(custom_inputs) if chosen_theme == "custom" else []
        if errors:
            st.warning("自定义配色不能保存：" + "；".join(errors))
        elif save_appearance(
            user_id,
            chosen_theme,
            FONT_SIZE_LABEL_TO_KEY[font_label],
            custom_inputs if chosen_theme == "custom" else None,
        ):
            st.session_state.flash = ("success", "外观已保存，刷新后仍按你的账号生效。")
            st.rerun()
        else:
            if not errors:
                st.warning("外观保存失败。")
    st.caption(
        "默认黑色主题 + 中号字；8 套预设与自定义配色、主题按账号存进服务器数据库，登录/刷新自动套用。"
        "自定义颜色保存前会检查关键文字对比度，至少 4.5:1 才能保存。"
    )
    st.divider()
    st.subheader("🧭 部署与配置自检")
    st.caption(
        "当前数据目录、数据库、AI 渠道、OCR/请求依赖和入口地址都在这里检查。"
        "自托管时按 README 填好 SHIZHI_DATA_DIR 等配置后，可点下方重新检查确认通过。"
    )
    checks = deployment_checks(user_id)
    for check_name, check_ok, check_detail in checks:
        st.markdown(f"{'✅' if check_ok else '⚠️'} **{check_name}**：{check_detail}")
    st.caption(
        f"当前云版地址：{current_cloud_url() or '由浏览器地址栏显示'} · "
        f"设备版网址：{DEVICE_EDITION_URL}"
    )
    if st.button("重新检查部署", key="rerun_deployment_checks"):
        st.rerun()
    st.caption("数据只来自 SHIZHI_DATA_DIR 数据目录（或托管平台的云端容器）；需要长期保存请用自托管 Docker 数据卷。")
    st.divider()
    with st.expander("🌐 云端服务器填写 / 切换", expanded=False):
        show_cloud_server_switch("settings")
    show_app_downloads("settings")
    st.divider()
    st.subheader("模型与 API")
    st.caption(
        "每个账号可以保存多个渠道；API Key 只保存在你部署服务器的数据库，输入框是密码框，"
        "不会显示明文、不写日志，也不导出到 Markdown。"
    )
    channels = list_channels(user_id)
    current = next((item for item in channels if item["is_current"]), None)
    if current is None:
        st.info("还没有当前 API 渠道，请在下面新增或设一个当前使用。")
    else:
        st.markdown(
            f"**当前使用：** {current['name']} · "
            f"{API_TYPE_LABELS.get(current['kind'], current['kind'])} · "
            f"`{current['base_url']}` · `{current['model']}`"
        )
        st.caption("API Key：" + ("已保存（不显示明文）" if current["has_key"] else "未填写"))
        if st.button("测试连接", key="test_current_channel"):
            channel = get_current_channel(user_id)
            reply, error = channel_chat(
                channel, [{"role": "user", "content": "你好"}], timeout=15, max_tokens=64
            )
            if error:
                st.error(f"连接失败：{error}")
            else:
                st.success(f"连接成功，模型回复：{reply[:200]}")

    with st.expander("➕ 新增渠道"):
        with st.form("add_channel_form", enter_to_submit=False):
            new_name = st.text_input("名称", key="new_channel_name")
            new_kind_label = st.selectbox(
                "类型", list(API_TYPE_LABELS.values()), key="new_channel_kind"
            )
            new_base_url = st.text_input(
                "API 地址（Base URL）", value=DEFAULT_CHANNEL_BASE_URL, key="new_channel_base_url"
            )
            new_model = st.text_input(
                "模型名", value=DEFAULT_CHANNEL_MODEL, key="new_channel_model"
            )
            new_api_key = st.text_input(
                "API Key",
                type="password",
                key="new_channel_key",
                help="只写入本机数据库用于请求，不会显示明文。",
            )
            add_clicked = st.form_submit_button("新增渠道", key="add_channel_submit")
        if add_clicked:
            try:
                add_channel(
                    user_id,
                    new_name,
                    API_LABEL_TO_TYPE[new_kind_label],
                    new_base_url,
                    new_model,
                    new_api_key,
                )
            except ValueError as exc:
                st.warning(str(exc))
            else:
                st.session_state.flash = ("success", f"已新增渠道「{new_name.strip()}」。")
                st.rerun()

    st.markdown("#### 已有渠道")
    if not channels:
        st.info("还没有渠道。")
    for channel in channels:
        kind_label = API_TYPE_LABELS.get(channel["kind"], channel["kind"])
        title = f"{channel['name']} {'（当前使用）' if channel['is_current'] else ''} · {kind_label}"
        with st.expander(title):
            st.caption("API Key：" + ("已保存（不显示明文）" if channel["has_key"] else "未填写"))
            channel_id = channel["id"]
            with st.form(f"edit_channel_form_{channel_id}", enter_to_submit=False):
                edit_name = st.text_input(
                    "名称", value=channel["name"], key=f"edit_channel_name_{channel_id}"
                )
                labels = list(API_TYPE_LABELS.values())
                edit_kind_label = st.selectbox(
                    "类型",
                    labels,
                    index=labels.index(kind_label) if kind_label in labels else 0,
                    key=f"edit_channel_kind_{channel_id}",
                )
                edit_base_url = st.text_input(
                    "API 地址（Base URL）",
                    value=channel["base_url"],
                    key=f"edit_channel_base_url_{channel_id}",
                )
                edit_model = st.text_input(
                    "模型名", value=channel["model"], key=f"edit_channel_model_{channel_id}"
                )
                edit_api_key = st.text_input(
                    "API Key（留空表示不修改）",
                    type="password",
                    value="",
                    key=f"edit_channel_key_{channel_id}",
                    help="这里永远是空的；已保存的 Key 不会显示。填新 Key 才会覆盖。",
                )
                save_channel = st.form_submit_button("保存修改", key=f"save_channel_{channel_id}")
            if save_channel:
                try:
                    update_channel(
                        user_id,
                        channel_id,
                        edit_name,
                        API_LABEL_TO_TYPE[edit_kind_label],
                        edit_base_url,
                        edit_model,
                        edit_api_key,
                    )
                except ValueError as exc:
                    st.warning(str(exc))
                else:
                    st.session_state.flash = ("success", "渠道修改已保存。")
                    st.rerun()
            col_use, col_delete, _ = st.columns([1, 1, 3])
            if channel["is_current"]:
                col_use.caption("当前正在使用")
            elif col_use.button("设为当前使用", key=f"use_channel_{channel_id}"):
                if set_current_channel(user_id, channel_id):
                    st.session_state.flash = ("success", f"当前渠道已切换为「{channel['name']}」。")
                else:
                    st.session_state.flash = ("warning", "切换失败，渠道不存在。")
                st.rerun()
            if col_delete.button("删除渠道", key=f"delete_channel_{channel_id}"):
                delete_channel(user_id, channel_id)
                st.session_state.flash = ("success", f"已删除渠道「{channel['name']}」。")
                st.rerun()
    st.divider()
    st.subheader("💬 意见反馈")
    my_feedback = list_feedback(user_id, is_admin=False)
    st.caption(f"你已提交 {len(my_feedback)} 条反馈；导出只包含本人的反馈和状态，不含联系方式。")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    st.download_button(
        "导出我的反馈",
        data=export_my_feedback_txt(user_id),
        file_name=f"我的反馈_{stamp}.txt",
        mime="text/plain",
        key="export_my_feedback",
    )
    st.divider()
    st.subheader("🌐 另一个版本：设备版")
    st.write("设备版是离线个人资料库，数据只保存在使用者自己的设备浏览器，不连接这台服务器。")
    st.link_button("打开拾知 · 设备版", DEVICE_EDITION_URL)
    st.markdown(f'<a href="{DEVICE_EDITION_URL}" target="_self">如果打不开新标签，点这里在同一页打开设备版</a>', unsafe_allow_html=True)
    st.caption(f"设备版网址：{DEVICE_EDITION_URL}")


def show_feedback(user):
    """画出意见反馈页：提交表单，普通用户看自己的状态，管理员可处理全部反馈。"""
    user_id = user["id"]
    is_admin = bool(user["is_admin"])
    st.title("💬 意见反馈")
    st.caption("反馈只保存在你部署服务器的数据库，不对外发送。登录后才能提交。")
    version = st.session_state.get("feedback_form_version", 0)
    with st.form(f"feedback_form_{version}", enter_to_submit=False):
        feedback_kind = st.selectbox(
            "类型",
            FEEDBACK_KINDS,
            index=None,
            placeholder="请选择反馈类型",
            key=f"feedback_kind_{version}",
        )
        feedback_title = st.text_input(
            f"标题（必填，≤{FEEDBACK_TITLE_MAX} 字）", key=f"feedback_title_{version}"
        )
        feedback_content = st.text_area(
            f"内容（必填，≤{FEEDBACK_CONTENT_MAX} 字）",
            key=f"feedback_content_{version}",
            height=140,
        )
        feedback_contact = st.text_input(
            "联系方式（选填）", key=f"feedback_contact_{version}"
        )
        feedback_anonymous = st.checkbox(
            "是否匿名（默认否；匿名后列表和详情不显示用户名）",
            value=False,
            key=f"feedback_anonymous_{version}",
        )
        feedback_submitted = st.form_submit_button("提交反馈")
    if feedback_submitted:
        ok, message = add_feedback(
            user_id,
            feedback_kind,
            feedback_title,
            feedback_content,
            feedback_contact,
            feedback_anonymous,
        )
        if ok:
            st.session_state.feedback_form_version = version + 1
            st.session_state.flash = ("success", message)
            st.rerun()
        st.warning(message)

    st.divider()
    items = list_feedback(user_id, is_admin=is_admin)
    st.subheader(f"{'全部反馈（管理员）' if is_admin else '我的反馈'}（{len(items)} 条）")
    if not items:
        st.info("还没有反馈。")
        return
    for item in items:
        with st.container(border=True):
            st.subheader(f"#{item['id']} · {item['title']}")
            if is_admin:
                display_name = "匿名用户" if item["anonymous"] else (item.get("username") or "未知用户")
                st.caption(
                    f"类型：{item['kind']} · 状态：{item['status']} · 提交人：{display_name}"
                    f" · 时间：{item['created_at']}"
                )
            else:
                st.caption(f"类型：{item['kind']} · 状态：{item['status']} · 时间：{item['created_at']}")
            st.write("内容：" + item["content"])
            if is_admin:
                st.caption("联系方式：" + (item["contact"] or "未填"))
                with st.form(f"feedback_admin_form_{item['id']}", enter_to_submit=False):
                    new_status = st.selectbox(
                        "处理状态",
                        FEEDBACK_STATUSES,
                        index=FEEDBACK_STATUSES.index(item["status"])
                        if item["status"] in FEEDBACK_STATUSES else 0,
                        key=f"feedback_admin_status_{item['id']}",
                    )
                    admin_note = st.text_area(
                        "管理员备注", value=item["admin_note"],
                        key=f"feedback_admin_note_{item['id']}",
                    )
                    feedback_saved = st.form_submit_button(
                        "保存处理", key=f"feedback_admin_save_{item['id']}"
                    )
                if feedback_saved:
                    if admin_update_feedback(user_id, item["id"], new_status, admin_note):
                        st.session_state.flash = (
                            "success", f"反馈 #{item['id']} 已更新为「{new_status}」。"
                        )
                        st.rerun()
                    st.warning("反馈更新失败。")
            elif item.get("admin_note"):
                st.caption("管理员备注：" + item["admin_note"])


def show_help():
    """画出页面内的使用说明。"""
    st.title("📖 使用说明")
    st.markdown(USAGE_TEXT)


def main():
    """画出应用入口：未登录只显示登录/注册，登录后按导航显示各页面。"""
    st.set_page_config(
        page_title="拾知",
        page_icon=str(APP_ICON) if APP_ICON.exists() else "📚",
    )
    problem = data_dir_problem()
    if problem:
        st.title("⚙️ 需要配置数据目录")
        st.error(problem)
        st.caption("自托管云版不会把账号、资料或上传写到代码目录或运行电脑的当前位置，请按 README 设置 SHIZHI_DATA_DIR 或使用 Docker Compose。")
        return
    init_db()
    gateway_nonce = st.query_params.get("gateway", "")
    if isinstance(gateway_nonce, list):
        gateway_nonce = gateway_nonce[0] if gateway_nonce else ""
    gateway_nonce = str(gateway_nonce or "").strip()
    if gateway_nonce:
        announce_cloud_gateway_ready(gateway_nonce)
    raw_float = st.query_params.get("float", "")
    if isinstance(raw_float, list):
        raw_float = raw_float[0] if raw_float else ""
    if str(raw_float).strip().lower() in ("1", "true", "yes"):
        raw_token = st.query_params.get("token", "")
        if isinstance(raw_token, list):
            raw_token = raw_token[0] if raw_token else ""
        float_user = resolve_float_token(raw_token)
        if float_user is None:
            st.error("悬浮窗链接已过期或无效，请回到云版重新打开画中画悬浮窗。")
            st.caption("这个地址只用于极简悬浮速记，不提供云版登录。")
        else:
            apply_appearance(float_user)
            show_token_float_page(float_user)
        return
    if st.session_state.get("do_logout"):
        revoke_remember_token(st.session_state.get("remember_token_raw") or read_remember_cookie())
        for key in list(st.session_state.keys()):
            st.session_state.pop(key)
        st.session_state["remember_cookie_clear"] = True
        st.rerun()
    pending_remember_clear = st.session_state.pop("remember_cookie_clear", False)
    pending_remember_set = st.session_state.pop("remember_cookie_set", "")
    if pending_remember_clear:
        write_remember_cookie("")
    elif pending_remember_set:
        write_remember_cookie(pending_remember_set)
    remember_param = st.query_params.get("remember", "")
    if isinstance(remember_param, list):
        remember_param = remember_param[0] if remember_param else ""
    remember_param = str(remember_param or "").strip()
    user = get_user(st.session_state.get("user_id"))
    if user is None:
        remembered_raw = remember_param or read_remember_cookie()
        remembered_user = resolve_remember_token(remembered_raw)
        if remembered_user is not None:
            user = remembered_user
            st.session_state.user_id = user["id"]
            st.session_state.username = user["username"]
            st.session_state.flash = f"欢迎回来，{user['username']}！已自动登录。"
            st.session_state.remember_token_raw = remembered_raw
            if remember_param:
                st.query_params.pop("remember", None)
        else:
            if remembered_raw:
                st.session_state["remember_auth_failed"] = True
                if remember_param:
                    write_remember_cookie("")
            if remember_param:
                st.query_params.pop("remember", None)
            st.session_state.pop("user_id", None)
            st.session_state.pop("username", None)
            apply_appearance()
            if not remember_param:
                restore_event = remember_restore_component(key="remember_restore_component", default=None)
                if isinstance(restore_event, dict) and restore_event.get("token"):
                    restore_token = str(restore_event.get("token") or "").strip()
                    if restore_token and restore_token != st.session_state.get("remember_restore_last"):
                        st.session_state["remember_restore_last"] = restore_token
                        restored = resolve_remember_token(restore_token)
                        if restored is not None:
                            st.session_state.user_id = restored["id"]
                            st.session_state.username = restored["username"]
                            st.session_state.flash = f"欢迎回来，{restored['username']}！已自动登录。"
                            st.session_state.remember_token_raw = restore_token
                            st.rerun()
                        else:
                            st.session_state["remember_auth_failed"] = True
                            write_remember_cookie("")
            show_auth()
            return
    apply_appearance(user)
    page = show_sidebar(user)
    show_flash()
    show_share_confirmation(user)
    clear_key = st.session_state.pop("clear_comment_key", None)
    if clear_key:
        st.session_state.pop(clear_key, None)
    raw_share = st.query_params.get("share")
    if isinstance(raw_share, list):
        raw_share = raw_share[0] if raw_share else ""
    if raw_share:
        try:
            share_focus = int(str(raw_share))
        except (TypeError, ValueError):
            share_focus = 0
        if share_focus:
            show_share_zone(user, focus_id=share_focus)
            return
    if page == "我的资料":
        show_my_records(user)
    elif page == "分享区":
        show_share_zone(user)
    elif page == "个人主页":
        show_home(user)
    elif page == "思维导图":
        show_mindmap(user)
    elif page == "功能运行":
        show_tools(user)
    elif page == "设置":
        show_settings(user)
    elif page == "意见反馈":
        show_feedback(user)
    elif page == "使用说明":
        show_help()
    elif page == "管理" and user["is_admin"]:
        show_admin(user)


if __name__ == "__main__":
    main()
