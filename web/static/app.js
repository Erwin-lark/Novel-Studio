"use strict";
const $ = (id) => document.getElementById(id);
const all = (s) => [...document.querySelectorAll(s)];
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const base = document.querySelector('[name="studio-base"]').content;
const studioScope = document.querySelector('[name="studio-scope"]')?.content || "";

// Lucide SVG shapes. See THIRD_PARTY_NOTICES.md for licenses.
const paths = {
  select: '<circle cx="12" cy="12" r="10"/><path d="m8 12 3 3 5-6"/>',
  more: '<circle cx="12" cy="12" r="10"/><path d="M8 12h.01M12 12h.01M16 12h.01"/>',
  trash: '<path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7"/>',
  copy: '<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M15 8V3H3v12h5"/>',
  library:
    '<rect width="8" height="18" x="3" y="3" rx="1" /> <path d="M7 3v18" /> <path d="M20.4 18.9c.2.5-.1 1.1-.6 1.3l-1.9.7c-.5.2-1.1-.1-1.3-.6L11.1 5.1c-.2-.5.1-1.1.6-1.3l1.9-.7c.5-.2 1.1.1 1.3.6Z" />',
  settings:
    '<path d="M14 17H5" /> <path d="M19 7h-9" /> <circle cx="17" cy="17" r="3" /> <circle cx="7" cy="7" r="3" />',
  help: '<circle cx="12" cy="12" r="10" /> <path d="M9 9.5a3 2.5 0 0 1 6 0c0 2-2 2-3 3.5" /> <path d="M12 17h.01" />',
  clock: '<circle cx="12" cy="12" r="10" /> <path d="M12 6v6l4 2" />',
  bookmark:
    '<path d="M17 3a2 2 0 0 1 2 2v15a1 1 0 0 1-1.496.868l-4.512-2.578a2 2 0 0 0-1.984 0l-4.512 2.578A1 1 0 0 1 5 20V5a2 2 0 0 1 2-2z" />',
  arrow: '<path d="M5 12h14" /> <path d="m12 5 7 7-7 7" />',
  back: '<path d="m15 18-6-6 6-6" />',
  right: '<path d="m9 18 6-6-6-6" />',
  down: '<path d="m6 9 6 6 6-6" />',
  up: '<path d="m18 15-6-6-6 6" />',
  check: '<path d="M20 6 9 17l-5-5" />',
  close: '<path d="M18 6 6 18" /> <path d="m6 6 12 12" />',
  plus: '<path d="M5 12h14" /> <path d="M12 5v14" />',
  panel:
    '<rect width="18" height="18" x="3" y="3" rx="2" /> <path d="M9 3v18" />',
  undo: '<path d="M9 14 4 9l5-5" /> <path d="M4 9h10.5a5.5 5.5 0 0 1 5.5 5.5 5.5 5.5 0 0 1-5.5 5.5H11" />',
  redo: '<path d="m15 14 5-5-5-5" /> <path d="M20 9H9.5A5.5 5.5 0 0 0 4 14.5 5.5 5.5 0 0 0 9.5 20H13" />',
  upload:
    '<path d="M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z" /> <path d="M14 2v5a1 1 0 0 0 1 1h5" /> <path d="M12 12v6" /> <path d="m15 15-3-3-3 3" />',
  cloud:
    '<path d="m17 15-5.5 5.5L9 18" /> <path d="M5.516 16.07A7 7 0 1 1 15.71 8h1.79a4.5 4.5 0 0 1 3.501 7.327" />',
  tree: '<path d="M8 5h13" /> <path d="M13 12h8" /> <path d="M13 19h8" /> <path d="M3 10a2 2 0 0 0 2 2h3" /> <path d="M3 5v12a2 2 0 0 0 2 2h3" />',
  list: '<path d="M3 5h.01" /> <path d="M3 12h.01" /> <path d="M3 19h.01" /> <path d="M8 5h13" /> <path d="M8 12h13" /> <path d="M8 19h13" />',
  grid: '<rect width="7" height="7" x="3" y="3" rx="1" /> <rect width="7" height="7" x="14" y="3" rx="1" /> <rect width="7" height="7" x="14" y="14" rx="1" /> <rect width="7" height="7" x="3" y="14" rx="1" />',
  link: '<path d="m11 6 1.5-1.5a5 5 0 0 1 8.415 3.51A5 5 0 0 1 19.5 11.5L18 13" /> <path d="m13 18-1.5 1.5a5 5 0 0 1-8.415-3.51A5 5 0 0 1 4.5 12.5L6 11" /> <path d="m9 15 6-6" />',
  globe:
    '<circle cx="12" cy="12" r="10" /> <path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20" /> <path d="M2 12h20" />',
  edit: '<path d="M13 21h8" /> <path d="m15 5 4 4" /> <path d="M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z" />',
  book: '<path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H19a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H6.5a1 1 0 0 1 0-5H20" />',
  spark:
    '<path d="M11.017 2.814a1 1 0 0 1 1.966 0l1.051 5.558a2 2 0 0 0 1.594 1.594l5.558 1.051a1 1 0 0 1 0 1.966l-5.558 1.051a2 2 0 0 0-1.594 1.594l-1.051 5.558a1 1 0 0 1-1.966 0l-1.051-5.558a2 2 0 0 0-1.594-1.594l-5.558-1.051a1 1 0 0 1 0-1.966l5.558-1.051a2 2 0 0 0 1.594-1.594z" /> <path d="M20 2v4" /> <path d="M22 4h-4" /> <circle cx="4" cy="20" r="2" />',
  type: '<path d="M12 4v16" /> <path d="M4 7V5a1 1 0 0 1 1-1h14a1 1 0 0 1 1 1v2" /> <path d="M9 20h6" />',
  send: '<path d="M22 12H6" /> <path d="M3.1 5.43a1 1 0 0 1 1.28-1.35l17 7a1 1 0 0 1 0 1.84l-17 7a1 1 0 0 1-1.28-1.35l2.5-5.28a3 3 0 0 0 0-2.58z" />',
  scissors:
    '<circle cx="6" cy="6" r="3" /> <path d="M8.12 8.12 12 12" /> <path d="M20 4 8.12 15.88" /> <circle cx="6" cy="18" r="3" /> <path d="M14.8 14.8 20 20" />',
  download:
    '<path d="M12 15V3" /> <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" /> <path d="m7 10 5 5 5-5" />',
  save: '<path d="M15.2 3a2 2 0 0 1 1.4.6l3.8 3.8a2 2 0 0 1 .6 1.4V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z" /> <path d="M17 21v-7a1 1 0 0 0-1-1H8a1 1 0 0 0-1 1v7" /> <path d="M7 3v4a1 1 0 0 0 1 1h7" />',
  eye: '<path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0" /> <circle cx="12" cy="12" r="3" />',
  search: '<path d="m21 21-4.34-4.34" /> <circle cx="11" cy="11" r="8" />',
};
const icon = (name) =>
  `<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${paths[name]}</svg>`;
all("[data-icon]").forEach((b) => {
  b.insertAdjacentHTML("afterbegin", icon(b.dataset.icon));
  if (b.title) b.setAttribute("aria-label", b.title);
});
const button = (doit, label, cls = "border") =>
  `<button type="button" data-do="${doit}" class="${cls}">${label}</button>`;
const option = (value, label, current) =>
  `<option value="${esc(value)}" ${current === value ? "selected" : ""}>${esc(label)}</option>`;
const field = (label, id, value = "", type = "text") =>
  `<label>${label}<input type="${type}" id="${id}" value="${esc(value)}" autocomplete="off"></label>`;

const small = matchMedia(window.webkit?.messageHandlers?.studio
  ? "(max-width: 720px)" : "(max-width: 1050px)");
let state,
  current,
  chapter,
  proposal,
  settings,
  conversation = [],
  chatSession,
  selection,
  selectedLine,
  job,
  picker,
  clock,
  toastTimer,
  writing,
  draftRequest,
  books = [],
  shelfBooks = [],
  shelfAnchor = null,
  shelfRangeBase = null,
  shelfSelection = new Set(),
  flattened = [],
  dirty = false,
  draft = false,
  mode = null,
  preview = false,
  generation = 0,
  turn,
  dialogVersion = 0,
  origin,
  drawerOrigin,
  actionBusy = false,
  composing = false,
  planDraft,
  suspended;
let pendingShelfDelete = [],
  pendingShelfRestore = [],
  deletedBooks = [];
const folded = new Set(),
  panelNames = { agent: "Agent", style: "排版", info: "书籍信息" };
const project = (path) => "/projects/" + state.id + (path ? "/" + path : "");
const nodeById = (id) => flattened.find((n) => n.id === id),
  node = () => nodeById(current);
const chapters = () => flattened.filter((n) => n.enabled && n.segments.length);
const actionEl = (name, container = document) =>
  container.querySelector('[data-do="' + name + '"]');
const pressed = (name, value) =>
  actionEl(name).setAttribute("aria-pressed", String(value));
function notify(message) {
  if ($("modal").open) {
    $("warning").textContent = message;
    return;
  }
  clearNotice();
  const toast = $("toast");
  if ($("drawer").open)
    $("drawer").firstElementChild.querySelector(".bar").after(toast);
  else if (mode === "agent" && state) $("chat").before(toast);
  else if (state) $("paper").before(toast);
  else $("shelf").before(toast);
  toast.hidden = false;
  toast.textContent = message;
  toastTimer = setTimeout(clearNotice, 3800);
}
function clearNotice() {
  clearTimeout(toastTimer);
  $("toast").hidden = true;
  $("toast").textContent = "";
}
function error(e) {
  if ($("saveError").hidden || $("modal").open || $("drawer").open)
    notify(e.message || String(e));
}
async function api(path, body, format = "json", signal) {
  // WKURLSchemeTask omits file-backed request bodies. Pass owned bytes on desktop.
  let payload = body instanceof File ? body : JSON.stringify(body);
  if (body instanceof File && location.protocol === "studio:") {
    if (body.size > 350 * 1024 * 1024) throw Error("文件过大，请分批导入。");
    payload = await body.arrayBuffer();
  }
  const options =
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "X-Studio-Request": "1" },
          body: payload,
        };
  const response = await fetch(base + "/api" + path, { ...options, signal });
  if (!response.ok)
  {
    const failure = await response.json();
    const perBook = (failure.results || []).map((item) => item.error && `${item.id.slice(0, 8)}：${item.error}`).filter(Boolean);
    throw Object.assign(Error([failure.error || "操作失败，请重试", ...perBook].join("\n")), {results: failure.results});
  }
  return format === "blob" ? response.blob() : response.json();
}
function modal(title, html, big = false) {
  clearTimeout(clock);
  clearNotice();
  const dialog = $("modal");
  if (!dialog.open) {
    origin = document.activeElement;
    if ($("drawer").open) {
      suspended = {
        id: $("drawer").firstElementChild.id,
        opener: drawerOrigin,
      };
      closeDrawer();
    }
  }
  dialog.classList.toggle("big", big);
  $("caption").textContent = title;
  $("settingsStatus").textContent = "";
  $("warning").textContent = "";
  $("dialogbody").innerHTML = html;
  if (!dialog.open) dialog.showModal();
  $("dialogbody").scrollTop = 0;
  ($("dialogbody").querySelector("[autofocus]") || $("caption")).focus();
  return ++dialogVersion;
}
function dismiss() {
  if (!$("modal").open) return;
  if (binding?.saving || shelfBatch?.writing) return;
  shelfBatch = null;
  pendingSingleExport = null;
  selectedLine = selection;
  if (binding) endBinding();
  if (transfer) endTransfer();
  ++dialogVersion;
  clearTimeout(clock);
  $("modal").close();
  $("dialogbody").replaceChildren();
  if (suspended && small.matches && state)
    openDrawer(suspended.id, suspended.opener);
  suspended = null;
  if (origin?.isConnected && origin.getClientRects().length)
    origin.focus({ preventScroll: true });
  else (state ? $("page") : $("libraryTitle")).focus({ preventScroll: true });
  origin = null;
}
$("modal").oncancel = (e) => {
  e.preventDefault();
  dismiss();
};
function pick(accept, action, multiple = false) {
  picker = action;
  $("picker").multiple = multiple;
  $("picker").value = "";
  $("picker").accept = accept;
  $("picker").click();
}
$("picker").onchange = () => {
  const files = [...$("picker").files];
  if (files.length && picker) perform(() => picker($("picker").multiple ? files : files[0]));
};
// Only opaque project / chapter identifiers are remembered in this browser.
function bookmark(id, value) {
  try {
    const key = base + "/bookmark/" + id;
    if (value) sessionStorage.setItem(key, value);
    return sessionStorage.getItem(key);
  } catch {
    return null;
  }
}
// The ornamental jacket is a shelf placeholder. It is never written to the book.
function cover(b) {
  if (b.cover)
    return `<img class="cover" alt="" loading="lazy" src="${base}/api/projects/${esc(b.id)}/cover?r=${b.revision}">`;
  const seed = [...b.title].reduce(
    (total, ch) => ((total * 31) % 997) + ch.codePointAt(0),
    0,
  );
  const pattern = seed % 5,
    arcs = Array.from({ length: 19 }, (_, i) => {
      const y = 162 + 5 * i;
      switch (pattern) {
        case 0:
          return `<path d="M-10 ${y + 32}L62 ${y - 12} 96 ${y + 10} 126 ${y - 15} 200 ${y + 27}"/>`;
        case 1:
          return `<ellipse cx="${70 + i * 2}" cy="250" rx="${28 + i * 6}" ry="${25 + i * 4.5}"/>`;
        case 2:
          return `<path d="M${-90 + i * 13} 250L${102 + i * 6} 150"/>`;
        case 3:
          return `<path d="M-10 ${y + 18} Q56 ${y - 37 + i * 2} 100 ${y + 5} T206 ${y - 24}"/>`;
        default:
          return `<path d="M${86 + i * 5} ${y - 17}H-8 M${106 + i * 5} ${y - 17}H188"/>`;
      }
    }).join("");
  return `<div class="cover tone${(seed + b.title.length) % 7}" aria-hidden="true"><strong>${esc(b.title)}</strong><svg viewBox="0 0 180 248" preserveAspectRatio="none"><circle cx="${pattern === 0 ? 85 : 126}" cy="${pattern === 0 ? 137 : 151}" r="${pattern === 4 ? 33 : 17}" fill="currentColor" opacity=".78"/><g fill="none" stroke="currentColor" stroke-width="1" opacity=".66">${arcs}</g></svg></div>`;
}
function shelf() {
  const query = $("search").value.trim().toLowerCase();
  shelfBooks = books.filter((b) =>
    (b.title + " " + b.author).toLowerCase().includes(query),
  );
  if ($("sort").value === "title")
    shelfBooks.sort((a, b) => a.title.localeCompare(b.title, "zh"));
  shelfAnchor = null;
  shelfSelection = new Set(shelfBooks.filter((b) => shelfSelection.has(b.id)).map((b) => b.id));
  $("libraryTitle").textContent = query ? "搜索结果" : "我的书架";
  const list = $("shelf").classList.contains("list");
  const heading = list ? `<div class="bookColumns"><span></span><span>书名</span><span>作者</span><span>章节</span><span>上次编辑</span></div>` : "";
  const rows = shelfBooks.map((b) => {
    const author = esc(b.author || "未填写作者");
    const date = new Date(b.updated);
    const image = list && !b.cover ? icon("book") : cover(b);
    const time = date.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });
    return `<button class="book" data-id="${esc(b.id)}" title="${esc(b.title)} · ${author}">
      <span class="art" aria-hidden="true">${image}<span class="shelfMark">${icon("check")}</span></span>
      <strong>${esc(b.title)}</strong><small>${author}</small><small>${b.chapters} 章</small>
      <time datetime="${esc(b.updated)}">${date.toLocaleDateString("zh-CN")} ${time}</time></button>`;
  }).join("");
  const empty = books.length ? "没有匹配的书籍，试试其他书名或作者" : "拖入 TXT、EPUB 或项目备份，或点「导入」选择文件";
  $("shelf").innerHTML = heading + (rows || `<p class="empty">${empty}</p>`);
  updateCount();
}
function updateCount() {
  for (const row of $("shelf").querySelectorAll(".book"))
    row.setAttribute("aria-pressed", String(shelfSelection.has(row.dataset.id)));
  const count = shelfSelection.size;
  $("selectedCount").textContent = count ? `已选 ${count} 本，共 ${shelfBooks.length} 本` : `${shelfBooks.length} 本书`;
  $("menuCount").textContent = count ? "已选 " + count + " 本" : "";
  $("selectBooks").disabled = !shelfBooks.length;
  actionEl("shelfOpen").disabled = count !== 1;
  actionEl("shelfClear").disabled = actionEl("shelfDelete").disabled = !count;
  actionEl("shelfExport").disabled = actionBusy || !count;
}
function selectBook(row, event) {
  const id = row.dataset.id;
  const touch = event.pointerType === "touch" || (!event.pointerType && matchMedia("(pointer: coarse)").matches);
  const toggle = event.metaKey || event.ctrlKey || touch || event.target.closest(".art") || !event.detail;
  if (event.shiftKey && shelfAnchor) {
    const start = shelfBooks.findIndex((b) => b.id === shelfAnchor);
    const end = shelfBooks.findIndex((b) => b.id === id);
    // Keep noncontiguous picks while extending or shrinking the current range.
    shelfRangeBase ??= new Set(shelfSelection);
    shelfSelection = new Set(shelfRangeBase);
    for (const b of shelfBooks.slice(Math.min(start, end), Math.max(start, end) + 1))
      shelfSelection.add(b.id);
  } else {
    if (!toggle) shelfSelection.clear();
    if (shelfSelection.has(id)) shelfSelection.delete(id);
    else shelfSelection.add(id);
    shelfAnchor = id;
    shelfRangeBase = null;
  }
  updateCount();
}
function closeShelfMenu(restoreFocus = false) {
  const popup = document.querySelector(".shelfMenu:not([hidden])");
  if (!popup) return;
  popup.hidden = true;
  const trigger = popup.previousElementSibling;
  trigger.setAttribute("aria-expanded", "false");
  if (restoreFocus) trigger.focus();
}
const narrowShelf = matchMedia("(max-width: 799px)");
function showShelfSidebar(show) {
  $("shelfSidebar").hidden = !show;
  actionEl("shelfSidebar").setAttribute("aria-expanded", String(show));
}
narrowShelf.onchange = () => showShelfSidebar(!narrowShelf.matches);
showShelfSidebar(!narrowShelf.matches);
async function openShelfAgent(id) {
  await open(await api("/projects/" + id));
  await changePane("agent");
}
function chooseShelfAgent() {
  const targets = shelfSelection.size ? shelfBooks.filter((b) => shelfSelection.has(b.id)) : shelfBooks;
  if (shelfSelection.size === 1) return openShelfAgent(targets[0].id);
  if (!targets.length)
    return modal("选择一本书使用 Agent", `<p>请先导入书籍或清空搜索。</p><div class="actions">${button("dismiss", "返回书架")}${button("agentImport", "导入", "primary")}</div>`);
  const choices = targets.map((b, i) => option(b.id, `${i + 1}. ${b.title} · ${b.author || "未填写作者"} · ${b.chapters} 章`));
  modal("选择一本书使用 Agent", `<label>目标书籍<select id="agentBook">${choices.join("")}</select></label>
    <div class="actions">${button("dismiss", "取消")}${button("startShelfAgent", "开始对话", "primary")}</div>`);
}
let shelfBatch;
let pendingSingleExport = null;
const nativeExport = window.webkit?.messageHandlers?.batchExport;
const nativeSingleExport = window.webkit?.messageHandlers?.singleExport;
const nativeExportLocation = window.webkit?.messageHandlers?.exportLocation;
const webDirSupported = () => !nativeExportLocation && typeof window.showDirectoryPicker === "function";
const exportFolderKey = () => `${base || "/"}:${studioScope}`;
let exportFolderState = {supported: false, status: "unsupported", name: "", path: "", reason: ""};
let webExportHandle = null;

function openExportDB() {
  return new Promise((resolve, reject) => {
    if (typeof indexedDB === "undefined") return reject(Error("unavailable"));
    const req = indexedDB.open("novel-studio-preferences", 1);
    req.onupgradeneeded = () => {
      if (!req.result.objectStoreNames.contains("export-folders")) {
        req.result.createObjectStore("export-folders");
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error || Error("indexeddb"));
  });
}

async function readWebExportRecord() {
  try {
    const db = await openExportDB();
    return await new Promise((resolve, reject) => {
      const tx = db.transaction("export-folders", "readonly");
      const req = tx.objectStore("export-folders").get(exportFolderKey());
      req.onsuccess = () => resolve(req.result || (webExportHandle ? {handle: webExportHandle, name: webExportHandle.name || ""} : null));
      req.onerror = () => reject(req.error);
      tx.oncomplete = () => db.close();
      tx.onabort = () => db.close();
    });
  } catch {
    return webExportHandle ? {handle: webExportHandle, name: webExportHandle.name} : null;
  }
}

async function saveWebExportRecord(handle) {
  webExportHandle = handle;
  try {
    const db = await openExportDB();
    await new Promise((resolve, reject) => {
      const tx = db.transaction("export-folders", "readwrite");
      tx.objectStore("export-folders").put({handle, name: handle.name || ""}, exportFolderKey());
      tx.oncomplete = () => { db.close(); resolve(); };
      tx.onerror = () => { db.close(); reject(tx.error); };
      tx.onabort = () => { db.close(); reject(tx.error); };
    });
  } catch {
    // Keep handle in memory for this session if IndexedDB is restricted.
  }
}

async function deleteWebExportRecord() {
  webExportHandle = null;
  try {
    const db = await openExportDB();
    await new Promise((resolve, reject) => {
      const tx = db.transaction("export-folders", "readwrite");
      tx.objectStore("export-folders").delete(exportFolderKey());
      tx.oncomplete = () => { db.close(); resolve(); };
      tx.onerror = () => { db.close(); reject(tx.error); };
      tx.onabort = () => { db.close(); reject(tx.error); };
    });
  } catch {}
}

function sanitizeExportFilename(raw, fallback = "book.epub") {
  const leaf = String(raw || "").split(/[\\/]/).pop() || "";
  const dot = leaf.lastIndexOf(".");
  const ext = dot > 0 ? leaf.slice(dot) : (fallback.includes(".") ? fallback.slice(fallback.lastIndexOf(".")) : "");
  const rawStem = dot > 0 ? leaf.slice(0, dot) : leaf;
  const stem = rawStem.replace(/[\\/:*?"<>|\x00-\x1f\x7f]/g, "_").trim();
  const baseName = stem ? stem.slice(0, 180) : fallback.slice(0, fallback.lastIndexOf(".") || fallback.length);
  return baseName + ext;
}

async function probeWebDirectoryWrite(handle) {
  const probe = `.novel-studio-access-${requestId()}.tmp`;
  try {
    const fh = await handle.getFileHandle(probe, {create: true});
    const writer = await fh.createWritable();
    await writer.write(new Uint8Array(0));
    await writer.close();
    await handle.removeEntry(probe);
  } catch {
    try { await handle.removeEntry(probe); } catch {}
    throw Error("无法写入所选文件夹，请授予读写权限或选择其他可写文件夹。");
  }
}

async function writeBlobToWebDirectory(handle, blob, preferredName) {
  const safe = sanitizeExportFilename(preferredName, preferredName.endsWith(".zip") ? "书架批量导出.zip" : "book.epub");
  const dot = safe.lastIndexOf(".");
  const stem = dot > 0 ? safe.slice(0, dot) : safe;
  const ext = dot > 0 ? safe.slice(dot) : "";
  let candidate = safe;
  for (let index = 2; ; index++) {
    let exists = false;
    try {
      await handle.getFileHandle(candidate);
      exists = true;
    } catch (e) {
      if (e?.name !== "NotFoundError") throw e;
    }
    if (!exists) break;
    candidate = `${stem} (${index})${ext}`;
  }
  const fileHandle = await handle.getFileHandle(candidate, {create: true});
  const writer = await fileHandle.createWritable();
  try {
    await writer.write(blob);
    await writer.close();
  } catch (e) {
    try { await writer.abort(); } catch {}
    throw e;
  }
  return candidate;
}

async function refreshExportFolder() {
  if (nativeExportLocation) {
    try {
      exportFolderState = await nativeExportLocation.postMessage({action: "status"});
    } catch (e) {
      exportFolderState = {supported: true, status: "invalid", name: "", path: "", reason: e.message || "无法读取默认导出位置。"};
    }
    return exportFolderState;
  }
  if (!webDirSupported()) {
    webExportHandle = null;
    exportFolderState = {supported: false, status: "unsupported", name: "", path: "", reason: ""};
    return exportFolderState;
  }
  const record = await readWebExportRecord();
  if (!record?.handle) {
    webExportHandle = null;
    exportFolderState = {supported: true, status: "unset", name: "", path: "", reason: ""};
    return exportFolderState;
  }
  webExportHandle = record.handle;
  const name = record.handle.name || record.name || "已选文件夹";
  try {
    const perm = typeof record.handle.queryPermission === "function"
      ? await record.handle.queryPermission({mode: "readwrite"})
      : "granted";
    if (perm === "granted") {
      exportFolderState = {supported: true, status: "ready", name, path: "", reason: ""};
    } else if (perm === "prompt") {
      exportFolderState = {supported: true, status: "prompt", name, path: "", reason: "需要重新授予该文件夹的读写权限。"};
    } else {
      exportFolderState = {supported: true, status: "invalid", name, path: "", reason: "该文件夹的读写权限已被拒绝或失效，请重新选择。"};
    }
  } catch {
    exportFolderState = {supported: true, status: "invalid", name, path: "", reason: "原默认导出文件夹已不可用，请重新选择。"};
  }
  return exportFolderState;
}

async function chooseExportFolder() {
  if (nativeExportLocation) {
    const res = await nativeExportLocation.postMessage({action: "choose"});
    exportFolderState = res.state || await refreshExportFolder();
    if (res.cancelled) return {cancelled: true, state: exportFolderState};
    if (res.error) return {cancelled: false, error: res.error, state: exportFolderState};
    return {cancelled: false, state: exportFolderState};
  }
  if (!webDirSupported()) {
    return {cancelled: false, error: "当前浏览器不支持选择本地文件夹授权。", state: exportFolderState};
  }
  let handle;
  try {
    handle = await window.showDirectoryPicker({id: "novel-studio-export", mode: "readwrite"});
  } catch (e) {
    if (e?.name === "AbortError") return {cancelled: true, state: exportFolderState};
    return {cancelled: false, error: "未能打开文件夹选择器或未获得权限，已保留原有设置。", state: exportFolderState};
  }
  try {
    let perm = typeof handle.queryPermission === "function"
      ? await handle.queryPermission({mode: "readwrite"})
      : "granted";
    if (perm !== "granted" && typeof handle.requestPermission === "function") {
      perm = await handle.requestPermission({mode: "readwrite"});
    }
    if (perm !== "granted") {
      return {cancelled: false, error: "未获得所选文件夹的读写权限，已保留原有设置。", state: exportFolderState};
    }
    await probeWebDirectoryWrite(handle);
    await saveWebExportRecord(handle);
    exportFolderState = {supported: true, status: "ready", name: handle.name || "已选文件夹", path: "", reason: ""};
    return {cancelled: false, state: exportFolderState};
  } catch (e) {
    return {cancelled: false, error: (e?.message || "无法写入所选文件夹。") + " 已保留原有设置。", state: exportFolderState};
  }
}

async function reauthorizeWebExportFolder() {
  if (!webExportHandle || !webDirSupported()) return {ok: false, error: "原默认导出位置不可用，请重新选择。"};
  try {
    const perm = typeof webExportHandle.requestPermission === "function"
      ? await webExportHandle.requestPermission({mode: "readwrite"})
      : "granted";
    if (perm !== "granted") {
      await refreshExportFolder();
      return {ok: false, error: "未获得所选文件夹的读写权限，已保留原有设置。"};
    }
    await probeWebDirectoryWrite(webExportHandle);
    exportFolderState = {supported: true, status: "ready", name: webExportHandle.name || "已选文件夹", path: "", reason: ""};
    return {ok: true, state: exportFolderState};
  } catch (e) {
    exportFolderState = {
      supported: true, status: "invalid", name: webExportHandle.name || "原默认导出位置",
      path: "", reason: e?.message || "无法读写原默认导出文件夹，请重新选择。",
    };
    return {ok: false, error: exportFolderState.reason};
  }
}

async function clearExportFolder() {
  if (nativeExportLocation) {
    exportFolderState = await nativeExportLocation.postMessage({action: "clear"});
    return exportFolderState;
  }
  await deleteWebExportRecord();
  exportFolderState = webDirSupported()
    ? {supported: true, status: "unset", name: "", path: "", reason: ""}
    : {supported: false, status: "unsupported", name: "", path: "", reason: ""};
  return exportFolderState;
}

function exportLocationHint(inBatch = false) {
  const f = exportFolderState;
  if (!f.supported || f.status === "unset") return "";
  if (f.status === "ready") {
    return `<p class="muted exportHint">默认导出位置：<strong>${esc(f.name)}</strong>${f.path ? `（${esc(f.path)}）` : ""} · 同名文件自动编号，不覆盖已有文件</p>`;
  }
  if (f.status === "prompt") {
    return `<p class="muted exportHint">默认导出位置：<strong>${esc(f.name)}</strong> · 点击导出时将请求浏览器授予读写权限</p>`;
  }
  return `<p class="danger exportHint">默认导出位置不可用（${esc(f.name || "已保存位置")}）：${esc(f.reason)}${inBatch ? "" : " " + button("singleChooseDefaultFromReview", "重新选择")}</p>`;
}

async function exportShelf(ids = shelfBooks.filter(b => shelfSelection.has(b.id)).map(b => b.id)) {
  if (!ids.length) return;
  if (!nativeExport && ids.length > 100) throw Error("每次最多导出 100 本书。");
  const token = modal("批量导出", '<p role="status">正在检查所选书籍的版本…</p>');
  const items = ids.map(id => ({id, title: books.find(b => b.id === id)?.title || id}));
  shelfBatch = {items, folderIssue: false};
  try {
    await Promise.all([refreshBatch(items), refreshExportFolder()]);
    if (token !== dialogVersion) return;
    if (items.every(b => b.export_status === "ready") &&
        !["prompt", "invalid"].includes(exportFolderState.status)) {
      return writeBatch("default");
    }
    showBatch();
  } catch (e) {
    if (token === dialogVersion) showBatch(e.message);
  }
}

async function refreshBatch(items) {
  const selected = items.filter(b => !b.saved);
  const latest = await api("/projects/export-status", {ids: selected.map(b => b.id)});
  const byId = new Map(latest.map(book => [book.id, book]));
  for (const item of selected) {
    const book = byId.get(item.id);
    if (!book || book.error) {
      item.export_status = null;
      item.error = book?.error || "未收到版本信息，请重新检查。";
    } else {
      if (!item.export_status) item.error = "";
      Object.assign(item, book);
    }
  }
}

function showBatch(message = "", tone = "danger") {
  const {items, folderIssue, lastFolder, lastZipName} = shelfBatch;
  const remaining = items.filter(b => !b.saved);
  const done = items.length - remaining.length;
  const ready = remaining.filter(b => b.export_status === "ready");
  const retry = ready.some(b => b.error);
  const unreadable = remaining.filter(b => !b.export_status);
  const pending = remaining.filter(b => b.export_status && b.export_status !== "ready");
  const doneNote = nativeExport
    ? `已保存 ${done} 本 EPUB${lastFolder ? `（文件夹：${lastFolder}）` : ""}`
    : (lastFolder && lastZipName
      ? `已保存 ${done} 本 EPUB 到「${lastFolder}」：${lastZipName}`
      : `已生成 ${done} 本 EPUB，请在浏览器下载中查看 ZIP`);
  const summary = [
    done && doneNote,
    ready.length && `${retry ? "可重试" : "可导出"} ${ready.length} 本`,
    pending.length && `待核对 ${pending.length} 本`,
    unreadable.length && `无法读取 ${unreadable.length} 本`,
  ].filter(Boolean).join(" · ");
  const reason = {ready: "已确认", changed: "确认后书稿有改动，需重新核对", pending: "当前版本尚未确认"};
  const rows = items.map((book, index) => {
    const {id, title, revision, export_status: status, saved, error} = book;
    const review = !saved && status && status !== "ready";
    return `<li class="batchBook"><div><strong>${esc(title)}</strong>
      <small>${esc(book.author || "未填写作者")} · ${esc(id.slice(0, 8))}${revision === undefined ? "" : ` · 修订版 ${revision}`}</small>
      ${saved ? `<span class="success">${nativeExport || lastFolder ? "已保存" : "已生成"} · ${esc(saved)}</span>` : reason[status] || ""}
      ${error ? `<span class="danger">${esc(error)}</span>` : ""}</div>
      ${review ? `<button class="border" data-do="batchReview" data-index="${index}" aria-label="核对《${esc(title)}》">核对</button>` : ""}</li>`;
  });
  let title = "批量导出";
  if (!remaining.length) title = "批量导出完成";
  else if (remaining.some(b => b.error) || folderIssue) title = done ? "部分导出成功" : "批量导出未完成";
  const hasDefault = exportFolderState.supported && exportFolderState.status !== "unset";
  const showRechoose = (folderIssue || exportFolderState.status === "invalid") && exportFolderState.supported;
  const primaryLabel = exportFolderState.status === "prompt"
    ? `授权并导出 ${ready.length} 本`
    : `${retry ? "重试导出" : pending.length ? "先导出已确认的" : "导出"} ${ready.length} 本`;
  const alertText = message && !(exportFolderState.status === "invalid" && message === exportFolderState.reason) ? message : "";
  modal(title, `<p role="status">${esc(summary)}</p>
    ${exportLocationHint(true)}
    ${alertText ? `<p role="${tone === "danger" ? "alert" : "status"}" class="${esc(tone)}">${esc(alertText)}</p>` : ""}
    ${pending.length ? '<p class="muted">核对每本书的目录、来源和检查结果，再确认当前版本。采集时的校对仅用于加入书稿。</p>' : ""}
    <ul class="batchBooks">${rows.join("")}</ul>
    <div class="actions">${button("dismiss", "返回书架")}
      ${unreadable.length ? button("batchRefresh", "重新检查") : ""}
      ${showRechoose ? button("batchChooseDefault", "重新选择默认位置") : ""}
      ${ready.length && hasDefault ? button("batchWriteChoose", nativeExport ? "另选文件夹导出" : "改用浏览器下载") : ""}
      ${ready.length ? button("batchWrite", primaryLabel, "primary") : ""}
    </div>`);
}

async function reviewBatchBook(item) {
  const token = modal("核对书稿", '<p role="status">正在核对目录、引用和资源…</p>');
  const path = "/projects/" + item.id;
  try {
    const [book, report] = await Promise.all([api(path), api(path + "/report")]);
    if (token !== dialogVersion) return;
    if (book.revision !== report.revision) throw Error("书稿已更新，请重新核对。");
    item.revision = report.revision;
    item.title = book.metadata.title + (book.target_title ? " · " + book.target_title : "") + (book.edition || "");
    item.author = book.metadata.author;
    const next = shelfBatch.items.find(b => b !== item && !b.saved && b.export_status && b.export_status !== "ready");
    const jump = (id, label) => `<button class="jump" data-do="batchPreview" data-id="${esc(id)}">${esc(label)} ${icon("eye")}</button>`;
    modal(`核对书稿 · ${shelfBatch.items.indexOf(item) + 1} / ${shelfBatch.items.length}`, reviewReport(book, report, jump, item) + `
      <iframe id="batchPage" title="章节预览" sandbox hidden></iframe>
      <div class="actions">${button("batchList", "返回清单")}
       ${report.errors.length ? button("batchEdit", "打开书稿修正", "primary") : button("batchConfirm", next ? "确认本版，核对下一本" : "确认本版，返回清单", "primary")}</div>`);
    shelfBatch.current = {item, revision: report.revision, next};
  } catch (e) {
    if (token !== dialogVersion) return;
    item.error = e.message;
    showBatch();
  }
}

async function confirmBatchBook() {
  const {item, revision, next} = shelfBatch.current;
  const token = dialogVersion;
  try {
    const book = await api("/projects/" + item.id + "/confirm", {revision});
    if (token !== dialogVersion) return;
    if (book.confirmed_revision !== revision) throw Error("当前版本未确认，请重新核对。");
    Object.assign(item, {revision, export_status: "ready", error: ""});
    if (next) return reviewBatchBook(next);
  } catch (e) {
    if (token !== dialogVersion) return;
    item.error = e.message;
    return recheckBatch([item]);
  }
  showBatch();
}

async function downloadBatch(items, mode = "default") {
  const ids = items.map(b => b.id);
  const revisions = Object.fromEntries(items.map(b => [b.id, b.revision]));
  const result = await api("/projects/export-batch", {ids, revisions});
  const bytes = new Uint8Array(result.data.length / 2);
  for (let i = 0; i < bytes.length; i++) bytes[i] = parseInt(result.data.slice(i * 2, i * 2 + 2), 16);
  const blob = new Blob([bytes], {type: "application/zip"});
  if (mode === "default" && webDirSupported() && webExportHandle && exportFolderState.status === "ready") {
    try {
      const savedName = await writeBlobToWebDirectory(webExportHandle, blob, "书架批量导出.zip");
      return {status: "done", folderName: webExportHandle.name || "已选文件夹", zipName: savedName, results: result.results};
    } catch {
      exportFolderState = {
        supported: true, status: "invalid", name: webExportHandle.name || "原默认导出位置",
        path: "", reason: "写入默认导出位置失败，权限可能已撤销或文件夹不可写，请重新选择或改用浏览器下载。",
      };
      return {status: "folder_invalid", error: exportFolderState.reason};
    }
  }
  saveBlob(blob, "书架批量导出.zip");
  return {status: "done", folderName: "", zipName: "", results: result.results};
}

async function writeBatch(mode = "default") {
  const batch = shelfBatch;
  const ready = batch.items.filter(b => !b.saved && b.export_status === "ready");
  if (!ready.length || batch.writing) return;
  if (!nativeExport && mode === "default" && webDirSupported() && webExportHandle &&
      exportFolderState.status === "prompt") {
    const auth = await reauthorizeWebExportFolder();
    if (!auth.ok) {
      batch.folderIssue = true;
      showBatch(auth.error + " 可重新选择默认位置或改用浏览器下载。");
      return;
    }
  }
  if (!nativeExport && mode === "default" && exportFolderState.status === "invalid") {
    batch.folderIssue = true;
    showBatch(exportFolderState.reason || "默认导出位置不可用，请重新选择或改用浏览器下载。");
    return;
  }
  batch.writing = true;
  batch.folderIssue = false;
  modal("批量导出", `<p role="status">正在导出 ${ready.length} 本书…</p><progress aria-label="导出进度"></progress>`);
  actionEl("dismiss").disabled = true;
  let outcome;
  try {
    outcome = nativeExport
      ? await nativeExport.postMessage({items: ready.map(({id, revision}) => ({id, revision})), mode})
      : await downloadBatch(ready, mode);
  } catch (e) {
    outcome = {status: "done", results: e.results || ready.map(b => ({id: b.id, error: e.message, kind: "book"}))};
  } finally {
    batch.writing = false;
    actionEl("dismiss").disabled = false;
  }
  if (outcome?.folder) exportFolderState = outcome.folder;
  if (!outcome || outcome.status === "cancelled") {
    return showBatch("已取消选择文件夹。可重新选择保存位置。", "muted");
  }
  if (outcome.status === "folder_invalid") {
    batch.folderIssue = true;
    return showBatch(outcome.error || "默认导出位置不可用，请重新选择默认位置或另选保存位置。");
  }
  const results = outcome.results || [];
  if (outcome.folderName) batch.lastFolder = outcome.folderName;
  if (outcome.zipName) batch.lastZipName = outcome.zipName;
  let hadWriteError = false;
  for (const item of ready) {
    const result = results.find(r => r.id === item.id);
    if (result?.name && !result.error) {
      item.saved = result.name;
      item.error = "";
    } else {
      item.error = result?.error || "未收到导出结果。";
      if (result?.kind === "write") hadWriteError = true;
    }
  }
  batch.folderIssue = hadWriteError;
  const failedBooks = ready.filter(b => b.error && results.find(r => r.id === b.id)?.kind !== "write");
  if (failedBooks.length) return recheckBatch(failedBooks);
  showBatch();
}

async function recheckBatch(items) {
  const token = dialogVersion;
  try {
    await refreshBatch(items);
    if (token === dialogVersion) showBatch();
  } catch (e) {
    if (token === dialogVersion) showBatch(e.message);
  }
}
function shelfLabel(b) {
  return `${esc(b.title)} <small>${esc(b.author || "未填写作者")} · ${b.chapters} 章 · ${esc(b.id.slice(0, 8))}</small>`;
}
async function changeShelf(items, restore) {
  const operation = restore ? "restore" : "remove";
  const version = dialogVersion;
  let reason = "";
  for (const b of items) {
    try {
      await api("/projects/" + b.id + "/" + operation, {
        revision: b.revision,
      });
    } catch (e) {
      reason = e.message;
    }
  }
  // Reconcile lost responses with server state before offering to retry.
  const [latest, jobs] = await Promise.all([
    api("/projects"),
    api("/collections"),
  ]);
  books = latest;
  $("jobCount").textContent =
    jobs.filter((j) => j.status === "running").length || "";
  const live = new Map(books.map((b) => [b.id, b]));
  const failed = items.filter((b) => live.has(b.id) !== restore);
  shelf();
  if (version !== dialogVersion) return;
  if (failed.length) {
    const changed =
      !restore && failed.some((b) => live.get(b.id).revision !== b.revision);
    if (restore) pendingShelfRestore = failed;
    else pendingShelfDelete = failed;
    modal(
      restore ? "恢复未完成" : "删除未完成",
      `<p>${failed.length} 本未完成。${esc(reason)}</p><ul>${failed.map((b) => "<li>" + shelfLabel(b) + "</li>").join("")}</ul>
      <div class="actions">${button("dismiss", "返回书架")}${changed ? "" : button(restore ? "shelfRestore" : "shelfConfirmDelete", "重试", "primary")}</div>`,
    );
    return;
  }
  origin = $("libraryTitle");
  if (restore) {
    dismiss();
    notify("已恢复 " + items.length + " 本书");
  } else {
    pendingShelfRestore = items;
    modal(
      "已移入最近删除",
      `<p>已移出 ${items.length} 本书。稍后可从「更多 → 最近删除」恢复。</p><div class="actions">${button("dismiss", "完成")}${button("shelfRestore", "撤销删除", "primary")}</div>`,
    );
  }
}
$("search").oninput = shelf;
$("sort").onchange = shelf;
async function home() {
  manuscript.close();
  await save();
  const [list, jobs] = await Promise.all([
    api("/projects"),
    api("/collections"),
  ]);
  if (dirty || draft) return home();
  stopTurn();
  clearNotice();
  closeDrawer();
  dismiss();
  state = null;
  proposal = null;
  welcome();
  generation++;
  mode = null;
  $("home").hidden = false;
  $("work").hidden = true;
  document.title = "合页 · Novel Studio";
  shelfSelection.clear();
  books = list;
  $("jobCount").textContent =
    jobs.filter((j) => j.status === "running").length || "";
  shelf();
  $("libraryTitle").focus({ preventScroll: true });
}
function closeDrawer() {
  const drawer = $("drawer");
  if (!drawer.open) return;
  clearNotice();
  const pane = drawer.firstElementChild;
  drawer.close();
  if (pane === $("left")) $("desk").prepend(pane);
  else document.querySelector(".rail").before(pane);
  pane.hidden = true;
  drawerOrigin?.focus({ preventScroll: true });
  drawerOrigin = null;
}
function openDrawer(id, opener) {
  closeDrawer();
  const drawer = $("drawer"),
    pane = $(id);
  drawerOrigin = opener || document.activeElement;
  drawer.setAttribute("aria-labelledby", pane.getAttribute("aria-labelledby"));
  drawer.classList.toggle("catalog", id === "left");
  drawer.append(pane);
  pane.hidden = false;
  drawer.showModal();
  pane.querySelector(".bar button").focus();
}
function panels() {
  closeDrawer();
  $("left").hidden = small.matches;
  $("right").hidden = !mode;
  if (small.matches && mode) {
    if ($("modal").open) {
      suspended = { id: "right", opener: actionEl(mode) };
      $("right").hidden = true;
    } else openDrawer("right", actionEl(mode));
  }
}
small.onchange = panels;
function catalog(b) {
  if (small.matches) {
    if ($("drawer").open) return closeDrawer();
    openDrawer("left", b);
    $("tree").querySelector(".active")?.scrollIntoView({ block: "center" });
  } else {
    $("left").hidden = !$("left").hidden;
    actionEl(
      "left",
      $("left").hidden ? document.querySelector(".tools") : $("left"),
    ).focus();
  }
}
function setPane(name, opener) {
  closeDrawer();
  clearNotice();
  if (name !== mode) $("details").replaceChildren();
  mode = name;
  $("right").hidden = !mode;
  for (const tab of Object.keys(panelNames))
    actionEl(tab).setAttribute("aria-expanded", String(tab === name));
  if (name) {
    showPanel(name);
    if (small.matches) openDrawer("right", opener);
    else if (opener) actionEl("closePanel").focus();
    if (name === "agent") $("message").focus();
  } else opener?.focus();
}
async function changePane(name) {
  await save();
  const next = mode === name ? null : name;
  setPane(next, actionEl(name || mode));
}
$("drawer").oncancel = (e) => {
  e.preventDefault();
  if (mode) perform(() => changePane(null));
  else closeDrawer();
};

function tree() {
  const q = $("find").value.trim().toLowerCase();
  flattened = [];
  function visit(items, parent = null, enabled = true) {
    let html = "";
    items.forEach((n, index) => {
      const expanded = !folded.has(n.id) || !!q,
        group = !!n.children.length,
        included = enabled && n.included;
      flattened.push({ ...n, parent, index, enabled: included });
      const children = visit(n.children, n.id, included);
      if (q && !n.title.toLowerCase().includes(q) && !children) return;
      html += `<div class="row ${current === n.id ? "active" : ""} ${group ? "group" : ""} ${included ? "" : "disabled"}">${group ? `<button data-do="fold" data-id="${n.id}" aria-label="展开或折叠 ${esc(n.title)}" aria-expanded="${expanded}">${icon(expanded ? "down" : "right")}</button>` : ""}<button class="stretch" data-do="chapter" data-id="${n.id}" ${current === n.id ? 'aria-current="location"' : ""} title="${esc(n.title)}"><span>${included ? "" : "已排除 · "}${esc(n.title)}</span></button>${current === n.id ? icon("bookmark") : ""}</div>`;
      if (expanded && children) html += `<div class="branch">${children}</div>`;
    });
    return html;
  }
  $("tree").innerHTML =
    visit(state.tree) ||
    `<p class="muted">${q ? "没有匹配章节" : "添加内容后，章节会显示在这里。"}</p>`;
  $("total").textContent = chapters().length + " 章";
}
$("find").oninput = tree;
function status(label = dirty || draft ? "待保存" : "已保存") {
  if (!dirty && !draft) $("saveError").hidden = true;
  $("saved").innerHTML =
    icon(label === "已保存" ? "cloud" : "save") + `<span>${label}</span>`;
  $("saved").setAttribute("aria-label", label + "，保存更改");
  $("saved").classList.toggle("pending", label !== "已保存");
  $("saved").title = label + " · 修订版 " + state.revision + " · Ctrl / ⌘ + S";
}
function refresh(next) {
  state = next;
  $("title").textContent = state.metadata.title + (state.edition || "");
  $("title").title = $("title").textContent;
  document.title = $("title").textContent + " · 合页";
  for (const op of ["undo", "redo"])
    actionEl(op).disabled = !state["can_" + op];
  tree();
  status();
}
async function open(next) {
  stopTurn();
  dismiss();
  closeDrawer();
  clearNotice();
  $("home").hidden = true;
  $("work").hidden = false;
  mode = null;
  panels();
  setPane(null);
  folded.clear();
  $("find").value = "";
  dirty = draft = preview = false;
  proposal = current = job = null;
  refresh(next);
  $("message").value = "";
  $("scope").value = "chapter";
  $("reference").value = "";
  reference(false);
  const inTab = bookmark(state.id);
  const last = chapters().find(n => n.id === inTab) || chapters().find(n => n.id === state.bookmark);
  await select(last?.id || chapters()[0]?.id || flattened[0]?.id);
  if (last && !state.bookmark) await rememberChapter();
  welcome();
  await loadSettings();
}
function clearSelection() {
  selection = selectedLine = null;
  $("selection").hidden = true;
  $("scope").options[2].disabled = true;
  if ($("scope").value === "selection") $("scope").value = "chapter";
  all(".marked").forEach((p) => p.classList.remove("marked"));
  scopeText();
}
function scopeText() {
  const target = $("scope").value === "book"
    ? "全书 · " + chapters().length + " 章"
    : node()?.title || "尚未选择章节";
  const scope = $("scopeText");
  scope.textContent = $("title").textContent + " · " + target;
  scope.title = scope.textContent;
}
function locationBar() {
  const n = node(),
    included = chapters(),
    idx = included.indexOf(n);
  $("position").textContent =
    idx >= 0
      ? idx + 1 + " / " + included.length
      : n?.segments.length
        ? "已排除"
        : n
          ? "分卷"
          : "";
  $("location").textContent =
    [nodeById(n?.parent)?.title, n?.title].filter(Boolean).join("  /  ") ||
    "尚未添加章节";
  $("location").title = $("location").textContent;
  pressed("preview", preview);
  pressed("editMode", !preview);
  const where = flattened.indexOf(n);
  for (const [action, dir] of [
    ["prev", -1],
    ["next", 1],
  ]) {
    const neighbors =
      dir === 1
        ? flattened.slice(where + 1)
        : flattened.slice(0, where).reverse();
    const dest = neighbors.find((c) => c.enabled && c.segments.length);
    const b = actionEl(action);
    b.disabled = !dest;
    b.dataset.id = dest?.id || "";
  }
  for (const a of ["structure", "rename", "preview"])
    all('[data-do="' + a + '"]').forEach((b) => (b.disabled = !n));
  $("scope").options[0].disabled = idx < 0;
  if (idx < 0) $("scope").value = "book";
  scopeText();
}
async function select(id, keep = false) {
  manuscript.close();
  const version = ++generation,
    scroll = $("paper").scrollTop;
  if (turn || proposal || conversation.length) {
    stopTurn();
    proposal = null;
    welcome("章节或版本已切换，请重新核对范围。");
  }
  current = id;
  tree();
  clearSelection();
  chapter = null;
  dirty = false;
  locationBar();
  const n = node();
  $("paper").hidden = preview && !!n;
  $("preview").hidden = !preview || !n;
  $("words").textContent = "";
  $("page").textContent = "";
  if (!n) {
    $("page").innerHTML =
      "<h1>添加书籍内容</h1><p>导入文件，或在采集记录中继续上次任务。</p>" +
      button("add", "添加内容", "primary") +
      button("history", "采集记录");
    if (mode) showPanel(mode);
    return;
  }
  $("tree").querySelector(".active")?.scrollIntoView({ block: "nearest" });
  const data = await api(project("chapter?node=" + id));
  if (version !== generation) return;
  if (data.revision !== state.revision)
    throw Error("版本已更新，请从书架重新打开。");
  chapter = data;
  if (n.enabled && n.segments.length) bookmark(state.id, n.id);
  if (preview)
    $("preview").src =
      base + "/api" + project("preview?node=" + id + "&r=" + state.revision);
  const title = n.title.match(/^(第\s*[^\s章卷节回]+\s*[章卷节回])\s*(.+)$/);
  $("page").innerHTML =
    (title
      ? `<h1><span>${esc(title[1])}</span>${esc(title[2])}</h1>`
      : `<h1>${esc(n.title)}</h1>`) +
    data.rows
      .map((r, i) => {
        if (!i && r.heading && (r.text.trim() === n.title || n.body_title))
          return "";
        return manuscript.paragraph(r, i);
      })
      .join("");
  if (!data.rows.length)
    $("page").insertAdjacentHTML(
      "beforeend",
      n.children.length
        ? "<p>从目录选择章节。</p>"
        : "<p>在预览中查看图片或原书版式。</p>",
    );
  $("words").textContent =
    data.text.replace(/\s/g, "").length.toLocaleString() +
    " 字 · " +
    (preview ? "成书预览" : "正文编辑");
  if (mode) showPanel(mode);
  $("paper").scrollTop = keep ? scroll : 0;
  if (!keep && !$("drawer").open && !$("modal").open)
    (preview ? $("preview") : $("page")).focus({ preventScroll: true });
}

function requestId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
}
function markDraft(body) {
  draftRequest = null;
  if (body) {
    dirty = true;
    clearSelection();
  } else draft = true;
  $("saveError").hidden = true;
  if (turn || proposal || conversation.length) {
    stopTurn();
    proposal = null;
    welcome("书稿已修改，请保存后重新发送。");
  }
  status();
}
$("page").oninput = () => {
  manuscript.close();
  markDraft(true);
};
$("details").oninput = (e) => {
  if (e.target.id !== "styleScope") markDraft(false);
};
window.onbeforeunload = (e) => {
  if (dirty || draft || writing || planDraft) {
    e.preventDefault();
    e.returnValue = "";
  }
};
const styleFields = ["line_height", "indent", "paragraph_gap", "heading_align"];
function styleBase(scope) {
  return { ...state.style, ...(scope === "chapter" ? node()?.style : {}) };
}
function pending() {
  const ops = [];
  if (dirty && chapter) {
    const changes = all("#page [contenteditable]")
      .map(manuscript.read)
      .filter((x) => chapter.rows[x.line].text !== x.text);
    if (changes.length) ops.push({ op: "paragraphs", id: current, changes });
  }
  if (draft && mode === "info") {
    const values = {};
    for (const key of ["title", "author", "language", "description"]) {
      const v = $(key === "title" ? "bookTitle" : key).value;
      if (v !== state.metadata[key]) values[key] = v;
    }
    if (Object.keys(values).length) ops.push({ op: "metadata", values });
  }
  if (draft && mode === "style") {
    const scope = $("values").dataset.scope,
      original = styleBase(scope),
      values = {};
    for (const key of styleFields) {
      const el = $(key);
      if (!el.checkValidity()) {
        el.reportValidity();
        throw Error("请检查排版数值。");
      }
      const v =
        el.type === "number"
          ? el.value === ""
            ? null
            : el.valueAsNumber
          : el.value;
      if (original[key] !== v) values[key] = v;
    }
    if (scope === "book" && $("useFonts").checked !== (original.use_fonts !== false))
      values.use_fonts = $("useFonts").checked;
    if (Object.keys(values).length)
      ops.push(
        scope === "book"
          ? { op: "style", values }
          : { op: "chapter_style", id: current, values },
      );
    if ($("sample") && $("sample").value !== state.template.sample_id)
      ops.push({ op: "sample", sample_id: $("sample").value });
  }
  return ops;
}
async function save() {
  if (writing) return writing;
  if (!dirty && !draft) return;
  const ops = pending();
  if (!ops.length) {
    dirty = draft = false;
    status();
    return;
  }
  $("saveError").hidden = true;
  status("保存中");
  $("page").inert = $("details").inert = true;
  writing = (async () => {
    try {
      draftRequest ??= requestId();
      const result = await api(project("edit"), {
        request_id: draftRequest,
        revision: state.revision,
        operations: ops,
        description: "保存书稿与设置",
      });
      dirty = draft = false;
      refresh(result);
      if (ops.some((op) => op.op === "paragraphs") || preview)
        await select(current, true);
      else if (mode) showPanel(mode);
    } catch (e) {
      status(dirty || draft ? "未保存" : "已保存");
      if ((dirty || draft) && !$("drawer").open && !$("modal").open) {
        $("saveError").querySelector("span").textContent =
          "未保存 · " + e.message;
        $("saveError").hidden = false;
      }
      throw e;
    } finally {
      $("page").inert = $("details").inert = false;
      writing = null;
    }
  })();
  return writing;
}
function downloadDraft() {
  const lines = [
    state.metadata.title,
    node()?.title,
    ...all("#page [data-line]").map((p) => p.innerText),
  ];
  if (draft)
    for (const field of all("#details input,#details textarea,#details select"))
      lines.push(
        (field.labels[0]?.firstChild.textContent || field.id) +
          " · " +
          (field.selectedOptions?.[0]?.textContent || field.value),
      );
  saveBlob(
    new Blob([lines.join("\n\n")], { type: "text/plain;charset=utf-8" }),
    "书稿草稿.txt",
  );
}
async function mutate(path, body) {
  $("page").inert = $("details").inert = true;
  try {
    return await api(path, body);
  } finally {
    $("page").inert = $("details").inert = false;
  }
}
async function update(action, payload = {}, focus) {
  await save();
  const result = await mutate(project(action), {
    revision: state.revision,
    ...payload,
  });
  return applyUpdate(result, focus);
}
async function applyUpdate(result, focus, keepDialog = false) {
  if (result.revision !== state.revision) {
    stopTurn();
    proposal = null;
    welcome();
  }
  refresh(result);
  if (!keepDialog) dismiss();
  const id = nodeById(focus)
    ? focus
    : node()
      ? current
      : chapters()[0]?.id || flattened[0]?.id;
  await select(id, id === current);
  return result;
}
const edit = (operations, description, focus) =>
  update("edit", { operations, description }, focus);
async function importFile(file) {
  if (state) return;
  if (!/\.(txt|epub|epubstudio)$/i.test(file.name))
    throw Error("请选择 TXT、EPUB 或项目备份。");
  notify("正在导入 " + file.name + "…");
  const result = await api(
    /\.epubstudio$/i.test(file.name)
      ? "/restore"
      : "/import?name=" + encodeURIComponent(file.name),
    file,
  );
  await open(result);
  notify("已导入 " + state.metadata.title);
}
async function upload(file, type, include = false) {
  await save();
  const result = await mutate(
    project(
      "upload?mode=" +
        type +
        "&include=" + include +
        "&revision=" +
        state.revision +
        "&name=" +
        encodeURIComponent(file.name),
    ),
    file,
  );
  refresh(result);
  dismiss();
  proposal = null;
  welcome();
  await select(current || chapters()[0]?.id || flattened[0]?.id, true);
  notify("已保存");
}
const zone = $("home");
zone.ondragover = (e) => {
  e.preventDefault();
  $("dropHint").hidden = false;
};
zone.ondragleave = (e) => {
  if (!zone.contains(e.relatedTarget)) $("dropHint").hidden = true;
};
zone.ondrop = (e) => {
  e.preventDefault();
  $("dropHint").hidden = true;
  const files = e.dataTransfer.files;
  if (files.length !== 1) return notify("请每次选择一个文件。");
  perform(() => importFile(files[0]));
};

function showPanel(name) {
  $("panelTitle").textContent = panelNames[name];
  $("assistant").hidden = name !== "agent";
  $("details").hidden = name === "agent";
  const n = node(),
    meta = state.metadata,
    template = state.template_details,
    ref = $("reference").value;
  $("reference").innerHTML =
    option("", "选择排版来源", ref) +
    option("template", "当前模板", ref) +
    (template?.samples || [])
      .map((s) => option(s.id, "样本 · " + s.label, ref))
      .join("") +
    chapters()
      .map((e) => option(e.id, "章节 · " + e.title, ref))
      .join("");
  if (name === "info") {
    $("details").innerHTML =
      '<div class="coverEdit">' +
      (state.cover.kind !== "none"
        ? `<img src="${base}/api${project("cover")}?r=${state.revision}" alt="当前封面">`
        : '<div class="placeholder">' + icon("book") + "暂无封面</div>") +
      "<div>" +
      button("cover", "上传封面") +
      (template?.cover_available
        ? button("templateCover", "使用模板封面")
        : "") +
      (state.cover.kind !== "none"
        ? button("noCover", "取消封面")
        : "<small>PNG 或 JPEG</small>") +
      "</div></div>" +
      field("书名", "bookTitle", meta.title) +
      field("作者", "author", meta.author) +
      field("语言", "language", meta.language) +
      `<label>简介<textarea id="description" rows="4">${esc(meta.description)}</textarea></label>` +
      panelSave("保存书籍信息");
  } else if (name === "style") {
    const before = $("styleScope")?.value,
      local = n?.enabled && n.segments.length;
    $("details").innerHTML =
      `<label>应用范围<select id="styleScope"><option value="book">全书默认</option>${local ? option("chapter", n.title, before) : ""}</select></label><div id="values"></div><h3>版式模板</h3>` +
      (template && !state.template?.source_layout
        ? `<small>${esc(template.filename)}</small><label>模板样本<select id="sample">${template.samples.map((s) => option(s.id, s.label, state.template.sample_id)).join("")}</select></label>`
        : "") +
      (state.template?.source_layout ? "<p>各书沿用来源样式。选择模板可统一全书排版。</p>" : "") +
      button("template", "借用 EPUB 排版") +
      panelSave("应用排版");
    $("styleScope").onchange = async (e) => {
      const previous = $("values").dataset.scope;
      try {
        await save();
        styleValues();
      } catch (err) {
        e.target.value = previous;
        error(err);
      }
    };
    styleValues();
  }
  if (name === "info" || name === "style") {
    const details = $("details");
    const fields = document.createElement("div");
    fields.className = "inspectorFields";
    fields.append(...[...details.childNodes].slice(0, -1));
    details.prepend(fields);
  }
}
function panelSave(text) {
  return `<p class="muted">离开时自动保存，可撤销。</p><div class="actions">${button("resetDraft", "还原", "plain")}${button("savePanel", text, "primary")}</div>`;
}
function styleValues() {
  const scope = $("styleScope").value,
    v = styleBase(scope);
  $("values").dataset.scope = scope;
  $("values").innerHTML =
    `<small>${scope === "chapter" ? "仅改动填写的项目，其他项目沿用原值。" : "单章设置优先于全书默认值。"}</small>` +
    field("行距 · 1 至 4", "line_height", v.line_height, "number") +
    field("首行缩进 · 0 至 8 em", "indent", v.indent, "number") +
    field("段距 · 0 至 5 em", "paragraph_gap", v.paragraph_gap, "number") +
    `<label>标题对齐<select id="heading_align">${[
      ["template", "跟随模板"],
      ["left", "居左"],
      ["center", "居中"],
      ["right", "居右"],
    ]
      .map(([k, t]) => option(k, t, v.heading_align))
      .join("")}</select></label><small>数值留空时跟随模板。</small>` +
    (scope === "book" ? `<label class="inline"><input type="checkbox" id="useFonts" ${v.use_fonts !== false ? "checked" : ""}>使用模板字体</label>` : "");
  all('#values input[type="number"]').forEach((el) => {
    el.step = "any";
    el.placeholder = "跟随模板";
  });
}
function structure() {
  const n = node();
  if (!n) return actions.add();
  const siblings = flattened.filter((e) => e.parent === n.parent),
    following = siblings[n.index + 1];
  const eligible = flattened.filter((e) => {
    for (let p = e; p; p = nodeById(p.parent))
      if (p.id === current) return false;
    return true;
  });
  modal(
    "整理章节",
    `<h3>${esc(n.title)}</h3><small>操作作用于当前目录项。排除保留原文，可重新纳入。调整后可撤销。</small><div class="inline">${button("rename", "改标题")}${button("up", icon("up") + "上移")}${button("down", icon("down") + "下移")}${button("include", n.included ? "排除" : "纳入")}</div>
 ${chapter?.rows.length ? `<fieldset><legend>分章与合并</legend><label>分章位置<select id="line">${chapter.rows.map((r, i) => option(i, i + 1 + " · " + r.text.slice(0, 30), selectedLine?.line ?? Math.min(1, chapter.rows.length - 1))).join("")}</select></label><div class="inline">${button("split", selectedLine?.start ? "从选中位置分章" : "从段前分章")}${following && following.source_id === n.source_id && following.included === n.included && !following.body_title && !n.children.length && following.segments.length && !following.children.length ? button("merge", "合并下一章") : ""}</div></fieldset>` : ""}
 <details><summary>移动层级与新建分组</summary><label>上级目录<select id="parent">${option("", "顶层", n.parent)}${eligible.map((e) => option(e.id, e.title, n.parent)).join("")}</select></label>${button("move", "移至该层末尾")}${field("新建顶层分组", "groupTitle", "新分组")}${button("group", "添加分组")}</details>
 <details><summary>分卷与解除分卷</summary><label>从本章到<select id="end">${siblings
   .slice(n.index)
   .map((e) => option(e.id, e.title))
   .join(
     "",
   )}</select></label>${field("卷名", "volumeTitle", "新卷")}<div class="inline">${button("volume", "创建分卷")}${!n.alias && !n.segments.length ? button("ungroup", "解除分卷并保留下级") : ""}</div></details>`,
  );
  actionEl("up").disabled = !n.index;
  actionEl("down").disabled = !following;
  if ($("line")) {
    const updateLabel = () => {
      const at = +$("line").value,
        offset = at === selectedLine?.line && selectedLine.start;
      actionEl("split").textContent = offset ? "从选中位置分章" : "从段前分章";
      actionEl("split").disabled = (!at && !offset) || !!n.children.length;
    };
    $("line").onchange = updateLabel;
    updateLabel();
  }
}

function rename() {
  if (node())
    modal(
      "修改章节标题",
      field("目录标题", "renameTo", node().title) +
        '<label class="inline"><input type="checkbox" id="syncTitle" checked>同步正文标题</label><div class="actions">' +
        button("dismiss", "取消") + button("renameSave", "保存标题", "primary") +
        "</div>",
    );
}
async function loadSettings() {
  showSettings(await api("/settings"));
}
function showSettings(next, replacedKey = false) {
  if (settings && (replacedKey || settings.url !== next.url ||
      settings.model !== next.model || settings.has_key !== next.has_key))
    resetConversation();
  settings = next;
  $("model").textContent = settings.model || "尚未配置模型";
  actionEl("settings", $("assistant")).innerHTML = icon("settings") + (settings.model ? "设置" : "配置模型…");
}
function keyHint() {
  $("secret").placeholder = settings.has_key
    ? "已保存 · 留空沿用，填写可更换"
    : "可留空用于本机网关";
}
function exportLocationMarkup(note = "", noteTone = "") {
  const f = exportFolderState;
  let body = "";
  if (!f.supported) {
    body = '<p class="muted">当前浏览器不支持选择本地文件夹并授予读写权限。导出单本 EPUB 和批量 ZIP 时将沿用浏览器默认下载方式。</p>';
  } else if (f.status === "unset") {
    body = `<p class="muted">${nativeExportLocation
      ? "未设置。导出单本与批量 EPUB 时将按系统面板逐次选择保存位置。"
      : "未设置。选择后，浏览器将弹出系统/浏览器窗口请求该文件夹的读写权限；未设置时沿用浏览器下载。"}</p>
      <div class="actions">${button("chooseExportFolder", "选择默认导出位置")}</div>`;
  } else if (f.status === "ready") {
    body = `<div class="exportFolderRow"><strong>${esc(f.name)}</strong>${f.path ? `<small class="exportPath">${esc(f.path)}</small>` : ""}<span class="success">${icon("check")}已授予读写权限</span></div>
      <p class="muted">${nativeExportLocation
        ? "单本与书架批量导出 EPUB 时将优先保存到此位置，同名文件自动编号，不覆盖已有文件。"
        : "单本 EPUB 与书架批量 ZIP 导出时将优先保存到此位置，同名文件自动编号，不覆盖已有文件。"}</p>
      <div class="actions">${button("clearExportFolder", "清除")}${button("chooseExportFolder", "更换位置")}</div>`;
  } else if (f.status === "prompt") {
    body = `<div class="exportFolderRow"><strong>${esc(f.name)}</strong><span class="muted">需重新授权读写权限</span></div>
      <p class="muted">浏览器重启后需点击重新授权，才会继续写入该文件夹。取消或拒绝会保留当前设置。</p>
      <div class="actions">${button("clearExportFolder", "清除")}${button("chooseExportFolder", "更换位置")}${button("reauthorizeExportFolder", "重新授权", "primary")}</div>`;
  } else {
    body = `<div class="exportFolderRow"><strong>${esc(f.name || "原默认导出位置")}</strong><span class="danger">${esc(f.reason || "原文件夹不可用或权限已失效，请重新选择。")}</span></div>
      <div class="actions">${button("clearExportFolder", "清除")}${button("chooseExportFolder", "重新选择", "primary")}</div>`;
  }
  const feedback = note ? `<p id="exportLocationNote" role="${noteTone === "danger" ? "alert" : "status"}" class="${esc(noteTone || "muted")}">${esc(note)}</p>` : "";
  return `<h3>默认导出位置</h3>${body}${feedback}`;
}

function updateExportLocationSection(note = "", noteTone = "") {
  const section = $("exportLocationSection");
  if (section) section.innerHTML = exportLocationMarkup(note, noteTone);
}

async function configure() {
  await Promise.all([loadSettings(), refreshExportFolder()]);
  modal(
    "设置",
    `<section class="settingsSection" id="exportLocationSection">${exportLocationMarkup()}</section>
      <section class="settingsSection"><h3>Agent 设置</h3>` +
      field("API 地址", "endpoint", settings.url, "url") +
      field("API Key", "secret", "", "password") +
      field("模型名", "modelName", settings.model) +
      `<p class="muted">支持 OpenAI 风格的 Chat Completions。发送消息时，模型会收到指令、当前范围的目录、排版、候选标题、站点提示和最近三轮问答。选择文字后会发送选中内容。</p><p class="muted">设置保存在此实例。更改地址将清除旧密钥。</p><div class="actions">${button("clearKey", "移除密钥")}${button("reset", "清空设置")}${button("test", "保存并测试")}${button("configure", "保存", "primary")}</div></section>`,
  );
  if (mode === "agent") origin = $("message");
  $("endpoint").placeholder = "https://api.example.org/v1";
  $("modelName").placeholder = "手动输入模型名";
  $("secret").autocomplete = "new-password";
  keyHint();
  for (const field of all("#dialogbody input")) {
    field.addEventListener("input", () => {
      $("settingsStatus").textContent = $("warning").textContent = "";
    });
  }
  $("endpoint").oninput = () => {
    $("secret").value = "";
    $("secret").placeholder = "请为新地址单独填写密钥";
  };
}
async function configureSave(test = false, clearKey = false) {
  const version = dialogVersion;
  const status = $("settingsStatus");
  const fields = all("#dialogbody input");
  const body = {
    url: $("endpoint").value,
    model: $("modelName").value,
    key: clearKey ? "" : $("secret").value,
    clear_key: clearKey,
  };
  $("secret").value = "";
  for (const field of fields) field.readOnly = true;
  status.classList.remove("success");
  status.textContent = "正在保存…";
  let saved = false;
  try {
    showSettings(await api("/settings", body), !!body.key);
    if (version !== dialogVersion) return;
    saved = true;
    keyHint();
    $("endpoint").value = settings.url;
    $("modelName").value = settings.model;
    if (test) {
      status.textContent = "设置已保存，正在测试…";
      const controller = new AbortController();
      const cancel = () => controller.abort();
      $("modal").addEventListener("close", cancel);
      try {
        await api("/settings/test", {}, "json", controller.signal);
      } finally {
        $("modal").removeEventListener("close", cancel);
      }
      if (version !== dialogVersion) return;
    } else if (state || location.protocol !== "studio:") {
      dismiss();
      notify("设置已保存");
      return;
    }
    status.classList.add("success");
    status.textContent = test ? "连接成功，设置已保存。" : "设置已保存。";
  } catch (e) {
    if (version !== dialogVersion) return;
    status.textContent = "";
    $("warning").textContent = (saved ? "设置已保存，测试失败。" : "保存失败。") + e.message;
  } finally {
    for (const field of fields) field.readOnly = false;
  }
}

function capture() {
  const s = window.getSelection();
  if (!s.rangeCount || s.isCollapsed) {
    if (selection) {
      clearSelection();
      resetContext();
    }
    return;
  }
  const range = s.getRangeAt(0),
    startNode = range.startContainer,
    p = (
      startNode.nodeType === Node.ELEMENT_NODE
        ? startNode
        : startNode.parentElement
    )?.closest("[data-line]");
  if (!p || !p.contains(range.endContainer) || dirty || !node()?.enabled) {
    if (selection) {
      clearSelection();
      resetContext();
    }
    return;
  }
  const prefix = range.cloneRange();
  prefix.selectNodeContents(p);
  prefix.setEnd(range.startContainer, range.startOffset);
  const start = [...prefix.toString()].length;
  clearSelection();
  selection = {
    line: +p.dataset.line,
    start,
    end: start + [...s.toString()].length,
  };
  selectedLine = selection;
  $("scope").options[2].disabled = false;
  $("scope").value = "selection";
  $("selection").textContent =
    "选中文字 · 第 " +
    (selection.line + 1) +
    " 段 · " +
    s.toString().slice(0, 42);
  $("selection").hidden = false;
  p.classList.add("marked");
  resetContext();
}
$("page").onmouseup = (event) => {
  if (!event.button && !event.ctrlKey) capture();
};
$("page").onkeyup = capture;
$("page").ontouchend = () => setTimeout(capture, 100);

const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
function beam() {
  const chat = $("chat");
  chat.classList.remove("beam");
  if (reducedMotion.matches) return;
  void chat.offsetWidth;
  chat.classList.add("beam");
}
$("message").addEventListener("focus", beam);
$("chat").addEventListener("animationend", () =>
  $("chat").classList.remove("beam"),
);

function thinking() {
  const canvas = $("orb"),
    ctx = canvas.getContext("2d");
  const points = Array.from({ length: 82 }, (_, i) => {
    const y = 1 - (i + 0.5) / 41;
    return [Math.sqrt(1 - y * y), y, i * 2.39996];
  });
  let frame;
  function draw(t) {
    if (!canvas.isConnected) return;
    ctx.clearRect(0, 0, 100, 100);
    for (const [r, y, a] of points) {
      const x = r * Math.cos(a + t * 0.0017),
        z = r * Math.sin(a + t * 0.0017);
      ctx.fillStyle = "rgba(69,73,232," + (0.55 + 0.44 * z) + ")";
      ctx.beginPath();
      ctx.arc(
        50 + 40 * x,
        50 + 40 * (0.92 * y + 0.39 * z),
        2.45 + z,
        0,
        Math.PI * 2,
      );
      ctx.fill();
    }
    if (!reducedMotion.matches) frame = requestAnimationFrame(draw);
  }
  draw(0);
  $("chat").setAttribute("aria-busy", "true");
  beam();
  return () => {
    cancelAnimationFrame(frame);
    $("chat").removeAttribute("aria-busy");
    $("chat").classList.remove("beam");
    if (canvas.isConnected) canvas.parentElement.remove();
  };
}

function welcome(notice = "") {
  conversation = [];
  chatSession = undefined;
  $("proposalActions").replaceChildren();
  $("thread").innerHTML =
    (notice ? `<p class="note">${esc(notice)}</p>` : "") +
    `<h3>${icon("spark")}需要整理哪里？</h3><p>先查看差异，再选择要应用的改动。正文由你手动编辑。</p>${button("detect", "按卷章标题分章", "example")}${button("noise", "查找本章的站点广告", "example")}${button("copy", "把第三章的排版套用到全书", "example")}`;
  canSend();
}
function reference(on) {
  $("reference").hidden = $("asset").hidden = !on;
  actionEl("reference").setAttribute("aria-expanded", String(on));
  if (!on) $("reference").value = "";
}
function stopTurn() {
  if (!turn) return;
  const previous = turn;
  turn = null;
  previous.controller.abort();
  previous.done?.();
  canSend();
}
// Keep the first comparison visible when a split inspector becomes a drawer.
function revealProposal() {
  const thread = $("thread");
  const first = thread.querySelector(".change");
  if (!first || !thread.clientHeight || thread.scrollTop > 0) return;
  const row = first.getBoundingClientRect(), visible = thread.getBoundingClientRect();
  if (row.bottom > visible.bottom) thread.scrollTop = row.top - visible.top;
}
new ResizeObserver(revealProposal).observe($("thread"));
function resetContext() {
  if (turn || proposal || conversation.length) {
    stopTurn();
    proposal = null;
    welcome("作用范围或排版来源已更改，请重新发送。");
  }
  scopeText();
}
function resetConversation() {
  if (!turn && !conversation.length) return;
  stopTurn();
  welcome();
}
function showConversation(errorMessage = "") {
  const thread = $("thread");
  const pairs = conversation.map(({ question, reply }) =>
    `<div class="bubble">${esc(question)}</div><p class="reply">${esc(reply)}</p>`
  );
  if (errorMessage) pairs.push(
    `<p role="alert" class="danger">${esc(errorMessage)}</p>${button("resend", "重新发送")}`
  );
  thread.innerHTML = pairs.map(pair => `<div>${pair}</div>`).join("");
  thread.scrollTop = thread.lastElementChild.offsetTop - thread.firstElementChild.offsetTop;
  if (conversation.length)
    $("proposalActions").innerHTML = `<div class="actions">${button("newChat", "新对话")}</div>`;
}
function canSend() {
  $("chat").querySelector("[type=submit]").disabled =
    !!turn || !$("message").value.trim() || !chapters().length;
}
$("message").oninput = canSend;
$("message").addEventListener("compositionstart", () => (composing = true));
$("message").addEventListener("compositionend", () => (composing = false));
// WebKit may lose compositionend when a modal moves the focused input.
$("message").addEventListener("blur", () => (composing = false));
$("message").onkeydown = (e) => {
  if (
    e.key === "Enter" &&
    !e.shiftKey &&
    !e.isComposing &&
    !composing &&
    e.keyCode !== 229
  ) {
    e.preventDefault();
    if (!e.repeat) $("chat").requestSubmit();
  }
};
$("reference").onchange = resetContext;
$("scope").onchange = () => {
  if ($("scope").value !== "selection") clearSelection();
  resetContext();
};
function example(text, scope) {
  if (scope === "chapter" && $("scope").options[0].disabled)
    throw Error("请先选择纳入成书的章节。");
  clearSelection();
  $("scope").value = scope;
  $("message").value = text;
  resetContext();
  canSend();
  $("message").focus();
}
async function sendMessage() {
  const message = $("message").value.trim();
  if (!message || turn || actionBusy || composing || !chapters().length) return;
  if (!settings?.model) {
    await perform(configure);
    return;
  }
  clearNotice();
  if (dirty || draft) {
    await perform(save);
    if (dirty || draft || turn || !state) return;
  }
  const ticket = { controller: new AbortController(), generation };
  turn = ticket;
  canSend();
  try {
    const pid = state.id,
      revision = state.revision,
      id = current,
      scope = $("scope").value,
      source = $("reference").value;
    const caption =
      scope === "book"
        ? "全书 · " + chapters().length + " 章"
        : scope === "selection"
          ? node().title + " · 第 " + (selection.line + 1) + " 段选中文字"
          : node()?.title;
    const intro = `<div class="bubble">${esc(message)}</div><div class="target">范围 · ${esc(caption)}${source ? "<br>来源 · " + esc($("reference").selectedOptions[0].textContent) : ""}</div>`;
    $("proposalActions").replaceChildren();
    $("thread").innerHTML =
      intro +
      `<div class="thinking" role="status"><canvas id="orb" aria-hidden="true" width="100" height="100"></canvas>正在核对…${button("stop", "取消", "plain")}</div>`;
    $("thread").scrollTop = 0;
    ticket.done = thinking();
    proposal = null;
    const result = await api(
      project("agent/message"),
      { message, revision, id, scope, selection, source, history: conversation, session: chatSession },
      "json",
      ticket.controller.signal,
    );
    if (
      turn !== ticket ||
      state?.id !== pid ||
      state.revision !== revision ||
      generation !== ticket.generation ||
      id !== current
    )
      return;
    if ($("message").value.trim() === message) $("message").value = "";
    if (result.reply) {
      conversation.push({ question: message, reply: result.reply });
      conversation = conversation.slice(-3);
      chatSession = result.session;
      showConversation();
      return;
    }
    conversation = [];
    chatSession = undefined;
    proposal = result.items.length ? result : null;
    $("thread").innerHTML =
      intro +
      (proposal
        ? `<section class="diff"><h3>修改建议 · ${result.items.length} 处</h3>${result.items.map((r, i) => `<div class="change"><label><input type="checkbox" value="${i}" checked>${esc(r.label)}</label><div class="minus"><b>原来</b>${esc(r.before)}</div><div class="plus"><b>改为</b>${esc(r.after)}</div></div>`).join("")}<div class="actions">${button("discard", "放弃")}${button("apply", icon("check") + "应用修改", "primary")}</div></section>`
        : `<p class="note">${esc(result.notice)}</p>`);
    const thread = $("thread");
    thread.scrollTop = 0;
    if (proposal) {
      $("proposalActions").append(thread.querySelector(".diff .actions"));
      revealProposal();
    }
  } catch (e) {
    if (turn === ticket) showConversation(e.message || "发送失败，请重试。");
  } finally {
    if (turn === ticket) {
      ticket.done?.();
      turn = null;
      canSend();
    }
  }
}
$("chat").onsubmit = (e) => {
  e.preventDefault();
  sendMessage().catch(error);
};
$("thread").onchange = () => {
  if (actionEl("apply"))
    actionEl("apply").disabled = !all(".diff input:checked").length;
};
async function decide(apply) {
  if (!proposal || turn) return;
  const selected = apply
    ? all(".diff input:checked").map((el) => +el.value)
    : [];
  if (apply && !selected.length)
    throw Error("请勾选要应用的项目，或放弃提案。");
  if (proposal.revision !== state.revision || dirty || draft)
    throw Error("书稿已变化，请保存并重新发送。");
  const result = await update("agent/decide", { id: proposal.id, selected });
  proposal = null;
  if (!apply) {
    welcome();
    notify("已放弃提案");
    return;
  }
  $("proposalActions").replaceChildren();
  $("thread").innerHTML =
    `<h3>${icon("check")}已确认 ${selected.length} 项建议</h3><p>已保存至当前书稿，可在预览中核对。</p>${result.can_undo ? button("undo", "撤销") : ""}`;
  if (result.review) await review();
}

// Keep unfinished URLs in memory, scoped to the book or the shelf.
const collectionAddresses = new Map();
const pendingCollections = new Map();
let catalogRequest;
function web() {
  const target = state?.id;
  const address = collectionAddresses.get(target) || "";
  if (target) {
    modal(
      "向当前书添加内容",
      `<p>将内容追加到《${esc(state.metadata.title)}》的目录末尾。可逐次撤销。要另存为一本新书，请从书架选择「合并书籍」。</p>${button("source", icon("upload") + "添加 TXT 或 EPUB，可多选")}${field("公开章节或目录网址", "extraURL", address, "url")}<div class="actions">${button("history", "采集记录")}${button("extra", "读取目录", "primary")}</div>`,
    );
  } else {
    modal(
      "采页 · 采集小说",
      `<form id="collect"><label>目录或章节网址<input autofocus type="url" id="url" required placeholder="https://" value="${esc(address)}"></label><p class="muted">只采集已获授权的公开页面。先读取目录并选择章节，核对后再加入书稿。稍后可从「采集记录」继续。</p><div class="actions">${button("dismiss", "取消")}<button class="primary">读取目录</button></div></form>`,
    );
    $("collect").onsubmit = (event) => {
      event.preventDefault();
      readCatalog($("url").value);
    };
  }
  const input = $(target ? "extraURL" : "url");
  input.oninput = () => collectionAddresses.set(target, input.value);
}
function collecting(target, token) {
  return target === state?.id && token === dialogVersion && $("modal").open;
}
function collectionError(e) {
  return e instanceof TypeError ? "连接中断，请检查网络后重试。" : e.message;
}
async function readCatalog(address) {
  const pid = state?.id, url = address.trim();
  collectionAddresses.set(pid, url);
  if (!url) return notify("请输入公开目录或章节的网址。");
  const token = modal("采页 · 读取目录", `<p role="status">正在读取公开页面…</p>${button("web", "返回")}`);
  let catalog;
  try {
    catalog = await api("/catalog", { url });
  } catch (e) {
    if (collecting(pid, token)) {
      web();
      notify(collectionError(e));
    }
    return;
  }
  if (!collecting(pid, token)) return;
  catalogRequest = { pid, url };
  const entries = catalog.chapters.map((c) =>
    `<label class="inline"><input type="checkbox" value="${esc(c.id)}" checked>${esc(c.title)}</label>`,
  ).join("");
  const target = state ? "追加到《" + state.metadata.title + "》" : "新建本地书稿";
  modal("采页 · 选择章节", `<h3>${esc(catalog.title)}</h3>
    <p>${esc(catalog.author || "作者待补充")} · ${catalog.chapters.length} 个页面 · ${esc(target)}</p>
    <label class="inline"><input id="allPages" type="checkbox" checked>全选</label>
    <div id="catalogPages">${entries}</div>
    <div class="actions">${button("web", "返回")}${button("collectPages", "开始采集", "primary")}</div>`, true);
  const pages = $("catalogPages"), all = $("allPages");
  pages.onchange = () => {
    const count = pages.querySelectorAll(":checked").length;
    all.checked = count === catalog.chapters.length;
    all.indeterminate = count > 0 && !all.checked;
    actionEl("collectPages").disabled = !count;
    actionEl("collectPages").textContent = "采集所选 " + count + " 页";
  };
  all.onchange = () => {
    for (const input of pages.querySelectorAll("input")) input.checked = all.checked;
    pages.onchange();
  };
  pages.onchange();
}
async function collectPages() {
  const { pid, url } = catalogRequest;
  if (pid !== state?.id) return;
  const selected = Array.from($("catalogPages").querySelectorAll(":checked"), (input) => input.value);
  const guard = dialogVersion;
  if (!pid) {
    const book = await api("/projects", {});
    if (!collecting(pid, guard)) return;
    await open(book);
  } else {
    await save();
    if (!collecting(pid, guard)) return;
  }
  const target = state.id;
  collectionAddresses.set(target, url);
  // A lost POST reply may hide a job that is already running. Retry it by ID.
  let request = pendingCollections.get(target);
  if (!request || request.url !== url || request.selected.join() !== selected.join()) {
    request = { task: "create", url, selected, request_id: requestId() };
    pendingCollections.set(target, request);
  }
  const token = modal("采页 · 采集小说", "正在建立采集任务…");
  let created;
  try {
    created = await api(project("collection"), request);
  } catch (e) {
    if (collecting(target, token)) {
      web();
      notify(collectionError(e) + " 请先查看采集记录，或用原网址和相同选章重试。");
    }
    return;
  }
  if (pendingCollections.get(target) === request) pendingCollections.delete(target);
  if (collecting(target, token)) await monitor(created.id);
}
async function cleanup() {
  const pid = state.id;
  const token = modal("噪声处理", '<p role="status">正在读取采集记录…</p>');
  let history;
  try {
    history = await api(project("cleanup"));
    if (history.revision !== state?.revision) throw Error("书稿已更新，请重新打开。");
  } catch (e) {
    if (collecting(pid, token)) modal("噪声处理", `<p role="alert">${esc(collectionError(e))}</p>`);
    return;
  }
  if (!collecting(pid, token)) return;
  const rows = history.chapters;
  const count = rows.reduce((total, row) => total + row.items.length, 0);
  const incomplete = history.missing || rows.some(row => row.missing);
  const first = rows.find(row => row.id === current && row.items.length) || rows.find(row => row.items.length);
  const summary = count ? `采集时已移除 ${count} 条噪声` :
    rows.length && !incomplete ? "采集时未移除噪声。" : "";
  const missing = incomplete ? "部分章节缺少可核对的历史记录。" :
    !rows.length ? "本书没有可核对的采集去噪记录。" : "";
  const sections = rows.map(row => {
    const label = row.items.length ? `移除 ${row.items.length} 条` : row.missing ? "记录缺失" : "未移除";
    const items = row.items.map((item, index) => {
      const action = item.restored ? '<span role="status">已恢复</span>' : button("restoreText", "恢复原文");
      const reason = `<small>${esc(item.reason)}</small>`;
      const choice = item.restored ? reason : `<label class="inline"><input type="checkbox"
        aria-label="选择${esc(row.title)}第 ${index + 1} 条">${reason}</label>`;
      return `<li data-record="${esc(item.id)}">${choice}
        <p class="sampleText">${esc(item.text)}</p>${action}</li>`;
    }).join("");
    const title = `${esc(row.title)} <small>· ${label}</small>`;
    if (!items) return `<p class="cleanupEmpty">${title}</p>`;
    return `<section><input type="checkbox" aria-label="全选本章 · ${esc(row.title)}">
      <details ${row === first ? "open" : ""}><summary>${title}</summary><ol>${items}</ol></details></section>`;
  }).join("");
  const controls = count ? `<div class="cleanupBar">
    <label class="inline"><input type="checkbox" id="allNoise">全书全选</label>
    ${button("clearNoise", "取消选择")}${button("restoreSelected", "恢复所选（0 条）", "primary")}
    <small id="restoreResult" role="status"></small></div>` : "";
  modal("噪声处理", `<h3>${esc(state.metadata.title)}</h3>${summary ? `<p>${summary}</p>` : ""}
    ${missing ? `<p class="muted">${missing}</p>` : ""}<div class="cleanupHistory">${controls}${sections}</div>`, true);
  if (count) {
    $("dialogbody").querySelector(".cleanupHistory").onchange = ({target}) => {
      if (!target.matches('input[type="checkbox"]')) return;
      if (!target.closest("li")) {
        const group = target.closest("section, .cleanupHistory");
        for (const box of group.querySelectorAll('li input[type="checkbox"]')) box.checked = target.checked;
      }
      noiseSelection();
    };
    noiseSelection();
  }
}
function noiseSelection() {
  function summarize(box, choices) {
    const selected = choices.filter(el => el.checked).length;
    box.disabled = !choices.length;
    box.checked = selected > 0 && selected === choices.length;
    box.indeterminate = selected > 0 && selected < choices.length;
    return selected;
  }
  const boxes = [];
  for (const section of all(".cleanupHistory section")) {
    const choices = [...section.querySelectorAll('li input[type="checkbox"]')];
    summarize(section.firstElementChild, choices);
    boxes.push(...choices);
  }
  const count = summarize($("allNoise"), boxes);
  actionEl("clearNoise").disabled = actionEl("restoreSelected").disabled = !count;
  actionEl("restoreSelected").textContent = `恢复所选（${count} 条）`;
}
function choosePlacement(li, result) {
  const rows = result.placement;
  const context = result.context.map(text => `<p class="sampleText">${esc(text)}</p>`);
  const options = rows.map((row, i) => option(i, `${i + 1} · ${row.title} · ${row.text.slice(0, 60)}`)).join("");
  const form = document.createElement("fieldset");
  form.dataset.revision = state.revision;
  form.innerHTML = `<legend>原位置无法确定，请选择插入点</legend>
    ${context[0] ? `<small>原位置之前</small>${context[0]}` : ""}
    ${context[1] ? `<small>原位置之后</small>${context[1]}` : ""}
    <label>当前书稿中的段落<select><option value="">请选择…</option>${options}</select></label>
    <p class="sampleText"></p><label hidden>段内插入位置（留空则另起一段）
    <input type="number" min="0" step="1" placeholder="在第几个字符后，0 表示段首"></label>
    <div class="actions">${button("cancelRestore", "取消")}${button("insertText", "在此段后恢复", "primary")}</div>`;
  const select = form.querySelector("select"), offset = form.querySelector("input");
  const insert = actionEl("insertText", form);
  offset.oninput = () => { insert.textContent = offset.value ? "在段内恢复" : "在此段后恢复"; };
  select.onchange = () => {
    const row = rows[select.value];
    offset.parentElement.hidden = !row?.inline;
    offset.value = "";
    offset.max = [...(row?.text || "")].length;
    offset.oninput();
    form.querySelector("label + p").textContent = row?.text || "";
    insert.disabled = !row;
  };
  select.onchange();
  actionEl("restoreText", li).hidden = true;
  li.append(form);
  select.focus();
}
async function restoreText(b) {
  const li = b.closest("[data-record]");
  const selected = li ? [li] : all('.cleanupHistory li:has(input[type="checkbox"]:checked)');
  const records = selected.map(el => el.dataset.record), pid = state.id, token = dialogVersion;
  const form = li?.querySelector("fieldset");
  let placement;
  if (form) {
    const offset = form.querySelector("input");
    if (!offset.reportValidity()) return;
    placement = { line: +form.querySelector("select").value, offset: offset.value ? offset.valueAsNumber : null };
  }
  await save();
  if (!collecting(pid, token)) return;
  if (form && +form.dataset.revision !== state.revision) throw Error("书稿已更改，请取消后重新选择插入位置。");
  const result = await mutate(project("cleanup"), { revision: state.revision, records, placement });
  if (state?.id !== pid) return;
  if (result.placement) {
    if (collecting(pid, token)) {
      const entry = selected[0];
      entry.closest("details").open = true;
      if (!entry.querySelector("fieldset")) choosePlacement(entry, result);
    }
    return;
  }
  if (result.book.revision !== state.revision) await applyUpdate(result.book, current, true);
  if (!collecting(pid, token)) return;
  const pending = new Set(result.pending);
  for (const entry of selected) {
    const restore = actionEl("restoreText", entry);
    if (pending.has(entry.dataset.record)) {
      entry.closest("details").open = true;
      restore.textContent = "待定位 · 恢复原文";
      continue;
    }
    entry.querySelector("fieldset")?.remove();
    const label = entry.querySelector("label");
    label.replaceWith(label.querySelector("small"));
    const status = document.createElement("span");
    status.setAttribute("role", "status");
    status.tabIndex = -1;
    status.textContent = "已恢复";
    restore.replaceWith(status);
    if (li) status.focus();
  }
  noiseSelection();
  $("restoreResult").textContent = `已恢复 ${selected.length - pending.size} 条` +
    (pending.size ? `，${pending.size} 条待定位，请逐条选择插入位置。` : "");
}
async function historyList() {
  const target = state?.id, token = dialogVersion;
  const jobs = await api(state ? project("collections") : "/collections");
  if (target !== state?.id || token !== dialogVersion) return;
  const names = {
    ready: "可核对",
    failed: "失败",
    running: "采集中",
    cancelled: "已停止",
    interrupted: "已中断",
  };
  modal(
    "采集记录",
    jobs
      .map(
        (j) =>
          `<button class="example" data-do="job" data-project="${esc(j.project_id)}" data-id="${esc(j.id)}">${esc(j.title)} · ${names[j.status] || "准备中"}</button>`,
      )
      .join("") || "<p>还没有采集记录。开始采集后，可在这里查看进度、重试并校对章节。</p>",
  );
}
async function monitor(id) {
  const pid = state.id, guard = dialogVersion;
  let result;
  try {
    result = await api(project("collection?job=" + id));
  } catch (e) {
    if (collecting(pid, guard)) {
      modal("采集任务已建立", `<p>暂时无法读取进度。可稍后从「采集记录」继续。</p>
        <div class="actions">${button("history", "采集记录")}<button class="primary" data-do="job" data-project="${esc(pid)}" data-id="${esc(id)}">重新读取进度</button></div>`);
      notify(collectionError(e));
    }
    return;
  }
  if (!collecting(pid, guard) || result.project_id !== pid || result.id !== id) return;
  job = result;
  collectionAddresses.set(pid, job.url);
  if (job.status === "running") {
    if (!$("log"))
      modal(
        "正在采集与整理",
        `<p>${esc(job.title)}</p><progress aria-label="采集进度"></progress><p id="log" role="status"></p><small>关闭后仍会采集，可从「采集记录」继续查看。</small><div class="actions">${button("cancelJob", "停止采集")}</div>`,
      );
    $("log").textContent = job.logs.at(-1) || "正在读取章节…";
    const token = dialogVersion;
    clock = setTimeout(() => {
      if (collecting(pid, token)) monitor(id).catch(error);
    }, 900);
    return;
  }
  const ready = job.status === "ready";
  const records = job.chapters
    .map((c) => `<details data-chapter="${c.index}"><summary>${esc(c.title)} <small>· ${c.chars} 字</small></summary><p class="sampleText"></p></details>`)
    .join("");
  const edited = planDraft?.id === id && planDraft.text !== job.plan;
  modal(
    ready ? "核对采集内容" : "采集未完成",
    `<h3>${esc(job.title)} · ${job.chapters.length} 章</h3><p>目标书稿 · ${esc(state.metadata.title)}</p><div class="danger">${esc(job.error)}</div>${job.reports.map((t) => `<p>${esc(t)}</p>`).join("")}
 ${records ? `<details open><summary>当前章节及顺序</summary>${records}</details>` : ""}
 ${job.plan ? `<details id="planPanel" ${edited ? "open" : ""}><summary>修改分章方案与去噪选择 · ${job.cleanup.length} 项清理</summary><p>保留段落编号，修改标题或移动整行。可将清理项的「删除」改为「保留」。修改后请重新校对。</p><textarea aria-label="分章与去噪方案" id="plan" spellcheck="false">${esc(edited ? planDraft.text : job.plan)}</textarea></details>` : ""}
 <p class="muted">加入时会跳过已有的相同正文。之后可在工作台修改标题和顺序。</p><div class="actions">${button("web", "修改网址")}${button("retry", "重新采集")}${job.plan ? button("recheck", "重新校对") : ""}${ready && !job.blockers.length ? button("adopt", "加入当前项目", "primary") : ""}</div>`,
    true,
  );
  for (const section of $("dialogbody").querySelectorAll("[data-chapter]")) {
    section.ontoggle = async () => {
      const text = section.querySelector("p");
      if (!section.open || text.textContent) return;
      try {
        const path = project("collection?job=" + id + "&chapter=" + section.dataset.chapter);
        text.textContent = (await api(path)).body;
      } catch (e) {
        if (section.isConnected) error(e);
      }
    };
  }
  if ($("plan")) {
    const input = () => {
      const changed = $("plan").value !== job.plan;
      planDraft = changed ? { id, text: $("plan").value } : null;
      if (actionEl("adopt")) actionEl("adopt").disabled = changed;
    };
    $("plan").oninput = input;
    input();
  }
}
async function jobAction(task) {
  const pid = state?.id;
  if (!pid || job?.project_id !== pid) throw Error("请从当前书的采集记录重新打开任务。");
  const payload = {
    task,
    job: job.id,
    job_revision: job.revision,
    plan: $("plan")?.value,
  };
  if (task === "apply") {
    const result = await update("collection", payload);
    notify(
      result.appended
        ? "已加入 " + result.appended + " 章"
        : "这些正文已加入，现有编辑已保留",
    );
    return;
  }
  clearTimeout(clock);
  const token = dialogVersion;
  const next = await api(project("collection"), payload);
  if (collecting(pid, token)) {
    if (task === "review") planDraft = null;
    await monitor(next.id);
  }
}
async function review() {
  await save();
  const token = modal("核对与导出", "正在核对目录、引用和资源…");
  const [r] = await Promise.all([api(project("report")), refreshExportFolder()]);
  if (token !== dialogVersion) return;
  if (r.revision !== state.revision) throw Error("书稿已更新，请重新打开。");
  const jump = (id, title) =>
    `<button class="jump" data-do="jump" data-id="${esc(id)}">${esc(title)} ${icon("right")}</button>`;
  const hasDefault = exportFolderState.supported && exportFolderState.status !== "unset";
  const altButton = hasDefault
    ? button("epubChoose", nativeSingleExport ? "另选位置导出" : "浏览器直接下载")
    : "";
  modal(
    "核对与导出",
    reviewReport(state, r, jump) + `
    ${exportLocationHint(false)}
    <p class="muted">仅导出当前核对的版本。项目备份含来源和修改，TXT 只含文字。</p><div class="actions">${button("backup", "项目备份")}${!r.errors.length ? button("txt", "确认并导出 TXT") + altButton + button("epub", "确认并导出 EPUB", "primary") : button("dismiss", "返回修正", "primary")}</div>`,
  );
}

function reviewReport(book, r, jump, item) {
  const entries = [];
  function contents(nodes, included = true) {
    const rows = nodes.map(n => {
      entries.push(n);
      const active = included && n.included;
      const label = jump(n.id, (active ? "" : "已排除 · ") + n.title);
      return `<li>${label}${n.children.length ? contents(n.children, active) : ""}</li>`;
    });
    return "<ol>" + rows.join("") + "</ol>";
  }
  const outline = contents(book.tree);
  const notes = [
    ...r.warnings.map((w) => {
      const n = entries.find((e) => w.includes(e.title));
      return n ? jump(n.id, w) : esc(w);
    }),
    ...r.excluded.map((n) => jump(n.id, "已排除 · " + n.title)),
    ...r.duplicates.map(
      (group) =>
        "可能重复" + group.map((n) => jump(n.node_id, n.title)).join(""),
    ),
  ];
  return `<h3>${esc(item?.title || book.metadata.title)}</h3>
    <p class="muted">${item ? `${esc(item.author || "未填写作者")} · ${esc(item.id.slice(0, 8))} · ` : ""}修订版 ${r.revision}</p>
    <div class="counter">${[r.chapters + " 章", r.chars.toLocaleString() + " 字", r.images + " 幅插图"].map((v) => "<b>" + v + "</b>").join("")}</div><p class="${r.errors.length ? "danger" : "success"}">${r.errors.length ? r.errors.map(esc).join("<br>") : icon("check") + "目录与文件引用检查通过"}</p>${notes.map((n) => `<div class="note">${n}</div>`).join("")}<details><summary>收录来源 · ${r.sources.length} 份</summary>${r.sources.map(s => `<p>${esc(s.filename)} · 纳入 ${s.included} / ${s.total} 段，排除 ${s.excluded} 段</p>`).join("")}</details>
    <details><summary>核对完整目录</summary>${outline}</details>`;
}

function showSingleExportFolderError(reason, extra = {}) {
  pendingSingleExport = {id: state.id, revision: state.revision, ...extra};
  const altAction = extra.blob ? "singleFallbackDownload" : "epubChoose";
  const altLabel = nativeSingleExport ? "本次另选位置" : "改用浏览器下载";
  modal(
    "无法写入默认导出位置",
    `<p role="alert" class="danger">${esc(reason)}</p>
      <p class="muted">当前书稿版本确认不受影响，已有文件未被覆盖。可重新选择默认导出位置后重试，或本次改用其他保存方式。</p>
      <div class="actions">${button("review", "返回核对")}${button("singleRechooseDefault", "重新选择默认位置")}${button(altAction, altLabel)}${button("singleRetryDefault", "重试导出", "primary")}</div>`,
  );
}

function exportFilename(kind) {
  const backup = kind === "bundle";
  const title =
    state.metadata.title +
    (state.target_title ? " · " + state.target_title : "") +
    (state.edition || "");
  return (
    (new TextEncoder().encode(title).length > 220
      ? Array.from(title).slice(0, 50).join("") + "-" + state.id.slice(0, 8)
      : title) + (backup ? ".epubstudio" : kind === "txt" ? ".txt" : ".epub")
  );
}

async function download(kind, mode = "default") {
  const backup = kind === "bundle";
  const epubDefault = kind === "export" && mode === "default";
  if (epubDefault && !nativeSingleExport && webDirSupported() && webExportHandle &&
      exportFolderState.status === "prompt") {
    const auth = await reauthorizeWebExportFolder();
    if (!auth.ok) {
      showSingleExportFolderError(auth.error);
      return;
    }
  }
  if (epubDefault && !nativeSingleExport && exportFolderState.status === "invalid") {
    showSingleExportFolderError(exportFolderState.reason || "默认导出位置不可用，请重新选择。");
    return;
  }
  if (!backup) await api(project("confirm"), { revision: state.revision });
  if (epubDefault && nativeSingleExport && exportFolderState.status !== "unset") {
    const res = await nativeSingleExport.postMessage({id: state.id, revision: state.revision});
    if (res?.folder) exportFolderState = res.folder;
    if (res?.status === "saved") {
      dismiss();
      notify(`已导出到「${res.folderName}」：${res.name}`);
      return;
    }
    if (res?.status === "folder_invalid" || res?.status === "write_error") {
      showSingleExportFolderError(res.error || "默认导出位置不可用，请重新选择或本次另选位置。");
      return;
    }
    if (res?.status === "error") throw Error(res.error || "导出失败，请重试。");
    if (res?.status !== "unset") throw Error("导出未完成，请重试。");
  }
  const blob = await api(
    project(kind),
    backup ? undefined : { revision: state.revision },
    "blob",
  );
  const name = exportFilename(kind);
  if (epubDefault && !nativeSingleExport && webDirSupported() && webExportHandle &&
      exportFolderState.status === "ready") {
    try {
      const savedName = await writeBlobToWebDirectory(webExportHandle, blob, name);
      dismiss();
      notify(`已导出到「${webExportHandle.name || "已选文件夹"}」：${savedName}`);
      return;
    } catch {
      exportFolderState = {
        supported: true, status: "invalid", name: webExportHandle.name || "原默认导出位置",
        path: "", reason: "写入默认导出位置失败，权限可能已撤销或文件夹不可写，请重新选择或改用浏览器下载。",
      };
      showSingleExportFolderError(exportFolderState.reason, {blob, name});
      return;
    }
  }
  saveBlob(blob, name);
  dismiss();
  notify("已生成 " + name);
}
function saveBlob(blob, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}

async function shift(by) {
  const n = node(),
    index = n.index + by;
  if (!flattened.some((e) => e.parent === n.parent && e.index === index))
    throw Error("已在这一层的边界。");
  await edit(
    [{ op: "move", id: current, parent_id: n.parent, index }],
    "调整顺序",
  );
}

async function rememberChapter() {
  if (!node()?.enabled || !node().segments.length) return;
  try {
    await api(project("bookmark"), { node: current });
  } catch {
    notify("未能保存阅读位置，下次打开时请从目录选章。");
  }
}
async function go(id) {
  if (!id) return;
  await save();
  closeDrawer();
  if (small.matches && mode) setPane(null);
  if (id !== current) {
    $("reference").value = "";
    $("scope").value = "chapter";
  }
  await select(id);
  await rememberChapter();
}
async function setPreview(value) {
  if (value === preview) return;
  await save();
  preview = value;
  await select(current, true);
}
async function perform(action, b) {
  if (actionBusy) return;
  actionBusy = true;
  if (b) b.setAttribute("aria-busy", "true");
  if (!state) actionEl("shelfExport").disabled = true;
  $("warning").textContent = "";
  try {
    await action();
  } catch (e) {
    error(e);
  } finally {
    if (b) b.removeAttribute("aria-busy");
    actionBusy = false;
    if (!state) actionEl("shelfExport").disabled = !shelfSelection.size;
  }
}
const actions = {
  shelfSidebar: () => showShelfSidebar($("shelfSidebar").hidden),
  shelfHome: () => {
    $("search").value = "";
    shelf();
    $("libraryTitle").focus();
  },
  shelfMenu: (b) => {
    const menu = $(b.getAttribute("aria-controls"));
    const show = menu.hidden;
    closeShelfMenu();
    if (show) {
      menu.hidden = false;
      b.setAttribute("aria-expanded", "true");
      menu.querySelector("button:enabled").focus();
    }
  },
  shelfAgent: chooseShelfAgent,
  startShelfAgent: () => openShelfAgent($("agentBook").value),
  agentImport: () => {
    dismiss();
    actions.import();
  },
  shelfOpen: () => actions.open($("shelf").querySelector('[aria-pressed="true"]')),
  shelfClear: () => {
    shelfSelection.clear();
    shelfAnchor = null;
    updateCount();
  },
  shelfSelectAll: () => {
    shelfSelection = new Set(shelfBooks.map((b) => b.id));
    shelfAnchor = null;
    updateCount();
  },
  shelfExport: () => exportShelf(),
  batchList: () => showBatch(),
  batchRefresh: () => recheckBatch(shelfBatch.items),
  batchReview: b => reviewBatchBook(shelfBatch.items[b.dataset.index]),
  batchConfirm: confirmBatchBook,
  batchWrite: () => writeBatch("default"),
  batchWriteChoose: () => writeBatch("choose"),
  batchChooseDefault: async () => {
    const res = await chooseExportFolder();
    if (!shelfBatch) return;
    if (res.cancelled) return showBatch("已取消选择，保留原有默认导出位置设置。", "muted");
    if (res.error) return showBatch(res.error, "danger");
    shelfBatch.folderIssue = false;
    showBatch(`默认导出位置已更新为「${exportFolderState.name}」，可继续导出。`, "success");
  },
  chooseExportFolder: async () => {
    const res = await chooseExportFolder();
    if (res.cancelled) return updateExportLocationSection("已取消选择，保留原有设置。");
    if (res.error) return updateExportLocationSection(res.error, "danger");
    updateExportLocationSection(`已授权默认导出位置：${exportFolderState.name}`, "success");
  },
  reauthorizeExportFolder: async () => {
    const res = await reauthorizeWebExportFolder();
    if (!res.ok) return updateExportLocationSection(res.error, "danger");
    updateExportLocationSection(`已重新授权：${exportFolderState.name}`, "success");
  },
  clearExportFolder: async () => {
    await clearExportFolder();
    updateExportLocationSection("已清除默认导出位置。");
  },
  singleChooseDefaultFromReview: async () => {
    const res = await chooseExportFolder();
    if (res.cancelled) return notify("已取消选择，保留原有设置。");
    if (res.error) return notify(res.error);
    await review();
  },
  singleRechooseDefault: async () => {
    const res = await chooseExportFolder();
    if (res.cancelled) return notify("已取消选择，保留原有设置。");
    if (res.error) return showSingleExportFolderError(res.error, pendingSingleExport || {});
    if (pendingSingleExport?.blob && webExportHandle && exportFolderState.status === "ready") {
      try {
        const savedName = await writeBlobToWebDirectory(webExportHandle, pendingSingleExport.blob, pendingSingleExport.name);
        dismiss();
        notify(`已导出到「${webExportHandle.name || "已选文件夹"}」：${savedName}`);
        return;
      } catch {}
    }
    await download("export", "default");
  },
  singleRetryDefault: () => download("export", "default"),
  singleFallbackDownload: () => {
    if (!pendingSingleExport?.blob) return download("export", "choose");
    const {blob, name} = pendingSingleExport;
    saveBlob(blob, name);
    dismiss();
    notify("已生成 " + name);
  },
  batchEdit: async () => {
    const token = dialogVersion;
    const book = await api("/projects/" + shelfBatch.current.item.id);
    if (token === dialogVersion) await open(book);
  },
  batchPreview: b => {
    const {item, revision} = shelfBatch.current;
    const frame = $("batchPage");
    frame.src = `${base}/api/projects/${item.id}/preview?node=${encodeURIComponent(b.dataset.id)}&r=${revision}`;
    frame.hidden = false;
    frame.scrollIntoView({block: "nearest"});
  },
  shelfDelete: () => {
    pendingShelfDelete = books.filter((b) => shelfSelection.has(b.id));
    modal(
      "删除书架项目",
      `<p>将所选 ${pendingShelfDelete.length} 本书及草稿移入「最近删除」？</p>
      <ul>${pendingShelfDelete.map((b) => "<li>" + shelfLabel(b) + "</li>").join("")}</ul>
      <p class="muted">可以恢复。导入源文件和已导出的文件会保留。</p><div class="actions"><button data-do="dismiss" autofocus>取消</button>${button("shelfConfirmDelete", "移入最近删除", "dangerButton")}</div>`,
    );
  },
  shelfConfirmDelete: () => changeShelf(pendingShelfDelete, false),
  shelfRestore: () => changeShelf(pendingShelfRestore, true),
  shelfTrash: async () => {
    deletedBooks = await api("/trash");
    modal(
      "最近删除",
      deletedBooks
        .map(
          (b) =>
            `<div class="deletedRow"><div>${shelfLabel(b)}</div><button class="border" data-do="restoreOne" data-id="${esc(b.id)}">恢复</button></div>`,
        )
        .join("") || "<p>暂时没有删除的书。</p>",
    );
  },
  restoreOne: (b) => {
    pendingShelfRestore = deletedBooks.filter((book) => book.id === b.dataset.id);
    return changeShelf(pendingShelfRestore, true);
  },
  transfer: beginTransfer,
  ...transferActions,
  ...bindingActions,
  skipPage: () => $(preview ? "preview" : "page").focus(),
  skipTools: () => actionEl("style").focus(),
  recover: downloadDraft,
  saveAgain: save,
  home,
  web,
  import: () => pick(".txt,.epub,.epubstudio", importFile),
  open: async (b) => open(await api("/projects/" + b.dataset.id)),
  grid: () => {
    $("shelf").classList.remove("list");
    pressed("grid", true);
    pressed("list", false);
    shelf();
  },
  list: () => {
    $("shelf").classList.add("list");
    pressed("grid", false);
    pressed("list", true);
    shelf();
  },
  help: () =>
    modal(
      "使用合页",
      "<p>拖入 TXT、可重排 EPUB 或项目备份，或通过网页采集已获授权的作品。</p><p>「合并书籍」将多本书按顺序合成一本新 EPUB。要向已打开的书追加章节，选择「添加内容」。</p><p>在「排版迁移」选择母版，添加一本或多本书，逐章预览后生成独立的新书。TXT 和 EPUB 可直接使用，MOBI 需要本地 Calibre。成功的书可分别下载或打包下载。</p><p>点击段落编辑，按 ⌘ / Ctrl + S 保存。用「整理章节」调整结构。切换至预览查看成书效果，导出前核对提示。</p><p>Agent 可选，需要配置模型。建议可以逐项核对、应用和撤销。</p>",
    ),
  settings: configure,
  newChat: resetConversation,
  configure: () => configureSave(),
  test: () => configureSave(true),
  clearKey: () => configureSave(false, true),
  reset: () => modal("清空 Agent 设置？",
    "<p>将移除当前实例保存的接口、模型和密钥。已有书稿会保留。</p>" +
    '<div class="actions">' + button("settings", "返回设置") + button("confirmReset", "确认清空", "dangerButton") + '</div>'),
  confirmReset: async () => {
    await api("/settings", { clear: true });
    await loadSettings();
    dismiss();
    notify("设置已清空");
  },
  dismiss,
  left: catalog,
  closePanel: () => changePane(null),
  style: () => changePane("style"),
  info: () => changePane("info"),
  agent: () => changePane("agent"),
  fold: (b) => {
    const id = b.dataset.id;
    if (folded.has(id)) folded.delete(id);
    else folded.add(id);
    tree();
    document.querySelector('[data-do=fold][data-id="' + id + '"]').focus();
  },
  chapter: (b) => go(b.dataset.id),
  jump: (b) => {
    dismiss();
    preview = false;
    return go(b.dataset.id);
  },
  prev: (b) => go(b.dataset.id),
  next: (b) => go(b.dataset.id),
  editMode: () => setPreview(false),
  preview: () => setPreview(true),
  save: () => save(),
  savePanel: async () => {
    await save();
    notify("更改已保存");
  },
  resetDraft: () => {
    draft = false;
    showPanel(mode);
    status();
  },
  undo: () => update("undo"),
  redo: () => update("redo"),
  review,
  epub: () => download("export", "default"),
  epubChoose: () => download("export", "choose"),
  txt: () => download("txt"),
  backup: () => download("bundle"),
  add: async () => {
    const pid = state.id;
    await save();
    if (state?.id === pid) web();
  },
  extra: () => { readCatalog($("extraURL").value); },
  collectPages,
  source: () => pick(".txt,.epub", async files => {
      const failures = [];
      for (const file of files) {
        try { await upload(file, "source"); }
        catch (e) { failures.push(esc(file.name) + " · " + esc(e.message)); }
      }
      if (failures.length) modal("部分内容未添加", failures.join("<br>") +
        '<div class="actions">' + button("dismiss", "完成") + button("source", "重新选择", "primary") + '</div>');
      else notify("已追加 " + files.length + " 份内容，可在目录中调整顺序。");
    }, true),
  history: historyList,
  cleanup,
  restoreText,
  restoreSelected: restoreText,
  clearNoise: () => {
    for (const box of all('.cleanupHistory li input[type="checkbox"]')) box.checked = false;
    noiseSelection();
  },
  insertText: restoreText,
  cancelRestore: (b) => {
    const restore = actionEl("restoreText", b.closest("li"));
    b.closest("fieldset").remove();
    restore.hidden = false;
    restore.focus();
  },
  jobs: historyList,
  job: async (b) => {
    if (!state) {
      const token = dialogVersion;
      const book = await api("/projects/" + b.dataset.project);
      if (!collecting(undefined, token)) return;
      await open(book);
      modal("采集记录", "正在读取…");
    }
    if (state.id === b.dataset.project) await monitor(b.dataset.id);
  },
  retry: () => jobAction("download"),
  recheck: () => jobAction("review"),
  adopt: () => jobAction("apply"),
  cancelJob: () => jobAction("cancel"),
  structure: async () => {
    await save();
    structure();
  },
  rename: async () => {
    await save();
    rename();
  },

  up: () => shift(-1),
  down: () => shift(1),
  include: () =>
    edit(
      [{ op: "include", id: current, included: !node().included }],
      "调整纳入范围",
    ),
  renameSave: () =>
    edit(
      [
        {
          op: "rename",
          id: current,
          title: $("renameTo").value,
          sync_body: $("syncTitle").checked,
        },
      ],
      "修改章名",
    ),
  move: () =>
    edit(
      [{ op: "move", id: current, parent_id: $("parent").value || null }],
      "移动目录",
    ),
  group: async () => {
    const result = await edit([{op: "group", title: $("groupTitle").value}], "新建分组");
    await go(result.created_ids[0]);
  },
  volume: () =>
    edit(
      [
        {
          op: "volume",
          id: current,
          last: $("end").value,
          title: $("volumeTitle").value,
        },
      ],
      "分卷",
    ),
  ungroup: () => edit([{ op: "ungroup", id: current }], "解除分卷"),
  split: async () => {
    const line = +$("line").value;
    const result = await edit(
      [
        {
          op: "split",
          id: current,
          line,
          offset: line === selectedLine?.line ? selectedLine.start : 0,
        },
      ],
      "手动分章",
    );
    await go(result.created_ids[0]);
  },
  merge: () =>
    edit(
      [
        {
          op: "merge",
          id: current,
          next: flattened.find(
            (n) => n.parent === node().parent && n.index === node().index + 1,
          )?.id,
        },
      ],
      "合并章节",
    ),

  cover: () => pick(".png,.jpg,.jpeg", (f) => upload(f, "cover")),
  templateCover: () =>
    edit([{ op: "cover", kind: "template" }], "使用模板封面"),
  noCover: () => edit([{ op: "cover", kind: "none" }], "移除封面"),
  asset: () => pick(".png,.jpg,.jpeg", (f) => upload(f, "cover_asset")),
  template: async () => {
    await save();
    modal("借用 EPUB 排版", `<p>选择一本 EPUB，为《${esc(state.metadata.title)}》统一排版。已导入的内容会保留，可撤销。</p>
      <label class="inline"><input id="includeTemplate" type="checkbox">同时收录模板正文</label>
      <div class="actions">${button("dismiss", "取消")}${button("templateFile", "选择模板 EPUB", "primary")}</div>`);
  },
  templateFile: () => {
    const include = $("includeTemplate").checked;
    pick(".epub", file => upload(file, "template", include));
  },

  reference: () => {
    reference($("reference").hidden);
    resetContext();
  },
  detect: () => example("按正文中的卷章标题分章", "book"),
  noise: () => example("找出并删除本章的站点广告", "chapter"),
  copy: () => {
    const src =
      chapters().find((n) => /^第\s*[三3]\s*章/.test(n.title)) || chapters()[2];
    if (!src) throw Error("请选择排版参考，再指定已有章节或模板。");
    reference(true);
    $("reference").value = src.id;
    example("把「" + src.title + "」的排版套用到全书", "book");
  },
  stop: () => {
    stopTurn();
    welcome("已取消，指令已保留。");
  },
  apply: () => decide(true),
  discard: () => decide(false),
};
for (const event of ["focusin", "pointerdown"]) {
  document.addEventListener(event, (e) => {
    if (!e.target.closest(".shelfPopup")) closeShelfMenu();
  });
}
$("shelf").onclick = (e) => {
  const row = e.target.closest(".book");
  if (row && !actionBusy) selectBook(row, e);
};
$("shelf").ondblclick = (e) => {
  const row = e.target.closest(".book");
  if (row) perform(() => actions.open(row), row);
};
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-do]");
  if (!b || b.disabled) return;
  e.preventDefault();
  if (b.dataset.do === "batchConfirm" && e.detail > 1) return;
  if (b.dataset.do === "resend") {
    sendMessage().catch(error);
    return;
  }
  if (b.dataset.do === "dismiss") {
    dismiss();
    return;
  }
  if (b.dataset.do === "stopTransfer" && transfer) {
    transfer.stop = true;
    b.disabled = true;
    b.textContent = "正在停止…";
    return;
  }
  if (b.closest(".shelfMenu")) closeShelfMenu(true);
  perform(() => actions[b.dataset.do](b), b);
});
document.onkeydown = (e) => {
  if (e.isComposing || e.keyCode === 229) return;
  if ($("modal").open) {
    if (e.key === "Escape" && !e.defaultPrevented) {
      e.preventDefault();
      dismiss();
    }
    return;
  }
  if (!state && !actionBusy) {
    const row = e.target.closest(".book");
    if (e.key === "Escape" && e.target.closest(".shelfPopup")) closeShelfMenu(true);
    else if (e.key === "Escape" && e.target !== $("search")) actions.shelfClear();
    if (row && ["ArrowUp", "ArrowDown"].includes(e.key) && $("shelf").classList.contains("list")) {
      e.preventDefault();
      const next = e.key === "ArrowDown" ? row.nextElementSibling : row.previousElementSibling;
      if (next?.classList.contains("book")) {
        next.focus();
        if (e.shiftKey) {
          if (!shelfAnchor) {
            shelfAnchor = row.dataset.id;
            shelfRangeBase = null;
          }
          selectBook(next, e);
        }
      }
    }
    if (row && e.key === "Enter") {
      e.preventDefault();
      perform(() => actions.open(row), row);
    }
    if (row && (e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "a") {
      e.preventDefault();
      actions.shelfSelectAll();
    }
  }
  if (state && (e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") {
    e.preventDefault();
    perform(save);
  }
  if (state && e.key === "Escape" && mode && !$("drawer").open) {
    e.preventDefault();
    perform(() => changePane(null));
  }
};
const manuscript = manuscriptEditor($("page"));
home().catch(error);
