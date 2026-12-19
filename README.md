# 拾知

拾知是一个本地学习资料整理与分享工具：文本/图片/文件/视频资料、标签与规则整理、多 API 渠道 AI、思维导图、分享互动、意见反馈，以及一个**不用电脑的纯静态手机网页版**。

本机 Streamlit 版的数据在本机 `D:\ai-study-box`；本应用的数据都在本机 data 目录，所以默认本地运行。公开 GitHub 仓库只放代码和文档，**不要放 `data.db`、`data/`、上传文件、日志或 API Key**。

## 文件与运行环境

- `app.py`：Streamlit 主程序（项目根目录，Streamlit Cloud 入口）
- `desktop.py`：独立 tkinter 置顶速记窗（不依赖 Streamlit，不导入 app）
- `requirements.txt`：`streamlit==1.68.0`、`requests==2.34.2`、`rapidocr_onnxruntime==1.2.3`
- `modules.json`：OCR 模块开关（当前 `{"ocr": true}`；默认值仍为 `false`）
- `icon.png`、`icon.ico`：图标
- `启动网页版.bat`、`手机访问.bat`、`启动手机可访问.bat`：Windows 双击启动脚本
- `拾知悬浮窗.exe`：PyInstaller 打包的桌面速记窗
- `web/`：**不依赖电脑的纯静态网页版**（`index.html`、`app.js`、`style.css`），可放 GitHub Pages
- `data.db`：本机 SQLite 数据库（账号、资料、标签、反馈、渠道、分享等）
- `data/files/`、`data/avatars/`、`data/videos/`：上传文件、头像、视频
- `.venv/`：本机 Python 虚拟环境（不提交 Git）
- `.backup/`：迁移前历史数据库备份（不提交 Git，也不对外分享）

Windows 上保留项目目录完整；`app.py` 用 `Path(__file__).resolve().parent` 定位 `data.db`/`data`，不依赖本机 venv 的绝对路径。云端首次启动会自动创建 `data` 子目录和数据表。

## 双击启动

| 想做什么 | 双击这个 | 说明 |
|---|---|---|
| 电脑浏览器打开本机网页版 | `启动网页版.bat` | 用项目 `.venv` 启动 Streamlit，延迟 4 秒打开 http://127.0.0.1:8501 |
| 手机浏览器打开电脑的网页版 | `手机访问.bat` | 打印本机局域网 IPv4 和 URL，监听 `0.0.0.0:8501` |
| 原手机访问脚本 | `启动手机可访问.bat` | 仍然可用（不打印 IP） |
| 桌面置顶速记 | `拾知悬浮窗.exe` | 始终置顶的小窗，共用项目根目录 `data.db` |

黑色命令窗口使用期间不要关，关掉或按 `Ctrl+C` 就是停止服务。

## 安装依赖与命令行启动

```powershell
Set-Location D:\ai-study-box
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

```powershell
Set-Location D:\ai-study-box
.\.venv\Scripts\python.exe -m streamlit run app.py
```

默认按 `.streamlit/config.toml` 监听 `0.0.0.0:8501`，本机仍打开 http://localhost:8501 。如果只想本机访问，可临时加 `--server.address 127.0.0.1`。按 `Ctrl+C` 停止。配置里保持 `headless=true`，避免 Streamlit 往 C 盘用户目录自动装技能；浏览器由 bat 自己打开。

## 一、桌面悬浮窗（修复说明）

运行 `.\.venv\Scripts\python.exe desktop.py`；也可以直接双击 `拾知悬浮窗.exe`。

- 先检查 venv 的 tkinter：`.\.venv\Scripts\python.exe -c "import tkinter; print(tkinter.TkVersion)"`。本机实测 tkinter 9.0、能创建根窗口。若报 `ModuleNotFoundError: No module named 'tkinter'`，请改用带 tkinter 的系统 Python，或给当前 Python 安装 Tcl/Tk（Windows 官方安装包勾选 tcl/tk and IDLE）。
- `desktop.py` 只导入标准库和 tkinter，**不导入 streamlit，也不导入 app.py**；用 `Path(__file__).resolve().parent`（打包后 `sys.executable` 所在目录）定位 `data.db` 和 `data` 目录。
- 界面：始终置顶小窗、文本框、「存进资料库」按钮、账号与状态行。
- **账号**：默认写入 `local`。可选环境变量 `DESKTOP_USER_ID` 指定 id，或用 `DESKTOP_USERNAME` 指定用户名（兼容旧用法）；指定的 id 或用户名不存在/无效时**回退默认账号 local**，窗口顶部会显示实际账号与回退说明。
- **错误**：启动时检查 `data.db` 连接、`records`/`users` 表和必需列；连不上、缺表、缺列会在窗口状态行/弹窗显示可读提示，并保留 SQLite 原文（例如 `no such table`、`no such column`、`unable to open database file`）。保存失败不闪退，状态栏和弹窗都保留原文，并追加写到 `desktop-error.log`；tkinter 不可用或启动异常也会写该日志并尝试弹系统错误框。保存成功状态栏显示记录号和账号。
- 和主程序共用同一个 `data.db`。

第一次排查时观察到的窗口现象：用 `Start-Process` 带标准输出重定向启动的最初约 4 秒进程仍存活但窗口在屏幕外（`x=-63986, y=-64000, 600×86, isOnScreen=false`），稍后才正常；直接命令启动则即时可见。现在 `center_window()` 会 `update_idletasks()` 后按屏幕宽高明确设置居中几何、`deiconify()`/`lift()`/`-topmost`，并在 80ms 后再前置一次，避免离屏窗口被误认为“没运行”。如果窗口被移到屏幕外或最小化，也可用 `Alt+Tab` / 任务栏找回。

重新打 exe（需要 PyInstaller；本项目没有对 Streamlit 主程序做 exe）：

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onefile --windowed --name "拾知悬浮窗" --icon "D:\ai-study-box\icon.ico" --distpath "D:\ai-study-box" --workpath "D:\ai-study-box\.tmp\pyinstaller-build" --specpath "D:\ai-study-box\.tmp" "D:\ai-study-box\desktop.py"
```

本机构建成功（PyInstaller 输出 `Building EXE from EXE-00.toc completed successfully.`）。但 Start-Process 启动 `拾知悬浮窗.exe` 时本机应用控制策略拦截，原文：`由于出现以下错误，无法运行此命令: An Application Control policy has blocked this file。` 该环境限制无法由代码绕过；请用 `desktop.py` 方式，或自行可信签名。功能运行页、本 README、实际文件名三处已统一为 `拾知悬浮窗.exe`。

## 二、资料与分享：四种内容 + 隐藏

- 「我的资料」支持 **文本、图片、文件、视频**：文本直接输入；图片/文件用普通上传；视频上传 `mp4/webm`，单条 ≤100MB，保存到 `data/videos`，用 `st.video` 播放（普通上传若选 mp4/webm 也自动按视频处理）。
- 每条资料都有「隐藏 / 取消隐藏」按钮。新增资料 `records.hidden` 默认 0；隐藏只改标记不删除，列表顶部状态会写「已隐藏（仅自己可见）」，自己仍能看到并一键恢复。隐藏的资料不会出现在分享区、分享搜索、热度榜、别人主页的分享里；已经生成的分享记录仍保留（取消隐藏后恢复公开）。
- 分享区顶部提供**一份**统一上传表单「📤 上传分享（文本 / 图片 / 文件 / 视频）」（原先单独的「上传视频到分享区」入口已删除）：类型可选文本/图片/文件/视频，标题必填且 ≤60 字；文本填正文，图片/文件/视频可填说明。图片支持 png/jpg/jpeg/gif/webp/bmp 且 ≤10MB；文件任意类型 ≤50MB；视频 mp4/webm ≤100MB。可填逗号分隔标签用于类热度区（空则归未分类）。
- 统一表单四种类型都走分享确认框，确认前不写库、不落盘；确认后写入 `shares`（记 `type`、`content`、`file_path`），文本 `content` 为正文，上传类附件存 `data/share_uploads/`（不进 git）。列表按类型显示：文本 `st.write`、图片 `st.image`、文件 `st.download_button`（可下载原文件名）、视频 `st.video`。卡片上的作者隐藏/取消隐藏、点赞、收藏、关注、评论、转发链接、浏览数、总热度/类热度/最新排序对四种类型都生效；取消分享会清理 `data/share_uploads/` 的附件。
- 分享的作者可以隐藏或取消隐藏自己的分享（`shares.owner_hidden`）：分享区自己的卡片有「隐藏分享」；隐藏后分享区/搜索/热度榜/别人主页不显示，作者可在「个人主页」自己的分享列表看到「已隐藏」和「取消隐藏」按钮恢复。管理员的 `hidden` 是独立字段，作者取消隐藏不会绕过管理员隐藏。
- 已有的点赞、收藏、关注、评论、转发分享链接、浏览数、热度排序全部保留。热度 = 浏览 + 点赞×2 + 收藏×3 + 评论×2。

## 三、主题颜色与字体大小（默认黑色 + 中号）

- 「设置」→「🎨 外观」可选主题颜色 **黑 / 白 / 蓝 / 绿**，字体大小 **小 / 中 / 大**。
- 默认 `black` + `medium`；按账号存 `users.theme`、`users.font_size`。新账号/没设置过的账号自动默认黑色中号，登录与刷新自动套用。
- 全部用注入的 `<style>` CSS 实现（背景、正文、按钮、输入框、提示框、侧栏、标签页都有配色与对比度），**不修改 `.streamlit/config.toml` 的全局主题**。

## 四、意见反馈

- 左侧导航「意见反馈」（登录后才能访问和提交）。类型：功能建议 / 问题反馈 / 其他（必选）；标题必填 ≤50 字；内容必填 ≤1000 字；联系方式选填；是否匿名默认否。
- 提交成功会明确提示并清空表单；空内容、未选类型、超长给提示且不提交。数据库 `feedback` 表保存：`id,user_id,kind,title,content,contact,anonymous,created_at,status,admin_note`；`status` 为「未处理/已处理」，`admin_note` 为管理员备注。只存本机 `data.db`，不联网、不发邮件。
- 普通用户只看到自己的反馈和状态（以及管理员备注）；管理员（`is_admin`）看全部，可以改「未处理/已处理」并写管理员备注。
- 匿名反馈的列表/详情不显示用户名（管理员也只能看到“匿名用户”）；`contact` 只显示给管理员，普通用户查询时也清空该字段。设置页有「导出我的反馈」txt（只导出本人反馈/状态/管理员备注，不含联系方式和别人的反馈）。
- 校验失败或 SQLite 失败会显示原因，不抛异常；所有 SQL 使用参数化 `?` 占位符。

## 五、安卓版下载入口（本轮只留位置）

- 「设置」→「📱 下载安卓版」；目标地址来自 `app.py` 顶部的 `APK_URL` 常量，**默认留空**。
- 空值时显示固定文案：`安卓版正在准备中，暂时请用手机浏览器打开网页版并添加到主屏幕`，不报错。
- `APK_URL` 有值时使用 `st.link_button` 在新标签页打开下载地址。
- 本轮不构建 APK；不做自动下载、不做后台推送。以后可用 **Android Studio** 写原生 Android 壳，或用 **Capacitor** 把现有网页封装成 Android 工程；还需要补 WebView 权限/文件下载、签名、发布与隐私协议等步骤。

## 六、手机浏览器访问电脑上的网页版

1. `.streamlit/config.toml` 已设 `server.address = "0.0.0.0"`、`server.port = 8501`；重启后本机 http://localhost:8501 和局域网 http://<电脑IP>:8501 都能打开。
2. 新 `手机访问.bat`：用 `%~dp0` 定位项目目录，运行 `.venv\Scripts\python.exe -m streamlit run app.py --server.address 0.0.0.0 --server.port 8501`，并打印本机所有首选局域网 IPv4 及对应 `http://<IP>:8501`。
3. 「使用说明」新增「手机怎么访问」：电脑手机连同一个 WiFi（校园网有隔离时可让手机开热点、电脑连热点）→ 运行 `手机访问.bat` → 手机浏览器打开 http://<电脑IP>:8501 → Chrome/Edge 菜单「添加到主屏幕」。
4. 「功能运行」页顶部显示本机局域网地址（当前本机可拿到 `10.125.31.184` 和 `10.125.17.55`，手机用同一网络的那个，通常 WLAN）；取不到时只显示 `ipconfig` 说明，不报错。
5. Windows 首次防火墙弹窗请在「专用网络」点允许。若需手动加规则，请在**管理员** PowerShell 运行：

```powershell
netsh advfirewall firewall add rule name="拾知 8501" dir=in action=allow protocol=TCP localport=8501
```

6. **手机流量（4G/5G）访问不了局域网地址；要外网访问只能内网穿透（cloudflared）或部署到服务器，本版不做。** 局域网地址只适合可信 WiFi；不要在公共 WiFi 暴露页面。

## 七、手机不靠电脑的静态网页版（`web/`，GitHub Pages）

本机 Streamlit 版路线保持不动；另加的 `web/` 是**纯静态、无后端、无打包工具、无第三方 CDN/字体**的单页应用：

- `web/index.html`：手机竖屏优先界面；`web/style.css`：默认黑色主题，另有白/蓝/绿与三档字号；`web/app.js`：全部本地逻辑。
- 添加一条（文本/图片/文件/视频）→ **IndexedDB**（`shizhi-web-db/items`）；列出已添加资料；按标题、正文、标签搜索；按标签筛选；删除；导出 JSON 备份；导入 JSON。
- 图片、视频、文件以 Blob 存在 IndexedDB，展示用 `URL.createObjectURL`；文件有下载链接。导出 JSON 时 Blob 转 base64 `data:` 字符串，导入时转回 Blob（可恢复图片/文件/视频）。
- 可选 AI：设置里填 DeepSeek API Key 和模型名（默认 `deepseek-flash`），存 `localStorage`；点「AI 整理」用 `fetch("https://api.deepseek.com/chat/completions")`，要求只返回 JSON `{title, summary, tags}`；成功填回字段，没 Key、网络失败或解析失败会**退回本地关键词规则**并提示。Key 只保存在当前浏览器，仅随 AI 整理直接发给 DeepSeek；不会回显在页面、不会写入导出 JSON、不给其它服务器。
- 设置（主题色、字号、Key、模型）存 `localStorage`；Key 输入框 type=password，保存后清空输入框，只显示“已保存（不回显）”。默认黑色主题 + 中号字。
- **数据只在当前浏览器 IndexedDB**：换手机、换浏览器、清缓存、清站点数据都会丢；只有「导出 JSON 备份」能拿去另一台设备恢复。它和电脑 Streamlit 本机版的数据**完全不互通**。
- 已上线地址（已实际在浏览器打开确认）：**https://luo-yun-yan.github.io/acquire-knowledge/web/**

### GitHub Pages 部署记录（已上线）

`web/` 已推到仓库 `main` 分支；Pages 已启用（source `main` / `/(root)`，legacy build），最新构建 `built`，Actions 的 `pages build and deployment` 为 `completed / success`。以后重新启用/迁移时可参考：

1. 打开 https://github.com/Luo-Yun-Yan/acquire-knowledge
2. **Settings** → 左侧 **Pages** → **Build and deployment** → Source 选 **Deploy from a branch**
3. Branch 选 **main**，Folder 选 **/ (root)**（GitHub Pages 界面通常只提供 `/ (root)` 或 `/docs`，没有单独 `/web` 选项）。本项目的 `web/index.html` 在根目录下的 `web/`，选 root 后就会得到 `https://luo-yun-yan.github.io/acquire-knowledge/web/`。
4. 点 **Save**，等几分钟（Actions 里的 `pages build and deployment` 变绿），用手机 Chrome/Edge 打开 https://luo-yun-yan.github.io/acquire-knowledge/web/ 。

本次已通过 GitHub API 启用并验证，无需再手动点 Save；如以后换了仓库，按上面步骤重新选择即可。

## 八、GitHub 与 Streamlit Community Cloud 部署（已上线）

- 公开仓库：https://github.com/Luo-Yun-Yan/acquire-knowledge ，分支 **main**，`app.py` 在仓库根目录。
- **Streamlit Community Cloud 已上线地址**：https://acquire-knowledge-otv2j6ev63yr9kwtrqorss.streamlit.app （已用浏览器实际打开：显示「拾知 · Streamlit」登录/注册页）。
- 只推送代码与文档：**不推** `data.db`、`data/`（上传文件/头像/视频）、`*.log`、`.venv/`、`__pycache__/`、`.streamlit/secrets.toml`、`.backup/`、`.tmp/`、含 API Key 的文件；`.gitignore` 已排除这些。`.streamlit/config.toml` 不含 Key，可以推送。
- 推前检查：`requirements.txt` 已写齐 streamlit/requests/rapidocr_onnxruntime；`app.py` 用 `Path(__file__)` 定位，`init_db()` 自动创建 `data` 子目录，不依赖 `D:\ai-study-box\.venv` 的路径。`web/` 不需要后端，直接是静态文件。

### Streamlit Community Cloud 部署记录（已上线）

1. 打开 https://share.streamlit.io ，点 **Sign in with GitHub**（若出现授权页面则确认授权）。
2. 点 **New app**（Create app）。
3. Repository 选 `Luo-Yun-Yan/acquire-knowledge`；Branch 选 `main`；Main file path 填 `app.py`。
4. 点 **Deploy**，等待依赖安装/构建完成；打开分配的 `*.streamlit.app` 地址。

本次已用本机浏览器已登录的 GitHub 会话完成 GCM 登录、share.streamlit.io 的 GitHub 授权和 Deploy；以后重新部署可按上面步骤。

> 说明：Streamlit Community Cloud 运行的是云端副本，数据会写在云端实例的临时磁盘，不保证持久化且可能重置；不要在上面的公开演示里放敏感个人资料。本机 `D:\ai-study-box\data.db` 的数据不会自动同步到云端；`web/` 静态版的数据也不互通。本机版仍然默认本地运行。

## 其他本机功能（保留）

- **设置 → 模型与 API**：每账号可保存多个渠道（DeepSeek / 其他 OpenAI 兼容），含名称、类型、Base URL、模型名、API Key；可新增/编辑/删除/设为当前、测试连接。API Key 只写本机 DB、密码框、不回显、不写日志、不导出。AI 整理/翻译/链接总结走当前渠道；无 Key/失败退回规则结果或原文/本地摘要并提示。
- **OCR 可选模块**：`modules.json` 的 `ocr`（当前 true，默认 false）；RapidOCR 延迟导入；图片 png/jpg/jpeg/webp ≤5MB，可填正文并自动整理，原图副本存 `records.source_image`；失败有提示。功能运行页也有图片转文字工具。
- **思维导图**：每次打开从 `data.db` 重建（标签→其他标签/关键词/未分类→标题），最近24h「新」，带时间戳 .md/.html 导出。
- **个人主页**：头像、发帖、评论、删除/举报、关注作者、上传视频；视频存 `data/videos` 并用 `st.video` 播放。
- **分享与审核**：分享区总热度/类热度/最新；点赞/收藏/关注/评论/转发链接/浏览数/热度；管理员的 `hidden` 和报告审核仍在；演示级本地关键词审核，不是生产级安全审核。
- **分享前确认**：点统一表单的「分享」（以及把资料或视频分享到分享区）前显示 `SHARE_CONFIRM_TEXT`：「本条内容（标题、摘要、正文/图片/视频）将被上传并存放在开发者电脑上，用于在分享区公开展示。是否确认？」只有「确认」「取消」。四种上传类型都要确认才写分享表、保存 data/share_uploads 附件；取消不写入不报错，显示 `SHARE_UNAVAILABLE_TEXT`：「目前此功能还在规划，使用时间待定」。

## 数据存放、隐私与备份

- **本机版个人数据只在本机**：账号、资料、标签、渠道配置、反馈在本机 `data.db`；上传资料在 `data/files`，头像在 `data/avatars`，资料视频在 `data/videos`，分享区统一上传的图片/文件/视频在 `data/share_uploads`。不要把 `data.db`、上传内容或 Key 发给别人。公开仓库只放代码/文档。
- **备份/恢复**：停服务后复制 `data.db` 和 `data` 目录即可备份；恢复时先另存当前 `data.db`，再把备份的 `data.db` 与 `data` 目录放回并重启。`.backup/` 里保留迁移前备份（不提交 Git）。
- 分享区/静态网页版的行为分别见上：分享需确认且确认后才公开；`web/` 数据只在当前浏览器 IndexedDB，清站点数据会丢，只有导出 JSON 能备份。

## 打不开时先看什么

1. 不要马上关黑色窗口，先看第一段红色报错原文；依赖问题运行 `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`。
2. 确认 `.venv\Scripts\python.exe` 存在；目录里不能删 `data.db`/`data`/`.venv`。
3. 8501 被占用：关旧窗口或旧 python；Windows 防火墙允许专用网络，或运行上面的 `netsh ... localport=8501` 管理员命令。
4. 浏览器没弹：手动 http://127.0.0.1:8501 ；手机打不开：同一 WiFi、用手机访问.bat 打印的 IP（WLAN 那个）、电脑不能睡眠，4G/5G 本身访问不了局域网。
5. desktop.py：先 `import tkinter` 检查，再运行 `desktop.py` 看窗口顶部账号和状态行；数据库缺表/缺列先启动一次 `app.py` 让 `init_db()` 迁移；错误在 `desktop-error.log`。
6. `拾知悬浮窗.exe` 被应用控制策略拦截原文见第一项；用 `desktop.py`。
7. OCR 未装依赖：`pip install rapidocr_onnxruntime`；AI 失败先到设置看当前渠道、Key、模型，用「测试连接」。
8. 网页版：确保用 GitHub Pages 地址且已选 main/root 并 Save；浏览器站点数据被清后 IndexedDB 会空，用导出的 JSON 恢复。

## 后续计划（本轮未做）

- **安卓 APK**：以后需要 Android Studio（原生壳或 WebView 打包）或 Capacitor 把 `web/` 封装为 Android 工程；还要补签名、权限、下载/安装验证、应用图标、隐私说明和发布流程。**本轮没有构建 APK，`APK_URL` 保持为空，不做自动下载、不做后台推送。**
- 生产级内容审核、HTTPS/公网安全加固与备案。
- 自动增量生成式导图之外的同步功能。
- 本机 Streamlit 版、GitHub Pages 静态网页版、Streamlit Community Cloud 版三者的数据不互通。
