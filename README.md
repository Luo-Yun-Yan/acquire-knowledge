# 拾知

拾知有两份正式版本，数据归使用者自己：

| 版本 | 适合谁 | 数据保存在哪里 | 入口 |
|---|---|---|---|
| **设备版（本地离线）** | 只想在自己的手机/电脑上记资料、不需要账号和分享 | 使用者自己的浏览器 IndexedDB / localStorage | <https://luo-yun-yan.github.io/acquire-knowledge/web/> |
| **自托管云版** | 想多设备访问、和多人分享互动，并且有自己的云服务器 | 使用者自己服务器上的 Docker 数据卷 `SHIZHI_DATA_DIR` | 由使用者自己部署，下面有步骤 |

两版**不自动同步**，数据不互通；它们互相有入口：设备版页脚有「了解自托管云版」，云版侧栏和设置的「打开拾知 · 设备版」会打开设备版网址。云版可设置环境变量 `SHIZHI_DEVICE_URL` 改自己的设备版地址。

## 数据归属承诺

- 本仓库只放代码、文档和静态资源，**没有数据库、上传文件、API Key 或用户资料**。
- **设备版**：不连接任何后端；业务数据只在当前设备浏览器。若在电脑浏览器打开，也是使用者自己的浏览器数据，与项目作者无关。可导出 JSON 自己备份/迁移。
- **自托管云版**：数据只写入使用者设置的 `SHIZHI_DATA_DIR` 数据卷；不依赖开发者电脑、不依赖任何固定的第三方云账号。作者不托管公共实例。
- 设备版没有分享区。**分享区只属于自托管云版**：分享记录在所有者的服务器 `SHIZHI_DATA_DIR/data.db`，上传附件在 `SHIZHI_DATA_DIR/data/share_uploads/`（历史头像、视频、资料副本分别在数据卷的 `data/avatars`、`data/videos`、`data/files`）。服务器/数据卷由部署者自己持有和备份。

## 设备版（本地离线 PWA）

地址：<https://luo-yun-yan.github.io/acquire-knowledge/web/> （GitHub Pages 只托管静态文件，不存用户数据）。

- 文本、图片、文件、视频资料；标题、正文/说明、标签、摘要；按标题/正文/标签搜索、按标签筛选；删除。
- 图片、文件、视频以 Blob 存 **当前浏览器 IndexedDB**；显示/下载用临时 `URL.createObjectURL`。
- **导出 JSON / 导入 JSON 备份**：导出包含四类型及附件 base64，换设备时导入即可恢复；清缓存、清站点数据、换浏览器都会丢，要自己备份。
- 可选 AI：设置里填 DeepSeek API Key 和模型名（默认 `deepseek-flash`），点「AI 整理」时直接从浏览器请求 `https://api.deepseek.com/chat/completions`，要求只返回 JSON `{title, summary, tags}`；没有 Key、失败或格式不对退回本地关键词规则。Key 存 `localStorage`，输入是密码框，保存后清空、不回显、不写入导出 JSON。不配置 Key 就完全离线。
- 可安装成 PWA：Chrome/Edge 浏览器菜单 →「安装应用」或「添加到主屏幕」；`manifest.webmanifest` + `sw.js` 缓存公开壳资源，网络优先、断网用缓存。页面页脚显示当前网址和自托管云版部署说明链接。**不提供假的 APK 下载**；如果以后要做安卓安装包，只是用 Capacitor 包同一个设备版页面，不另建数据源。
- 没有账号、多人分享、评论点赞等云端功能；其中每份数据只属于当前设备。

### 设备版主题

- 8 套预设：**黑、白、蓝、绿、红、橙、黄、紫**；默认黑色。
- 设置里可选「自定义」，独立选 **背景、面板/卡片、主色、正文、辅助文字** 5 色；边框、侧栏、输入、按钮、主色上文字自动推导。
- 保存前用 WCAG 对比度检查；关键文字对比度不足 4.5:1 会提示并拒绝保存，可改色或换回预设。主题/字号存当前浏览器 `localStorage`；字体大小小/中/大。

### 设备版链接

- 设备版页脚 → 「了解自托管云版」→ 本仓库 README 的自托管部署步骤。
- 设备版自身不调用拾知服务器；AI 整理只有使用者主动点击且填了 Key 才访问 DeepSeek；其余不上传。

## 自托管云版（部署到自己的云服务器）

适合有自己的云服务器/云主机的使用者；所有数据只在它自己的服务器数据卷里，不需要交给作者。

### 环境要求

- 一台自己管理的 Linux 云服务器（可安装 Docker 与 Docker Compose v2；公网使用建议绑定域名并配置 HTTPS）。
- 或者手动 Python 3.12 环境（见下）。本项目 `requirements.txt`：`streamlit==1.68.0`、`requests==2.34.2`、`rapidocr_onnxruntime==1.2.3`。

### Docker Compose 一键启动（推荐）

```bash
git clone https://github.com/Luo-Yun-Yan/acquire-knowledge.git
cd acquire-knowledge
docker compose up -d --build
```

- 打开 `http://<你的服务器IP>:8501`。**首次启动当天数据库没有用户**，页面会显示「创建管理员」：设置管理员用户名与密码（至少 8 位且同时含字母和数字），创建后用该账号登录；之后别人可在「注册」页注册普通用户。
- **没有默认管理员密码**，不要使用弱密码。管理员负责处理反馈等。
- 数据位置：Compose 里的 named volume `shizhi-data` 挂到容器 `/var/lib/shizhi`；代码、镜像、仓库都不是数据目录。
- 查看状态：`docker compose ps`；更新：`git pull && docker compose up -d --build`（保留 named volume 数据，除非你手动删卷）。
- 备份：请备份 Docker 的 `shizhi-data` 卷（或把卷挂到自己的备份工具）；恢复前建议停服务。卷和数据属于部署者。
- 公网 HTTPS 建议在云服务器前加 Caddy / Nginx 反向代理（只暴露 443，8501 只给本机或内网/安全组限制）；不要把 8501 直接暴露在公网明文。应用监听 `0.0.0.0:8501` 供容器端口映射。
- 可选设置 `SHIZHI_DEVICE_URL`（compose 环境变量或 shell 环境）指定设备版地址；默认 `https://luo-yun-yan.github.io/acquire-knowledge/web/`，可在你的 Compose `.env` 里改。

### 手动运行（自备 Python 环境）

```bash
python3.12 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
mkdir -p /srv/shizhi-data
SHIZHI_DATA_DIR=/srv/shizhi-data streamlit run app.py --server.address 0.0.0.0 --server.port 8501
```

- `SHIZHI_DATA_DIR` **必填**，而且不能位于代码目录内或它的子目录：否则应用会在启动页显示配置错误并拒绝初始化。这样确保不会把账号、数据库或上传写回代码 checkout。
- 手动部署请给 `/srv/shizhi-data` 持久化存储并自行备份；它属于部署者的服务器，不是作者电脑。
- `SHIZHI_DATA_DIR` 里生成：`data.db`、`data/files/`、`data/avatars/`、`data/videos/`、`data/share_uploads/`、`modules.json`（OCR 开关）。
- `.streamlit/config.toml` 只含服务器运行配置，无密钥；API Key 等敏感信息保存在部署者自己数据库的用户渠道里，不放出仓库。

### 云版功能概览

- 账号注册/登录/退出；管理员；多用户隔离；头像上传。
- 资料库：文本、图片、文件、视频（视频 mp4/webm ≤100MB 存 `data/videos/`），标签管理、规则整理、多 API 渠道 AI 整理（Key 只存服务器 DB，密码框不回显）、OCR（optional `rapidocr_onnxruntime`，模块开关）、翻译、链接总结、动态思维导图导出。
- 「设置 → 模型与 API」：每账号多个 DeepSeek / OpenAI 兼容渠道、新增/编辑/删除/设为当前/测试连接；无 Key 或失败回退规则/原文并提示。
- **分享区**：统一一份「📤 上传分享（文本 / 图片 / 文件 / 视频）」表单：标题必填 ≤60 字；文本必填正文；图片 png/jpg/jpeg/gif/webp/bmp ≤10MB；文件任意类型 ≤50MB；视频 mp4/webm ≤100MB；可填正文说明和标签。提交先显示确认框（确认前不写库/不落盘），确认后写 `shares.type/content/file_path`，上传附件保存在 `data/share_uploads/`。列表按类型用 `st.write` / `st.image` / `st.download_button` / `st.video`。
- 分享的作者可以隐藏/取消隐藏、取消分享；点赞、收藏、关注作者、评论、转发链接、浏览数、总热度/类热度/最新排序对四类型都生效。热度 = 浏览 + 点赞×2 + 收藏×3 + 评论×2；作者取消分享会清理评论、点赞、收藏和附件。
- 个人主页：发帖、图片、评论、关注、上传视频；管理员处理举报/反馈。意见反馈（含匿名/联系方式、管理员状态与备注、导出我的反馈）只保存在部署者服务器 DB。
- **颜色**：同设备版的 8 套预设 + 5 色自定义组合 + 对比度保护（存服务器 `users.theme` / `users.font_size` / `users.custom_theme`）；字体大小小/中/大。

### 云版与设备版的连接

- 云版登录后侧栏、设置页都有「打开拾知 · 设备版」链接，显示设备版网址；地址由 `SHIZHI_DEVICE_URL` 配置。
- 设备版页脚有自托管云版部署链接；两版共享同一套名称/颜色功能，但**不做数据自动同步**。
- 手机使用：设备版用手机浏览器打开 `/web/` 可安装到主屏幕；云版用手机打开自己服务器的 HTTPS 地址（配置反代后）可添加到主屏幕/用 PWA 安装能力。

## 不再提供的旧入口

- 不再有本机 Streamlit 版、Windows 局域网「手机访问.bat」、桌面置顶悬浮窗 exe、开发者托管的 Streamlit Cloud 实例。这些旧入口依赖作者电脑或作者云账号，与现在“数据只在用户自己设备/自己的服务器”的规则不符。
- 仓库不包含也不接受 `data.db`、`data/`、`.backup/`、`.tmp/`、`.venv/`、日志、exe、API Key/secret；`.gitignore` 已排除这些。运行数据只来自 `SHIZHI_DATA_DIR`，请勿传回仓库或开发者。
- 设备版与自托管云版都是开放源码，自托管安全（HTTPS、强密码、服务器补丁、备份、访问控制）由使用者自己负责。

## 文件入口

- `app.py`：自托管云版（Streamlit）。
- `Dockerfile`、`compose.yaml`、`.dockerignore`：自托管云版部署。
- `requirements.txt`：Python 依赖。
- `web/`：设备版本地离线 PWA：`index.html`、`style.css`、`app.js`、`manifest.webmanifest`、`sw.js`、`icon-192.png`、`icon-512.png`。
- `icon.png`、`icon.ico`：应用图标；`.streamlit/config.toml`：服务器配置。
