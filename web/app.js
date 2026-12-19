/* 拾知网页版：纯静态应用，数据只存浏览器 IndexedDB；无第三方依赖/CDN。 */
(function () {
  "use strict";

  const DB_NAME = "shizhi-web-db";
  const DB_VERSION = 1;
  const STORE_NAME = "items";
  const SETTINGS_KEY = "shizhi-web-settings";
  const DEFAULT_SETTINGS = {
    theme: "black",
    fontSize: "medium",
    apiKey: "",
    model: "deepseek-flash"
  };
  const THEME_NAMES = { black: "黑色", white: "白色", blue: "蓝色", green: "绿色" };
  const THEME_BG = { black: "#0f1115", white: "#ffffff", blue: "#eaf3ff", green: "#edf8f0" };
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

  function loadSettings() {
    const raw = safeLoadJson(SETTINGS_KEY, {});
    const settings = Object.assign({}, DEFAULT_SETTINGS);
    if (raw && typeof raw === "object") {
      if (Object.prototype.hasOwnProperty.call(THEME_NAMES, raw.theme)) settings.theme = raw.theme;
      if (Object.prototype.hasOwnProperty.call(FONT_NAMES, raw.fontSize)) settings.fontSize = raw.fontSize;
      if (typeof raw.apiKey === "string") settings.apiKey = raw.apiKey;
      if (typeof raw.model === "string" && raw.model.trim()) settings.model = raw.model.trim();
    }
    return settings;
  }

  function saveSettings(settings) {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
  }

  function applyTheme(settings) {
    const theme = THEME_NAMES[settings.theme] ? settings.theme : "black";
    const font = FONT_NAMES[settings.fontSize] ? settings.fontSize : "medium";
    document.documentElement.dataset.theme = theme;
    document.documentElement.dataset.font = font;
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = THEME_BG[theme] || THEME_BG.black;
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
      toast("没有配置 DeepSeek API Key，已用本地关键词规则整理。", "warn");
      return;
    }
    const button = $("aiOrganizeBtn");
    button.disabled = true;
    const controller = new AbortController();
    const timer = setTimeout(function () { controller.abort(); }, 30000);
    try {
      const response = await fetch("https://api.deepseek.com/chat/completions", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Authorization": "Bearer " + settings.apiKey
        },
        signal: controller.signal,
        body: JSON.stringify({
          model: settings.model || "deepseek-flash",
          messages: [
            { role: "system", content: "你是学习资料整理助手，只输出合法 JSON，格式：{\"title\":\"...\",\"summary\":\"...\",\"tags\":[\"...\"]}。" },
            { role: "user", content: "请整理下面文字：title 不超过 20 字，summary 不超过 60 字；tags 是 0 到 3 个短标签。\n\n" + text }
          ],
          response_format: { type: "json_object" },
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

  function populateSettingsForm() {
    const settings = loadSettings();
    $("themeSelect").value = THEME_NAMES[settings.theme] ? settings.theme : "black";
    $("fontSelect").value = FONT_NAMES[settings.fontSize] ? settings.fontSize : "medium";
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
    const model = $("modelInput").value.trim() || "deepseek-flash";
    const enteredKey = $("apiKeyInput").value.trim();
    const next = {
      theme: theme,
      fontSize: fontSize,
      apiKey: enteredKey ? enteredKey : current.apiKey,
      model: model
    };
    try {
      saveSettings(next);
      applyTheme(next);
      populateSettingsForm();
      toast("设置已保存；API Key 不会回显。", "success");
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
  }

  async function init() {
    applyTheme(loadSettings());
    populateSettingsForm();
    updateFormForType();
    bindEvents();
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
