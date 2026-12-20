# 拾知

> **版权声明（All Rights Reserved）**：本仓库源码、文档、界面和图片是王智伟（GitHub：Luo-Yun-Yan）的作品，不是开源许可项目。未经书面许可，不得复制、传播、再发布或商用。比赛评审只在赛事规则范围内查看、运行和评审。详见 [LICENSE](LICENSE)、[COPYRIGHT.md](COPYRIGHT.md) 与 [版权维权指南.md](版权维权指南.md)。

拾知现在有云端版与设备版两份正式入口；云端版另有可长期保存的自托管部署方案：

> 📱 **手机打不开云版？** 先打开 [手机进云版入口](https://luo-yun-yan.github.io/acquire-knowledge/web/cloud-entry.html)：它先尝试加载云版，40 秒还没出来会自动显示帮助/设备版。也可看 [完整手机帮助](https://luo-yun-yan.github.io/acquire-knowledge/web/cloud-mobile-help.html)。

| 版本 | 适合谁 | 数据保存在哪里 | 入口 |
|---|---|---|---|
| **云端版（公开体验实例）** | 想马上体验完整功能：账号、多用户、分享互动、AI 渠道、外观等 | 云端平台容器 `/tmp/shizhi-data`（不在开发者电脑；平台重启/重部署可能重置） | **<https://shizhi-cloud.streamlit.app>** |
| **设备版（本地离线）** | 只想在自己的手机/电脑上记资料、不需要账号和分享 | 使用者自己的浏览器 IndexedDB / localStorage | <https://luo-yun-yan.github.io/acquire-knowledge/web/> |
| **自托管云版（长期保存）** | 想多设备访问、分享互动，并且数据长期存在自己的云服务器 | 使用者自己服务器上的 Docker 数据卷 `SHIZHI_DATA_DIR` | 由使用者自己部署，下面有步骤 |

两版**不自动同步**，数据不互通；它们互相有入口：设备版页脚直接打开云端版 `https://shizhi-cloud.streamlit.app`，云版侧栏和设置的「打开拾知 · 设备版」会打开设备版网址。云版可设置 `SHIZHI_DEVICE_URL` 改自己的设备版地址。

## 数据归属承诺

- 本仓库只放代码、文档和静态资源，**没有数据库、上传文件、API Key 或用户资料**。
- **设备版**：不连接任何后端；业务数据只在当前设备浏览器。若在电脑浏览器打开，也是使用者自己的浏览器数据，与项目作者无关。可导出 JSON 自己备份/迁移。
- **公开云端版**：运行在 Streamlit Community Cloud 的云端容器，`SHIZHI_DATA_DIR=/tmp/shizhi-data`，数据不在开发者电脑。**该临时卷不是长期数据库**：平台重启、重部署或长期不用可能重置；重要资料请及时导出或改用自托管，不要把它当唯一备份。
- **自托管云版**：数据只写入使用者自己的 `SHIZHI_DATA_DIR` 数据卷，不依赖开发者电脑。
- 设备版没有分享区。**分享区只属于云端版**：公开云版的分享记录在平台容器 `/tmp/shizhi-data/data.db`，附件在 `/tmp/shizhi-data/data/share_uploads/`；自托管版在对应 `SHIZHI_DATA_DIR` 的同样相对位置（头像、视频、资料副本在 `data/avatars`、`data/videos`、`data/files`）。

## 云端版（公开体验实例，完整原界面）

**https://shizhi-cloud.streamlit.app**

- 这是 Streamlit Community Cloud 上的公开实例，数据在平台云端容器，不在你的电脑，也不依赖开发者本机。首次进入空数据库时先创建管理员（没有默认管理员密码）；之后可注册普通用户。
- 完整原界面：登录/注册、我的资料（文本/图片/文件/视频）、标签、自动整理/AI 整理、分享区四类型上传与互动、个人主页、思维导图、图片转文字 OCR、翻译、链接总结、意见反馈、管理、使用说明。
- 「设置」现在是**全接口配置中心**：头像、外观（8 预设 + 自定义 5 色）、模型与 API（多渠道；输入 Base URL / 模型 / API Key，测试连接、设为当前、增删改）、**部署与配置自检**（数据目录来源、数据库、AI 渠道 Key 状态、OCR/requests 依赖、设备版链接、当前云版地址）、设备版入口与意见反馈导出。
- **公网体验实例数据可能重置**：数据目录是平台容器的 `/tmp/shizhi-data`。要长期保存，请用下面的自托管云版，或定期用资料导出的 Markdown/备份保存；重要资料不要只存在这一个实例。
- 需要长期/大量使用或自己的数据边界：使用自托管云版，把自己的 `SHIZHI_DATA_DIR` 指到自己的服务器持久卷。


## 下载 App：两个 APK

| 版本 | 下载 | 用途 |
|---|---|---|
| **设备版 APK（离线）** | <https://luo-yun-yan.github.io/acquire-knowledge/web/downloads/shizhi-device.apk> | Android，内置设备版页面，数据在手机本地 IndexedDB，不需要服务器或 API |
| **云版 APK（可填服务器）** | <https://luo-yun-yan.github.io/acquire-knowledge/web/downloads/shizhi-cloud.apk> | Android，首次启动显示「云端服务器地址」填写；默认公共云版，也可填自己的自托管地址 |

- 两个应用 ID 不同，可同时安装；**固定测试签名 v6.0.0**，安装时需允许安装未知应用，不是应用商店版。App 内当前版本按钮显示「更新设备版/更新云版」，另一版本显示「下载」；自动读取 `downloads/latest.json` 并在有新版本时弹出更新条，也可点「🔄 检查更新」。v1 若签名不一致需卸载旧版，再用手机浏览器装新包一次。校验文件：<https://luo-yun-yan.github.io/acquire-knowledge/web/downloads/SHA256SUMS.txt>。**微信内置浏览器会拦截 APK 下载**：下载区会提示点右上角「···」→「在浏览器打开」，也可用 [安卓 APK 下载说明页](https://luo-yun-yan.github.io/acquire-knowledge/web/android-download.html)（可复制链接）。
- 两份下载同时出现在**云版公开页面**（登录/首次页、设置、功能运行）和**设备版页面**的「安装 App」区。 当前 APK 已从约 46MB 精简到约 13MB：去掉手机用不到的 x86/x86_64 模拟器库，并压缩 native 库；arm64-v8a 与 armeabi-v7a 均保留。
- 设备版页面新增「云端服务器填写」（保存并测试连接、更新打开云端版链接）；云版登录/设置也有「云端服务器填写 / 切换」，云版 APK 启动页同样有该字段。
- 电脑端不再下载 exe/bat（会被 Smart App Control 拦）：云版悬浮窗改为 Document Picture-in-Picture 置顶小窗（仅电脑 Edge/Chrome），含快速存放和全屏识别草稿，短时令牌免重新登录；手机浏览器不支持，手机请用「手机速记（页面内）」或安卓云版 APK 原生悬浮窗。

云版「功能运行」有「1. 🪟 悬浮窗」置顶 PiP 小窗（快速存放文本/图片/文件/视频 + 全屏识别草稿）；Android APK 内是 Java 原生 `SYSTEM_ALERT_WINDOW` 悬浮窗（Android 14 `specialUse` 前台服务），不需 Python，并带应用内「悬浮笔记」列表。电脑端不再提供被系统阻止的 Windows 下载脚本。「我的资料」支持待分类区块和 JSON 备份导出/导入。

## 设备版（本地离线 PWA）

地址：<https://luo-yun-yan.github.io/acquire-knowledge/web/> （GitHub Pages 只托管静态文件，不存用户数据）。

- 文本、图片、文件、视频资料；标题、正文/说明、标签、摘要；按标题/正文/标签搜索、按标签筛选；删除。
- 图片、文件、视频以 Blob 存 **当前浏览器 IndexedDB**；显示/下载用临时 `URL.createObjectURL`。
- **导出 JSON / 导入 JSON 备份**：导出包含四类型及附件 base64，换设备时导入即可恢复；清缓存、清站点数据、换浏览器都会丢，要自己备份。
- 可选 AI：设置里可选 DeepSeek 或「OpenAI 兼容接口」，填 API Base URL、模型名和 API Key（DeepSeek 默认 `https://api.deepseek.com`、`deepseek-flash`）。点「AI 整理」时从浏览器直接请求该接口的 `/chat/completions`，要求只返回 JSON `{title, summary, tags}`；没有 Key、失败或格式不对退回本地关键词规则。Key/地址/模型只存 `localStorage`，输入是密码框，保存后清空、不回显、不写入导出 JSON。不配置 Key 就完全离线。
- 可安装成 PWA：Chrome/Edge 浏览器菜单 →「安装应用」或「添加到主屏幕」；`manifest.webmanifest` + `sw.js` 缓存公开壳资源，网络优先、断网用缓存。页面页脚显示当前网址、直接打开云端版的链接和自托管部署链接。Android 安装包见上方下载表：设备版 APK 内嵌同一个设备版页面，云版 APK 是连接云版的 WebView 壳。
- 没有账号、多人分享、评论点赞等云端功能；其中每份数据只属于当前设备。

### 设备版主题

- 8 套预设：**黑、白、蓝、绿、红、橙、黄、紫**；默认黑色。
- 设置里可选「自定义」，独立选 **背景、面板/卡片、主色、正文、辅助文字** 5 色；边框、侧栏、输入、按钮、主色上文字自动推导。
- 保存前用 WCAG 对比度检查；关键文字对比度不足 4.5:1 会提示并拒绝保存，可改色或换回预设。主题/字号存当前浏览器 `localStorage`；字体大小小/中/大。

### 设备版链接

- 设备版页脚 → 「打开拾知 · 云端版」→ https://shizhi-cloud.streamlit.app （完整功能）；旁边也有本仓库 README 的自托管部署链接。
- 设备版自身不调用拾知服务器；AI 整理只有使用者主动点击且填了 Key 才访问其设置的 DeepSeek 或 OpenAI 兼容接口；其余不上传。

## 自托管云版（长期保存，部署到自己的云服务器）

适合有自己的云服务器/云主机的使用者；所有数据只在它自己的服务器数据卷里，不需要交给作者。

### 环境要求

- 一台自己管理的 Linux 云服务器（可安装 Docker 与 Docker Compose v2；公网使用建议绑定域名并配置 HTTPS）。
- 或者手动 Python 3.12 环境（见下）。本项目 `requirements.txt`：`streamlit==1.68.0`、`requests==2.34.2`、`rapidocr_onnxruntime==1.2.3`。

### 自托管需要填的配置

| 配置项 | 必填 | 填什么 | 填在哪里 |
|---|---|---|---|
| `SHIZHI_DATA_DIR` | **是** | 服务器上的独立数据目录，不能是代码目录/其子目录。Docker Compose 默认填 `/var/lib/shizhi`（映射到 named volume `shizhi-data`）；手动部署示例 `/srv/shizhi-data` | `compose.yaml` 的 environment；或手动运行前的环境变量；或 Streamlit Cloud 的 Secrets |
| `SHIZHI_DEVICE_URL` | 否 | 设备版地址，默认 `https://luo-yun-yan.github.io/acquire-knowledge/web/` | Compose `.env` 或环境变量/Secrets |
| 管理员账号 | 首次启动在页面填 | 用户名 + 至少 8 位且含字母数字的密码；没有默认管理员 | 首次打开「创建管理员」表单 |
| AI 渠道 | 用 AI 时才填 | 渠道名称、接口类型（DeepSeek/OpenAI 兼容）、Base URL、模型名、API Key | 登录后「设置 → 模型与 API → 新增渠道」；可点「测试连接」 |

公开云版运行在平台时，也可用 Streamlit Cloud → 应用 Settings → Secrets 填（TOML，平台注入为环境变量）：

```toml
SHIZHI_DATA_DIR = "/tmp/shizhi-data"
SHIZHI_DEVICE_URL = "https://luo-yun-yan.github.io/acquire-knowledge/web/"
```

**验证配置是否填对**：登录后在「设置 → 🧭 部署与配置自检」会显示数据目录来源/是否独立可写、数据库、AI 渠道 Key 状态、OCR/requests 依赖、设备版链接和当前云版地址；按「重新检查部署」可刷新。失败项会直接显示原因/原文；若数据目录缺失或在仓库内，启动页会拒绝初始化并给出修改提示。自托管 Docker 部署的自检应看到 `数据目录 SHIZHI_DATA_DIR：已配置…独立于代码目录且可写`。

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
- `SHIZHI_DATA_DIR` 里生成：`data.db`、`data/files/`、`data/avatars/`、`data/videos/`、`data/share_uploads/`、全屏识别草稿表和 AI 渠道配置（数据库内，无独立 modules.json 开关）。
- `.streamlit/config.toml` 只含服务器运行配置，无密钥；API Key 等敏感信息保存在部署者自己数据库的用户渠道里，不放出仓库。

### 云版功能概览

- 账号注册/登录/退出；管理员；多用户隔离；头像上传。 登录默认勾选「在这台设备上自动登录（30 天）」，使用随机 token（库中只存 SHA-256 哈希）存 cookie/localStorage，页面会自动恢复登录，不保存明文账号密码；退出时撤销并清 cookie/localStorage。
- 资料库：文本、图片、文件、视频（视频 mp4/webm ≤100MB 存 `data/videos/`），标签管理、规则整理、多 API 渠道 AI 整理（Key 只存服务器 DB，密码框不回显）、OCR（RapidOCR，默认开启；统一入口为「功能运行 → 2. 图片转文字」）、翻译、链接总结、动态思维导图导出。
- 「设置 → 模型与 API」：每账号多个 DeepSeek / OpenAI 兼容渠道、新增/编辑/删除/设为当前/测试连接；无 Key 或失败回退规则/原文并提示。
- **分享区**：统一一份「📤 上传分享（文本 / 图片 / 文件 / 视频）」表单：标题必填 ≤60 字；文本必填正文；图片 png/jpg/jpeg/gif/webp/bmp ≤10MB；文件任意类型 ≤50MB；视频 mp4/webm ≤100MB；可填正文说明和标签。提交先显示确认框（确认前不写库/不落盘），确认后写 `shares.type/content/file_path`，上传附件保存在 `data/share_uploads/`。列表按类型用 `st.write` / `st.image` / `st.download_button` / `st.video`。
- 分享的作者可以隐藏/取消隐藏、取消分享；点赞、收藏、关注作者、评论、转发链接、浏览数、总热度/类热度/最新排序对四类型都生效。热度 = 浏览 + 点赞×2 + 收藏×3 + 评论×2；作者取消分享会清理评论、点赞、收藏和附件。
- 个人主页：发帖、图片、评论、关注、上传视频；管理员处理举报/反馈。意见反馈（含匿名/联系方式、管理员状态与备注、导出我的反馈）只保存在部署者服务器 DB。
- **颜色**：同设备版的 8 套预设 + 5 色自定义组合 + 对比度保护（存服务器 `users.theme` / `users.font_size` / `users.custom_theme`）；字体大小小/中/大。

### 云版与设备版的连接

- 云版登录后侧栏、设置页都有「打开拾知 · 设备版」链接，显示设备版网址；地址由 `SHIZHI_DEVICE_URL` 配置。
- 设备版页脚直接打开公开云端版，并有自托管部署链接；云版侧栏/设置打开设备版。两版共享同一套名称/颜色功能，但**不做数据自动同步**。
- 手机使用：设备版用手机浏览器打开 `/web/` 可安装到主屏幕；云端版直接手机浏览器打开 https://shizhi-cloud.streamlit.app；自托管版打开自己服务器的 HTTPS 地址。 手机云版白屏时，用 [手机进云版入口](https://luo-yun-yan.github.io/acquire-knowledge/web/cloud-entry.html)（加载失败会自动显示帮助/设备版），或看 [完整手机帮助页](https://luo-yun-yan.github.io/acquire-knowledge/web/cloud-mobile-help.html)。

## 不再提供的旧入口

- 不再有本机 Streamlit 版、Windows 局域网「手机访问.bat」、桌面置顶悬浮窗 exe；这些旧入口依赖作者电脑，已移除。公开云版统一使用 `https://shizhi-cloud.streamlit.app`（云端容器），长期版由用户自托管。
- 仓库不包含也不接受 `data.db`、`data/`、`.backup/`、`.tmp/`、`.venv/`、日志、exe、API Key/secret；`.gitignore` 已排除这些。运行数据只来自 `SHIZHI_DATA_DIR`，请勿传回仓库或开发者。
- 设备版与自托管云版源码公开可见，但采用 **All Rights Reserved** 版权声明（不是开源许可）：比赛评审按规则查看、运行；未经书面许可不得复制、再发布或商用，详见 LICENSE / COPYRIGHT.md；自托管安全（HTTPS、强密码、服务器补丁、备份、访问控制）由使用者自己负责。

## 文件入口

- `app.py`：云端版（Streamlit）；同一套代码用于公开体验实例和自托管。
- `Dockerfile`、`compose.yaml`、`.dockerignore`：自托管云版部署。
- `requirements.txt`：Python 依赖。
- `web/`：设备版本地离线 PWA：`index.html`、`style.css`、`app.js`、`manifest.webmanifest`、`sw.js`、`icon-192.png`、`icon-512.png`。
- `icon.png`、`icon.ico`：应用图标；`.streamlit/config.toml`：服务器配置。


## v4 屏幕摘录悬浮球

- Android 悬浮窗三态：小球（可拖动）→小窗（放大/缩成小球/手动速记）→全屏（并排「开始」「结束」按钮）。
- 点开始弹 Android MediaProjection 屏幕捕获授权；授权后用本地 ML Kit 中文 OCR 去重收集屏幕文字，不保存视频/图片。
- v6 实时摘录：识别到新文字时，小窗显示最近 6 条、全屏控制显示最近 12 条，并带 HH:mm:ss 更新时间。打开小窗时仍继续识别（悬浮窗自身用 FLAG_SECURE 排除在自己的屏幕摘录画面外）；放大到全屏控制时会暂停识别，缩回小窗/小球继续。
- 请勿在摘录时打开聊天、银行、密码、验证码等私密内容；DRM/受保护屏幕无法捕获。
- 需要 FOREGROUND_SERVICE_MEDIA_PROJECTION、mediaProjection 前台服务、Android 14 specialUse 前台服务和 POST_NOTIFICATIONS；系统显示捕获提示，通知可结束。
- 黄色更新公告显示在页面最上方；当前版本按钮显示「更新…」，另一版本显示「下载…」；「🔄 检查更新」读取 downloads/latest.json。
- OEM 悬浮窗“受限设置”需用户本人在系统界面“去解除限制”或 ADB 授权；App 不能绕过。


## 电脑网页画中画悬浮窗

- 云版「功能运行 → 悬浮窗」可打开 Document Picture-in-Picture 画中画置顶小窗（桌面 Edge/Chrome 支持）。
- 启动页是同源静态页：Streamlit Cloud 上是 `/~/+/app/static/float-pip.html`，自托管是 `/app/static/float-pip.html`（app.py 自动按 `*.streamlit.app` 加前缀）；依赖 `.streamlit/config.toml` 中 `server.enableStaticServing = true`；PiP 窗口内加载带短时令牌的同源速记页。
- 小窗通过 6 小时短时令牌进入极简速记页，不用重新登录；令牌只允许给本人新增待分类资料与全屏识别草稿，不能访问侧栏/设置/分享等其它页面。
- 「快速存放」可写文本、上传图片/视频/任意文件（可多选，每个≤100MB）；全部直接进入「我的资料 → 待分类」，不自动贴标签；在我的资料里选标签并确认归类后才进入正式列表。
- 「全屏识别」是桌面 Edge/Chrome 的屏幕共享 OCR：授权共享整个屏幕 → 每约 3.5 秒抓帧 → RapidOCR 识别 → 只显示/保存为未确认草稿；点「■ 结束识别」或浏览器停止共享即停止，点「确认保存到待分类」才创建资料，否则可丢弃。默认不保存截图/录屏，只保存文字。
- 全屏识别期间实时显示「时间 + 新增行数 + 新增文字」，并显示上次识别时间；便于知道什么时候识别到了什么。
- PiP 窗口里若原生文件选择器打不开，可用小窗内的「在普通标签页打开上传」入口，用同一短时令牌在普通标签页上传文件。
- Streamlit Cloud 需要 `packages.txt`（libgl1、libglib2.0-0t64、libgomp1）供 OpenCV/RapidOCR 使用；自托管 Dockerfile 已包含相应系统库。
- 浏览器不支持画中画时：**手机 UA 会自动改为显示「📱 手机速记（页面内）」（同会话、保存到账号）**；桌面不支持时启动页也会直接显示不支持原因，不再等点击后才提示。
- 手机浏览器没有系统级置顶悬浮窗（Document PiP 在 Chrome Android / Safari / iOS 不支持）。要真正悬浮在其他 App 上方，用**云版 APK**：打开后页面右下角「🪟 原生悬浮窗」，按系统提示授权「显示在其他应用上层」和通知；它保存到 App 本地「悬浮记录」，**不同步云版待分类**。
- 手机端继续用 Android 原生悬浮球/小窗/全屏；不依赖电脑画中画。
