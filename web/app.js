/* 拾知网页版：纯静态应用，数据只存浏览器 IndexedDB；无第三方依赖/CDN。 */
(function () {
  "use strict";

  const DB_NAME = "shizhi-web-db";
  const DB_VERSION = 1;
  const STORE_NAME = "items";
  const SETTINGS_KEY = "shizhi-web-settings";
  const CLOUD_SERVER_KEY = "shizhi-cloud-server-url";
  const DEFAULT_CLOUD_SERVER = "https://shizhi-cloud.streamlit.app";
  const DEFAULT_SETTINGS = {
    theme: "black",
    fontSize: "medium",
    apiKey: "",
    model: "deepseek-flash",
    apiProvider: "deepseek",
    apiBaseUrl: "https://api.deepseek.com"
  };
  const DEFAULT_CUSTOM_THEME = {
    bg: "#0f1115",
    panel: "#171c24",
    primary: "#60a5fa",
    text: "#f5f7fa",
    muted: "#b8c4d4"
  };
  const CUSTOM_THEME_KEYS = ["bg", "panel", "primary", "text", "muted"];
  const CUSTOM_THEME_LABELS = {
    bg: "背景色", panel: "面板/卡片色", primary: "主色",
    text: "正文颜色", muted: "辅助文字颜色"
  };
  const CUSTOM_THEME_INPUT_IDS = {
    bg: "customBg", panel: "customPanel", primary: "customPrimary",
    text: "customText", muted: "customMuted"
  };
  const CUSTOM_THEME_VARS = [
    "--bg", "--surface", "--surface-2", "--sidebar", "--text", "--muted",
    "--border", "--accent", "--accent-contrast", "--accent-soft", "--input",
    "--ok", "--warn", "--error"
  ];
  const THEME_NAMES = {
    black: "黑色", white: "白色", blue: "蓝色", green: "绿色",
    red: "红色", orange: "橙色", yellow: "黄色", purple: "紫色", custom: "自定义"
  };
  const THEME_BG = {
    black: "#0f1115", white: "#ffffff", blue: "#eaf3ff", green: "#edf8f0",
    red: "#fff1f2", orange: "#fff7ed", yellow: "#fffbeb", purple: "#f5f3ff"
  };
  const FONT_NAMES = { small: "小", medium: "中", large: "大" };
  const TYPE_NAMES = { text: "文本", image: "图片", file: "文件", video: "视频" };
  const LOCAL_RULES = [
    { name: "课程", keywords: ["课表", "上课", "课程", "通知", "课堂", "老师"] },
    { name: "作业", keywords: ["作业", "要求", "截止", "提交", "交作业"] },
    { name: "知识点", keywords: ["概念", "定义", "公式", "定理", "知识点", "公式"] },
    { name: "报错", keywords: ["报错", "错误", "异常", "error", "exception", "traceback"] }
  ];

  let db = null;
  let items = [];
  let objectUrls = [];
  let toastTimer = null;

  function $(id) {
    return document.getElementById(id);
  }

  function errorMessage(error) {
    return error && error.message ? error.message : String(error);
  }

  function normalizeCloudServer(value) {
    const text = String(value || "").trim().replace(/\/+$/, "");
    if (!text) return "";
    try {
      const parsed = new URL(text);
      if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return "";
      return parsed.href.replace(/\/+$/, "");
    } catch (error) {
      return "";
    }
  }

  function updateCloudServerLinks(url) {
    const target = normalizeCloudServer(url) || DEFAULT_CLOUD_SERVER;
    const openLink = $("cloudOpenLink");
    const footerLink = $("cloudVersionLink");
    // 公共云版先走“云版入口页”，它会在加载失败时自动给出帮助；自托管地址仍直连。
    const openUrl = target === DEFAULT_CLOUD_SERVER ? "./cloud-entry.html" : target;
    if (openLink) openLink.href = openUrl;
    if (footerLink) footerLink.href = openUrl;
  }

  function initCloudServer() {
    const saved = normalizeCloudServer(localStorage.getItem(CLOUD_SERVER_KEY)) || DEFAULT_CLOUD_SERVER;
    const input = $("cloudServerInput");
    if (input) input.value = saved;
    updateCloudServerLinks(saved);
    const status = $("cloudServerStatus");
    if (status) status.textContent = saved === DEFAULT_CLOUD_SERVER ? "仅用于打开云版（不同步设备版数据）：公共体验云版" : "仅用于打开云版（不同步设备版数据）：" + saved;
  }

  async function saveCloudServer() {
    const input = $("cloudServerInput");
    const status = $("cloudServerStatus");
    const url = normalizeCloudServer(input ? input.value : "");
    if (!url) {
      toast("请填写 http:// 或 https:// 开头的云端服务器地址。", "error");
      return;
    }
    try { localStorage.setItem(CLOUD_SERVER_KEY, url); } catch (error) {}
    updateCloudServerLinks(url);
    if (status) status.textContent = "已保存，正在测试连接：" + url;
    toast("已保存云版链接地址（仅跳转，不同步设备版数据），正在测试连接…", "info");
    const controller = new AbortController();
    const timer = setTimeout(function () { controller.abort(); }, 8000);
    try {
      await fetch(url, { mode: "no-cors", cache: "no-store", signal: controller.signal });
      if (status) status.textContent = "云版入口地址可访问（仍只用于跳转，不同步设备数据）：" + url;
      toast("云版入口地址已保存且可访问；设备版数据不会同步到云版。", "success");
    } catch (error) {
      if (status) status.textContent = "地址已保存，但这次测试未连上：" + url + "。请检查网络或地址。";
      toast("地址已保存，但当前没连上该服务器，请检查地址后重试。", "warn");
    } finally {
      clearTimeout(timer);
    }
  }

  function toast(message, kind) {
    const element = $("toast");
    if (!element) return;
    element.hidden = false;
    element.dataset.kind = kind || "info";
    element.textContent = message;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { element.hidden = true; }, 7000);
  }

  function safeLoadJson(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch (error) {
      return fallback;
    }
  }

  function isHexColor(value) {
    return /^#[0-9a-fA-F]{6}$/.test(String(value || "").trim());
  }

  function normalizeCustomTheme(raw) {
    const result = {};
    CUSTOM_THEME_KEYS.forEach(function (key) {
      result[key] = raw && isHexColor(raw[key])
        ? String(raw[key]).trim().toLowerCase()
        : DEFAULT_CUSTOM_THEME[key];
    });
    return result;
  }

  function hexToRgb(hex) {
    const text = isHexColor(hex) ? hex.slice(1) : "000000";
    return [0, 2, 4].map(function (index) { return parseInt(text.slice(index, index + 2), 16); });
  }

  function rgbToHex(rgb) {
    return "#" + rgb.map(function (value) {
      const part = Math.max(0, Math.min(255, Math.round(value)));
      return part.toString(16).padStart(2, "0");
    }).join("");
  }

  function mixColor(first, second, ratio) {
    const left = hexToRgb(first);
    const right = hexToRgb(second);
    return rgbToHex(left.map(function (value, index) {
      return value * (1 - ratio) + right[index] * ratio;
    }));
  }

  function relativeLuminance(hex) {
    const channels = hexToRgb(hex).map(function (value) {
      const part = value / 255;
      return part <= 0.03928 ? part / 12.92 : Math.pow((part + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
  }

  function contrastRatio(first, second) {
    const values = [relativeLuminance(first), relativeLuminance(second)].sort(function (a, b) { return b - a; });
    return (values[0] + 0.05) / (values[1] + 0.05);
  }

  function bestTextOn(color) {
    return contrastRatio("#111827", color) >= contrastRatio("#ffffff", color) ? "#111827" : "#ffffff";
  }

  function buildCustomTheme(raw) {
    const colors = normalizeCustomTheme(raw);
    const dark = relativeLuminance(colors.bg) <= 0.4;
    return {
      "--bg": colors.bg,
      "--surface": colors.panel,
      "--surface-2": mixColor(colors.panel, colors.bg, 0.35),
      "--sidebar": mixColor(colors.panel, colors.bg, 0.40),
      "--text": colors.text,
      "--muted": colors.muted,
      "--border": mixColor(colors.panel, colors.text, 0.28),
      "--accent": colors.primary,
      "--accent-contrast": bestTextOn(colors.primary),
      "--accent-soft": mixColor(colors.primary, colors.panel, 0.82),
      "--input": mixColor(colors.panel, colors.bg, 0.15),
      "--ok": dark ? "#86efac" : "#166534",
      "--warn": dark ? "#fcd34d" : "#92400e",
      "--error": dark ? "#fca5a5" : "#b91c1c",
      "scheme": dark ? "dark" : "light"
    };
  }

  function validateCustomTheme(raw) {
    const errors = [];
    CUSTOM_THEME_KEYS.forEach(function (key) {
      if (!raw || !isHexColor(raw[key])) errors.push(CUSTOM_THEME_LABELS[key] + "需要 #RRGGBB 格式。");
    });
    if (errors.length) return errors;
    const palette = buildCustomTheme(raw);
    const checks = [
      ["正文/背景", palette["--text"], palette["--bg"]],
      ["正文/面板", palette["--text"], palette["--surface"]],
      ["辅助文字/背景", palette["--muted"], palette["--bg"]],
      ["辅助文字/面板", palette["--muted"], palette["--surface"]],
      ["主色按钮文字/主色", palette["--accent-contrast"], palette["--accent"]],
      ["徽标文字/浅色底", palette["--text"], palette["--accent-soft"]]
    ];
    checks.forEach(function (check) {
      const ratio = contrastRatio(check[1], check[2]);
      if (ratio < 4.5) errors.push(check[0] + "对比度不足（" + ratio.toFixed(2) + ":1，需要至少 4.5:1）。");
    });
    return errors;
  }

  function chatEndpoint(settings) {
    let base = String(settings.apiBaseUrl || "").trim().replace(/\/+$/, "");
    if (!base && settings.apiProvider === "deepseek") base = "https://api.deepseek.com";
    if (!base) return "";
    return base.endsWith("/chat/completions") ? base : base + "/chat/completions";
  }

  function loadSettings() {
    const raw = safeLoadJson(SETTINGS_KEY, {});
    const settings = Object.assign({}, DEFAULT_SETTINGS, { customTheme: normalizeCustomTheme(null) });
    if (raw && typeof raw === "object") {
      if (Object.prototype.hasOwnProperty.call(THEME_NAMES, raw.theme)) settings.theme = raw.theme;
      if (Object.prototype.hasOwnProperty.call(FONT_NAMES, raw.fontSize)) settings.fontSize = raw.fontSize;
      if (typeof raw.apiKey === "string") settings.apiKey = raw.apiKey;
      if (typeof raw.model === "string" && raw.model.trim()) settings.model = raw.model.trim();
      if (raw.apiProvider === "deepseek" || raw.apiProvider === "openai") settings.apiProvider = raw.apiProvider;
      if (typeof raw.apiBaseUrl === "string") settings.apiBaseUrl = raw.apiBaseUrl.trim();
      settings.customTheme = normalizeCustomTheme(raw.customTheme);
    }
    return settings;
  }

  function saveSettings(settings) {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
  }

  function applyTheme(settings) {
    const theme = THEME_NAMES[settings.theme] ? settings.theme : "black";
    const font = FONT_NAMES[settings.fontSize] ? settings.fontSize : "medium";
    const root = document.documentElement;
    CUSTOM_THEME_VARS.forEach(function (name) { root.style.removeProperty(name); });
    root.dataset.theme = theme;
    root.dataset.font = font;
    delete root.dataset.scheme;
    let themeColor = THEME_BG[theme] || THEME_BG.black;
    if (theme === "custom") {
      const palette = buildCustomTheme(settings.customTheme);
      CUSTOM_THEME_VARS.forEach(function (name) { root.style.setProperty(name, palette[name]); });
      root.dataset.scheme = palette.scheme;
      themeColor = palette["--bg"];
    }
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = themeColor;
  }

  function parseTags(value) {
    const result = [];
    String(value || "").split(/[,，]/).forEach(function (part) {
      const tag = part.trim();
      if (tag && !result.includes(tag)) result.push(tag);
    });
    return result;
  }

  function localOrganize(text) {
    const clean = String(text || "").trim();
    const parts = clean.split(/[。？！\n]/).map(function (part) { return part.trim(); }).filter(Boolean);
    const title = (parts[0] || clean).slice(0, 20);
    const lower = clean.toLowerCase();
    const tags = [];
    LOCAL_RULES.forEach(function (rule) {
      const hit = rule.keywords.some(function (word) { return lower.includes(String(word).toLowerCase()); });
      if (hit && !tags.includes(rule.name)) tags.push(rule.name);
    });
    return { title: title, summary: clean.slice(0, 60), tags: tags.slice(0, 2) };
  }

  function fillOrganized(result) {
    if (!result) return;
    if (Object.prototype.hasOwnProperty.call(result, "title")) $("itemTitle").value = String(result.title || "").slice(0, 100);
    if (Object.prototype.hasOwnProperty.call(result, "summary")) $("itemSummary").value = String(result.summary || "").slice(0, 500);
    if (Object.prototype.hasOwnProperty.call(result, "tags")) $("itemTags").value = (result.tags || []).join(", ");
  }

  function requestPromise(request) {
    return new Promise(function (resolve, reject) {
      request.onsuccess = function () { resolve(request.result); };
      request.onerror = function () { reject(request.error || new Error("IndexedDB 请求失败")); };
    });
  }

  function openDatabase() {
    return new Promise(function (resolve, reject) {
      if (!("indexedDB" in window)) {
        reject(new Error("这个浏览器不支持 IndexedDB"));
        return;
      }
      let request;
      try {
        request = indexedDB.open(DB_NAME, DB_VERSION);
      } catch (error) {
        reject(error);
        return;
      }
      request.onupgradeneeded = function () {
        const database = request.result;
        if (!database.objectStoreNames.contains(STORE_NAME)) {
          const store = database.createObjectStore(STORE_NAME, { keyPath: "id", autoIncrement: true });
          store.createIndex("createdAt", "createdAt", { unique: false });
        }
      };
      request.onsuccess = function () { resolve(request.result); };
      request.onerror = function () { reject(request.error || new Error("打开浏览器本地数据库失败")); };
      request.onblocked = function () { reject(new Error("浏览器本地数据库被其它标签页占用")); };
    });
  }

  function getAllItems() {
    return new Promise(function (resolve, reject) {
      let request;
      try {
        request = db.transaction(STORE_NAME, "readonly").objectStore(STORE_NAME).getAll();
      } catch (error) {
        reject(error);
        return;
      }
      request.onsuccess = function () {
        const list = Array.isArray(request.result) ? request.result.slice() : [];
        list.sort(function (a, b) {
          const byTime = String(b.createdAt || "").localeCompare(String(a.createdAt || ""));
          return byTime || ((Number(b.id) || 0) - (Number(a.id) || 0));
        });
        resolve(list);
      };
      request.onerror = function () { reject(request.error || new Error("读取资料失败")); };
    });
  }

  function addItem(item) {
    return new Promise(function (resolve, reject) {
      let transaction;
      try {
        transaction = db.transaction(STORE_NAME, "readwrite");
      } catch (error) {
        reject(error);
        return;
      }
      const request = transaction.objectStore(STORE_NAME).add(item);
      request.onsuccess = function () { resolve(request.result); };
      request.onerror = function () { reject(request.error || new Error("保存资料失败")); };
      transaction.onabort = function () { reject(transaction.error || new Error("保存资料事务已中止")); };
    });
  }

  function deleteItem(id) {
    return new Promise(function (resolve, reject) {
      let transaction;
      try {
        transaction = db.transaction(STORE_NAME, "readwrite");
      } catch (error) {
        reject(error);
        return;
      }
      transaction.objectStore(STORE_NAME).delete(id);
      transaction.oncomplete = function () { resolve(); };
      transaction.onerror = function () { reject(transaction.error || new Error("删除资料失败")); };
      transaction.onabort = function () { reject(transaction.error || new Error("删除资料事务已中止")); };
    });
  }

  function rebuildTagOptions() {
    const select = $("tagFilter");
    const previous = select.value;
    const tags = [];
    items.forEach(function (item) {
      (Array.isArray(item.tags) ? item.tags : []).forEach(function (tag) {
        if (tag && !tags.includes(tag)) tags.push(tag);
      });
    });
    tags.sort(function (a, b) { return String(a).localeCompare(String(b), "zh-Hans-CN"); });
    select.replaceChildren(new Option("全部标签", ""));
    tags.forEach(function (tag) { select.add(new Option(tag, tag)); });
    select.value = tags.includes(previous) ? previous : "";
  }

  function formatDate(value) {
    const date = new Date(value || "");
    if (Number.isNaN(date.getTime())) return String(value || "");
    return date.toLocaleString("zh-CN", { hour12: false });
  }

  function buildCard(item) {
    const card = document.createElement("article");
    card.className = "card";

    const head = document.createElement("div");
    head.className = "card-head";
    const title = document.createElement("h3");
    title.textContent = item.title || "无标题";
    const badge = document.createElement("span");
    badge.className = "badge";
    badge.textContent = TYPE_NAMES[item.type] || "资料";
    head.appendChild(title);
    head.appendChild(badge);
    card.appendChild(head);

    if (item.summary) {
      const summary = document.createElement("p");
      summary.className = "card-summary";
      summary.textContent = item.summary;
      card.appendChild(summary);
    }

    if (item.type === "image" && item.blob instanceof Blob) {
      const wrap = document.createElement("div");
      wrap.className = "card-media";
      const image = document.createElement("img");
      const url = URL.createObjectURL(item.blob);
      objectUrls.push(url);
      image.src = url;
      image.alt = item.title || "图片资料";
      image.loading = "lazy";
      wrap.appendChild(image);
      card.appendChild(wrap);
    } else if (item.type === "video" && item.blob instanceof Blob) {
      const wrap = document.createElement("div");
      wrap.className = "card-media";
      const video = document.createElement("video");
      const url = URL.createObjectURL(item.blob);
      objectUrls.push(url);
      video.src = url;
      video.controls = true;
      video.playsInline = true;
      video.preload = "metadata";
      wrap.appendChild(video);
      card.appendChild(wrap);
    } else if (item.type === "file" && item.blob instanceof Blob) {
      const wrap = document.createElement("div");
      wrap.className = "card-media";
      const link = document.createElement("a");
      const url = URL.createObjectURL(item.blob);
      objectUrls.push(url);
      link.className = "file-link";
      link.href = url;
      link.download = item.fileName || "下载文件";
      link.textContent = "⬇ 下载 " + (item.fileName || "附件");
      wrap.appendChild(link);
      card.appendChild(wrap);
    }

    if (item.content) {
      const content = document.createElement("p");
      content.className = "card-content";
      content.textContent = item.content;
      card.appendChild(content);
    }

    const tags = Array.isArray(item.tags) ? item.tags : [];
    if (tags.length) {
      const tagRow = document.createElement("div");
      tagRow.className = "tag-row";
      tags.forEach(function (tag) {
        const chip = document.createElement("span");
        chip.className = "tag";
        chip.textContent = "#" + tag;
        tagRow.appendChild(chip);
      });
      card.appendChild(tagRow);
    }

    const time = document.createElement("time");
    time.dateTime = item.createdAt || "";
    time.textContent = "添加于 " + formatDate(item.createdAt);
    card.appendChild(time);

    const footer = document.createElement("div");
    footer.className = "card-footer";
    const del = document.createElement("button");
    del.type = "button";
    del.className = "danger small";
    del.dataset.action = "delete";
    del.dataset.id = String(item.id);
    del.textContent = "删除";
    footer.appendChild(del);
    card.appendChild(footer);
    return card;
  }

  function renderList() {
    objectUrls.forEach(function (url) { URL.revokeObjectURL(url); });
    objectUrls = [];
    const list = $("itemList");
    list.replaceChildren();
    const query = $("searchInput").value.trim().toLowerCase();
    const wantedTag = $("tagFilter").value;
    const filtered = items.filter(function (item) {
      const tags = Array.isArray(item.tags) ? item.tags : [];
      if (wantedTag && !tags.includes(wantedTag)) return false;
      if (!query) return true;
      const haystack = [item.title || "", item.content || "", tags.join(" ")].join("\n").toLowerCase();
      return haystack.includes(query);
    });
    $("countBadge").textContent = filtered.length + " 条";
    $("emptyState").hidden = filtered.length > 0;
    $("emptyState").textContent = items.length === 0 ? "还没有资料，先添加一条吧。" : "没有匹配的资料。";
    filtered.forEach(function (item) { list.appendChild(buildCard(item)); });
  }

  async function refreshData() {
    try {
      items = await getAllItems();
      rebuildTagOptions();
      renderList();
    } catch (error) {
      toast("读取资料失败：" + errorMessage(error), "error");
    }
  }

  function blobToDataUrl(blob) {
    return new Promise(function (resolve, reject) {
      const reader = new FileReader();
      reader.onload = function () { resolve(String(reader.result)); };
      reader.onerror = function () { reject(reader.error || new Error("文件读取失败")); };
      reader.readAsDataURL(blob);
    });
  }

  function dataUrlToBlob(dataUrl) {
    const text = String(dataUrl || "");
    const comma = text.indexOf(",");
    if (comma < 0 || !text.slice(0, comma).includes(";base64")) throw new Error("备份中的文件数据格式不正确");
    const mimeMatch = text.slice(0, comma).match(/^data:([^;]*)/);
    const mime = mimeMatch && mimeMatch[1] ? mimeMatch[1] : "application/octet-stream";
    const binary = atob(text.slice(comma + 1));
    const bytes = new Uint8Array(binary.length);
    for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
    return new Blob([bytes], { type: mime });
  }

  async function exportBackupObject() {
    const all = await getAllItems();
    const exported = [];
    for (const item of all) {
      const copy = {
        type: item.type,
        title: item.title || "",
        summary: item.summary || "",
        content: item.content || "",
        tags: Array.isArray(item.tags) ? item.tags.slice() : [],
        createdAt: item.createdAt || ""
      };
      if (item.fileName) copy.fileName = item.fileName;
      if (item.mimeType) copy.mimeType = item.mimeType;
      if (item.blob instanceof Blob) copy.blobData = await blobToDataUrl(item.blob);
      exported.push(copy);
    }
    return {
      format: "shizhi-web-backup",
      version: 1,
      exportedAt: new Date().toISOString(),
      items: exported
    };
  }

  function fileStamp() {
    const d = new Date();
    const two = function (value) { return String(value).padStart(2, "0"); };
    return d.getFullYear() + two(d.getMonth() + 1) + two(d.getDate()) + "_" + two(d.getHours()) + two(d.getMinutes()) + two(d.getSeconds());
  }

  async function exportBackupDownload() {
    try {
      const object = await exportBackupObject();
      const blob = new Blob([JSON.stringify(object, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "拾知备份_" + fileStamp() + ".json";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(function () { URL.revokeObjectURL(url); }, 1500);
      toast("已导出 " + object.items.length + " 条资料到 JSON 备份。", "success");
    } catch (error) {
      toast("导出失败：" + errorMessage(error), "error");
    }
  }

  async function importBackupText(text) {
    let parsed;
    try {
      parsed = JSON.parse(text);
    } catch (error) {
      throw new Error("这不是有效的 JSON 文件");
    }
    if (!parsed || parsed.format !== "shizhi-web-backup" || !Array.isArray(parsed.items)) {
      throw new Error("这不是拾知网页版的 JSON 备份文件");
    }
    let added = 0;
    let skipped = 0;
    for (const raw of parsed.items) {
      if (!raw || typeof raw !== "object" || !Object.prototype.hasOwnProperty.call(TYPE_NAMES, raw.type)) {
        skipped += 1;
        continue;
      }
      const title = String(raw.title || "").trim().slice(0, 100);
      if (!title) {
        skipped += 1;
        continue;
      }
      const tags = Array.isArray(raw.tags) ? raw.tags : parseTags(raw.tags || "");
      const item = {
        type: raw.type,
        title: title,
        summary: String(raw.summary || "").slice(0, 500),
        content: String(raw.content || ""),
        tags: tags.map(function (tag) { return String(tag).trim(); }).filter(Boolean).slice(0, 20),
        createdAt: typeof raw.createdAt === "string" && raw.createdAt ? raw.createdAt : new Date().toISOString()
      };
      if (raw.fileName) item.fileName = String(raw.fileName);
      if (raw.mimeType) item.mimeType = String(raw.mimeType);
      if (typeof raw.blobData === "string" && raw.blobData.startsWith("data:")) {
        try {
          item.blob = dataUrlToBlob(raw.blobData);
          if (!item.mimeType) item.mimeType = item.blob.type;
        } catch (error) {
          skipped += 1;
          continue;
        }
      }
      if (raw.type !== "text" && !(item.blob instanceof Blob)) {
        skipped += 1;
        continue;
      }
      await addItem(item);
      added += 1;
    }
    await refreshData();
    return { added: added, skipped: skipped };
  }

  async function handleImportFile(event) {
    const file = event.target.files && event.target.files[0];
    if (!file) return;
    try {
      const text = await file.text();
      const result = await importBackupText(text);
      toast("导入完成：新增 " + result.added + " 条" + (result.skipped ? "，跳过 " + result.skipped + " 条无效记录。" : "。"), result.added ? "success" : "warn");
    } catch (error) {
      toast("导入失败：" + errorMessage(error), "error");
    } finally {
      event.target.value = "";
    }
  }

  function updateFormForType() {
    const type = $("itemType").value;
    const binary = type !== "text";
    $("fileField").hidden = !binary;
    $("itemFile").required = binary;
    $("itemContent").required = !binary;
    if (type === "image") $("itemFile").accept = "image/*";
    else if (type === "video") $("itemFile").accept = "video/*";
    else $("itemFile").accept = "";
    $("itemContent").placeholder = type === "text" ? "文本资料的正文。" : "图片 / 文件 / 视频的说明（可选）。";
  }

  async function handleAddSubmit(event) {
    event.preventDefault();
    const type = $("itemType").value;
    const title = $("itemTitle").value.trim();
    const content = $("itemContent").value.trim();
    const summary = $("itemSummary").value.trim();
    const tags = parseTags($("itemTags").value);
    const file = $("itemFile").files && $("itemFile").files[0];
    if (!title) {
      toast("请填写标题。", "warn");
      $("itemTitle").focus();
      return;
    }
    if (type === "text" && !content) {
      toast("文本资料需要填写正文。", "warn");
      $("itemContent").focus();
      return;
    }
    if (type !== "text" && !file) {
      toast("请选择要添加的" + (TYPE_NAMES[type] || "文件") + "文件。", "warn");
      return;
    }
    const item = {
      type: type,
      title: title.slice(0, 100),
      summary: summary.slice(0, 500),
      content: content,
      tags: tags,
      createdAt: new Date().toISOString()
    };
    if (type !== "text") {
      item.fileName = file.name;
      item.mimeType = file.type || "";
      item.blob = file;
    }
    try {
      await addItem(item);
      $("addForm").reset();
      updateFormForType();
      $("searchInput").value = "";
      $("tagFilter").value = "";
      await refreshData();
      toast("已添加到浏览器本地资料库。", "success");
    } catch (error) {
      toast("添加失败：" + errorMessage(error), "error");
    }
  }

  async function handleAiOrganize() {
    const text = $("itemContent").value.trim();
    if (!text) {
      toast("请先在正文 / 说明里输入文字，再用 AI 整理。", "warn");
      return;
    }
    const settings = loadSettings();
    if (!settings.apiKey) {
      fillOrganized(localOrganize(text));
      toast("没有配置 AI API Key，已用本地关键词规则整理。", "warn");
      return;
    }
    const button = $("aiOrganizeBtn");
    button.disabled = true;
    const controller = new AbortController();
    const timer = setTimeout(function () { controller.abort(); }, 30000);
    try {
      const endpoint = chatEndpoint(settings);
      if (!endpoint) throw new Error("请先在设置里填写 API Base URL");
      const response = await fetch(endpoint, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Authorization": "Bearer " + settings.apiKey
        },
        signal: controller.signal,
        body: JSON.stringify({
          model: settings.model || (settings.apiProvider === "deepseek" ? "deepseek-flash" : ""),
          messages: [
            { role: "system", content: "你是学习资料整理助手，只输出合法 JSON，格式：{\"title\":\"...\",\"summary\":\"...\",\"tags\":[\"...\"]}。" },
            { role: "user", content: "请整理下面文字：title 不超过 20 字，summary 不超过 60 字；tags 是 0 到 3 个短标签。\n\n" + text }
          ],
          stream: false
        })
      });
      if (!response.ok) throw new Error("HTTP " + response.status);
      const data = await response.json();
      let content = data && data.choices && data.choices[0] && data.choices[0].message && data.choices[0].message.content;
      if (Array.isArray(content)) content = content.map(function (part) { return part && part.text ? part.text : ""; }).join("");
      if (typeof content !== "string" || !content.trim()) throw new Error("API 返回为空");
      content = content.trim();
      if (content.startsWith("```")) content = content.replace(/^```(?:json)?\s*/i, "").replace(/```$/i, "").trim();
      const parsed = JSON.parse(content);
      const result = {
        title: String(parsed.title || "").trim().slice(0, 100),
        summary: String(parsed.summary || "").trim().slice(0, 500),
        tags: Array.isArray(parsed.tags) ? parsed.tags.map(function (tag) { return String(tag).trim(); }).filter(Boolean).slice(0, 8) : []
      };
      if (!result.title) throw new Error("API 返回缺少标题");
      fillOrganized(result);
      toast("AI 整理完成，检查后可继续修改或直接添加。", "success");
    } catch (error) {
      fillOrganized(localOrganize(text));
      const reason = error && error.name === "AbortError" ? "请求超时" : errorMessage(error);
      toast("AI 整理失败（" + reason + "），已退回本地关键词规则整理。", "warn");
    } finally {
      clearTimeout(timer);
      button.disabled = false;
    }
  }

  function readCustomThemeInputs() {
    const values = {};
    CUSTOM_THEME_KEYS.forEach(function (key) { values[key] = $(CUSTOM_THEME_INPUT_IDS[key]).value; });
    return normalizeCustomTheme(values);
  }

  function updateCustomThemeVisibility() {
    $("customThemeFields").hidden = $("themeSelect").value !== "custom";
  }

  function previewThemeFromControls() {
    updateCustomThemeVisibility();
    applyTheme({
      theme: $("themeSelect").value,
      fontSize: $("fontSelect").value,
      customTheme: readCustomThemeInputs()
    });
  }

  function populateSettingsForm() {
    const settings = loadSettings();
    $("themeSelect").value = THEME_NAMES[settings.theme] ? settings.theme : "black";
    $("fontSelect").value = FONT_NAMES[settings.fontSize] ? settings.fontSize : "medium";
    CUSTOM_THEME_KEYS.forEach(function (key) {
      $(CUSTOM_THEME_INPUT_IDS[key]).value = settings.customTheme[key];
    });
    updateCustomThemeVisibility();
    $("apiProviderSelect").value = settings.apiProvider === "openai" ? "openai" : "deepseek";
    $("apiBaseUrlInput").value = settings.apiBaseUrl || (settings.apiProvider === "openai" ? "" : "https://api.deepseek.com");
    $("modelInput").value = settings.model || "deepseek-flash";
    $("apiKeyInput").value = "";
    $("apiKeyInput").placeholder = settings.apiKey ? "已保存（不回显）" : "sk-…";
    $("apiKeyState").textContent = settings.apiKey ? "API Key 已保存在本机浏览器（不回显）。" : "还没有保存 API Key。";
  }

  function handleSettingsSubmit(event) {
    event.preventDefault();
    const current = loadSettings();
    const theme = THEME_NAMES[$("themeSelect").value] ? $("themeSelect").value : "black";
    const fontSize = FONT_NAMES[$("fontSelect").value] ? $("fontSelect").value : "medium";
    const customTheme = readCustomThemeInputs();
    if (theme === "custom") {
      const errors = validateCustomTheme(customTheme);
      if (errors.length) {
        applyTheme(loadSettings());
        updateCustomThemeVisibility();
        toast("自定义配色不能保存：" + errors.join("；"), "error");
        return;
      }
    }
    const apiProvider = $("apiProviderSelect").value === "openai" ? "openai" : "deepseek";
    let apiBaseUrl = $("apiBaseUrlInput").value.trim().replace(/\/+$/, "");
    if (!apiBaseUrl && apiProvider === "deepseek") apiBaseUrl = "https://api.deepseek.com";
    try {
      const parsedBase = new URL(apiBaseUrl);
      if (parsedBase.protocol !== "https:" && parsedBase.protocol !== "http:") throw new Error("protocol");
    } catch (baseError) {
      toast("请填写 http:// 或 https:// 开头的 API Base URL（DeepSeek 默认 https://api.deepseek.com）。", "error");
      return;
    }
    const model = $("modelInput").value.trim() || (apiProvider === "deepseek" ? "deepseek-flash" : "");
    if (!model) {
      toast("请填写模型名（OpenAI 兼容接口的模型名由服务商提供）。", "error");
      return;
    }
    const enteredKey = $("apiKeyInput").value.trim();
    const next = {
      theme: theme,
      fontSize: fontSize,
      apiKey: enteredKey ? enteredKey : current.apiKey,
      model: model,
      apiProvider: apiProvider,
      apiBaseUrl: apiBaseUrl,
      customTheme: customTheme
    };
    try {
      saveSettings(next);
      applyTheme(next);
      populateSettingsForm();
      toast("设置已保存；API Key 不会回显。AI 接口：" + (apiProvider === "deepseek" ? "DeepSeek" : "OpenAI 兼容"), "success");
    } catch (error) {
      toast("保存设置失败：" + errorMessage(error), "error");
    }
  }

  async function handleListClick(event) {
    const target = event.target && event.target.closest ? event.target.closest("button[data-action='delete']") : null;
    if (!target) return;
    const id = Number(target.dataset.id);
    if (!window.confirm("确定删除这条资料吗？删除后无法恢复。")) return;
    try {
      await deleteItem(id);
      await refreshData();
      toast("已删除。", "success");
    } catch (error) {
      toast("删除失败：" + errorMessage(error), "error");
    }
  }

  function bindEvents() {
    $("addForm").addEventListener("submit", handleAddSubmit);
    $("itemType").addEventListener("change", updateFormForType);
    $("localOrganizeBtn").addEventListener("click", function () {
      const text = $("itemContent").value.trim();
      if (!text) {
        toast("请先在正文 / 说明里输入文字。", "warn");
        return;
      }
      fillOrganized(localOrganize(text));
      toast("已用本地关键词规则整理。", "success");
    });
    $("aiOrganizeBtn").addEventListener("click", handleAiOrganize);
    $("searchInput").addEventListener("input", renderList);
    $("tagFilter").addEventListener("change", renderList);
    $("itemList").addEventListener("click", handleListClick);
    $("exportBackupBtn").addEventListener("click", exportBackupDownload);
    $("importBackupInput").addEventListener("change", handleImportFile);
    $("settingsForm").addEventListener("submit", handleSettingsSubmit);
    $("saveCloudServerBtn").addEventListener("click", saveCloudServer);
    $("themeSelect").addEventListener("change", previewThemeFromControls);
    $("fontSelect").addEventListener("change", previewThemeFromControls);
    CUSTOM_THEME_KEYS.forEach(function (key) {
      $(CUSTOM_THEME_INPUT_IDS[key]).addEventListener("input", previewThemeFromControls);
    });
  }

  async function init() {
    applyTheme(loadSettings());
    initCloudServer();
    populateSettingsForm();
    updateFormForType();
    bindEvents();
    const currentUrl = $("currentUrl");
    if (currentUrl) currentUrl.textContent = window.location.href.split("#")[0];
    if ("serviceWorker" in navigator) {
      window.addEventListener("load", function () {
        navigator.serviceWorker.register("./sw.js").catch(function () { /* http/file 环境可能不支持，不影响离线逻辑 */ });
      });
    }
    try {
      db = await openDatabase();
      await refreshData();
    } catch (error) {
      $("emptyState").hidden = false;
      $("emptyState").textContent = "无法打开浏览器本地数据库：" + errorMessage(error) + "。请确认浏览器没有禁用站点数据，或换 Chrome/Edge 再试。";
      toast("浏览器本地数据库不可用：" + errorMessage(error), "error");
    }
  }

  /* 测试/调试可调用少量纯本地函数，不暴露设置和 API Key。 */
  window.__shizhiWeb = {
    localOrganize: localOrganize,
    getItems: function () { return items.slice(); },
    refreshData: refreshData,
    importBackupText: importBackupText,
    exportBackupObject: exportBackupObject
  };

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
