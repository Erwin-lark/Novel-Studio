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
const paths = {
  link: "M10 14a5 5 0 0 0 7 0l4-4a5 5 0 0 0-7-7l-2 2 M14 10a5 5 0 0 0-7 0l-4 4a5 5 0 0 0 7 7l2-2",
  upload: "M12 16V3m-6 6 6-6 6 6M3 14v6h18v-6",
  arrow: "M3 12h18m-7-7 7 7-7 7",
  help: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M9 9a3 3 0 1 1 5 2.3c-1 .7-2 1-2 2.7m0 3v.2",
  settings:
    "M9 3l1-2h4l1 2 2 1 3-.1 2 3.6-1.7 2.5v4l1.7 2.5-2 3.5-3-.2-2 1-1 2h-4l-1-2-2-1-3 .2-2-3.5L3.7 14v-4L2 7.5 4 4h3z M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0m-2 5 6 6",
  grid: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  list: "M3 5h1m4 0h13M3 12h1m4 0h13M3 19h1m4 0h13",
  cloud:
    "M6 19a4.5 4.5 0 0 1-.5-9A7 7 0 0 1 19 9a5 5 0 0 1-.5 10z M9 12l2 2 4-4",
  undo: "M9 4 3 10l6 6M4 10h11a5 5 0 0 1 0 10h-3",
  redo: "M15 4l6 6-6 6m5-6H9a5 5 0 0 0 0 10h3",
  eye: "M2 12Q12-4 22 12 12 28 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0",
  export: "M14 3h7v7m0-7L10 14m-1-9H3v16h16v-6",
  close: "M5 5 19 19M19 5 5 19",
  plus: "M12 3v18M3 12h18",
  history: "M2 5v6h6M3 11a9 9 0 1 1 2 7m7-11v6l4 2",
  panel: "M2 4h20v16H2zM9 4v16",
  edit: "M4 16 17 3l4 4-13 13-5 1zM14 6l4 4",
  check: "M3 12l6 6L21 5",
  spark: "M12 1Q12 12 1 12q11 0 11 11 0-11 11-11Q12 12 12 1Z",
  up: "M5 15l7-7 7 7",
  down: "M5 9l7 7 7-7",
  send: "M3 3l19 9-19 9 4-9zM7 12h14",
  file: "M5 2h9l5 5v15H5zM14 2v6h5M9 13h6M9 17h4",
  folder: "M2 5h8l2 2h10v13H2z",
  more: "M5 12h.4m6.4 0h.4m6.4 0h.4",
  right: "M9 5l7 7-7 7",
};
const icon = (name) =>
  `<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${name === "more" ? 3 : 1.65}" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]}"/></svg>`;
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
const active = (name, on) =>
  all(`[data-do="${name}"]`).forEach((b) => b.classList.toggle("on", on));
const small = matchMedia("(max-width:1100px)");
let state,
  current,
  chapter,
  proposal,
  settings,
  books = [],
  flattened = [],
  dirty = false,
  selection,
  selectedLine,
  mode = "agent",
  job,
  picker,
  clock,
  toastTimer,
  writing,
  preview = false,
  generation = 0;
const folded = new Set();
const project = (path) => "/projects/" + state.id + (path ? "/" + path : "");
const node = () => flattened.find((n) => n.id === current);
function notify(message) {
  if ($("modal").open) {
    $("warning").textContent = message;
    return;
  }
  const toast = $("toast");
  if (small.matches && $("chat").getClientRects().length)
    $("chat").before(toast);
  else document.body.append(toast);
  toast.hidden = false;
  $("toast").textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("toast").hidden = true), 4000);
}
function clearNotice() {
  clearTimeout(toastTimer);
  $("toast").hidden = true;
  $("toast").textContent = "";
}
function error(e) {
  notify(e.message || String(e));
}
async function api(path, body, format = "json") {
  const options =
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "X-Studio-Request": "1" },
          body: body instanceof File ? body : JSON.stringify(body),
        };
  const response = await fetch(base + "/api" + path, options);
  if (!response.ok) throw Error((await response.json()).error || "操作失败");
  return format === "blob" ? response.blob() : response.json();
}
function modal(title, html, big = false) {
  clearTimeout(clock);
  $("modal").classList.toggle("big", big);
  $("caption").textContent = title;
  $("warning").textContent = "";
  $("dialogbody").innerHTML = html;
  $("modal").showModal();
}
function dismiss() {
  clearTimeout(clock);
  $("modal").close();
  $("dialogbody").replaceChildren();
}
$("modal").addEventListener("cancel", () => {
  clearTimeout(clock);
  $("dialogbody").replaceChildren();
});
function pick(accept, action) {
  picker = action;
  $("picker").value = "";
  $("picker").accept = accept;
  $("picker").click();
}
$("picker").onchange = () => {
  if ($("picker").files.length) picker($("picker").files[0]).catch(error);
};
function cover(index, title) {
  const palettes = [
    ["#dcddff", "#9298eb", "#3d429e", "#fffaf2"],
    ["#102b55", "#28639d", "#123c73", "#c7e2ef"],
    ["#fff6ea", "#f3d2b8", "#e97d51", "#f39964"],
    ["#eff4f0", "#9ebab0", "#476b6b", "#fffef9"],
  ];
  const [bg, mid, fg, sun] = palettes[index % 4];
  const art =
    index % 4 === 1
      ? Array.from(
          { length: 25 },
          (_, i) =>
            `<path fill="none" stroke="#6ad5f1" stroke-width=".55" d="M-10 ${160 + i * 2}Q55 ${180 - i} 111 ${120 + i * 3} T230 ${110 + i * 5}"/>`,
        ).join("")
      : `<circle cx="145" cy="110" r="${index % 4 === 2 ? 36 : 15}" fill="${sun}"/><path d="M0 185L79 137 200 198V280H0Z" fill="${mid}"/><path d="M0 244L200 153V280H0Z" fill="${fg}"/><path d="M105 206Q190 222 100 234T29 280" stroke="white" stroke-width="2" fill="none"/>`;
  return `<div class="cover"><svg viewBox="0 0 200 278"><rect width="200" height="278" fill="${bg}"/>${art}</svg><b class="${index % 4 === 1 ? "light" : ""}">${esc(title)}</b></div>`;
}
function shelf() {
  const filtered = books.filter((b) =>
    b.title.toLowerCase().includes($("search").value.toLowerCase()),
  );
  if ($("sort").value === "title")
    filtered.sort((a, b) => a.title.localeCompare(b.title, "zh"));
  $("shelf").innerHTML =
    filtered
      .map(
        (b, i) =>
          `<button class="book" data-do="open" data-id="${esc(b.id)}"><div class="art">${b.cover ? `<img class="cover" alt="" src="${base}/api/projects/${esc(b.id)}/cover?r=${b.revision}">` : cover(i, b.title)}</div><strong>${esc(b.title)}</strong><small>${b.chapters} 章 · ${new Date(b.updated).toLocaleDateString("zh-CN")}</small></button>`,
      )
      .join("") ||
    `<div class="empty">${books.length ? "没有匹配的项目" : "采集网页或导入文件后，可以在这里继续编辑。"}</div>`;
}
$("search").oninput = shelf;
$("sort").onchange = shelf;
async function home() {
  await save();
  state = null;
  proposal = null;
  generation++;
  $("home").hidden = false;
  $("work").hidden = true;
  document.title = "合页 · Novel Studio";
  books = await api("/projects");
  shelf();
}
function panels() {
  $("work").classList.toggle("hide-left", small.matches);
  $("work").classList.toggle("hide-right", small.matches);
}
small.onchange = panels;
function toggle(side, show) {
  const name = "hide-" + side;
  if (small.matches)
    $("work").classList.add(side === "left" ? "hide-right" : "hide-left");
  $("work").classList.toggle(
    name,
    show === undefined ? !$("work").classList.contains(name) : !show,
  );
}
function tree() {
  const q = $("find").value.toLowerCase();
  flattened = [];
  function visit(items, parent = null, enabled = true) {
    let html = "";
    items.forEach((n, i) => {
      const opened = !folded.has(n.id) || q,
        group = n.children.length > 0;
      flattened.push({
        ...n,
        parent,
        index: i,
        enabled: enabled && n.included,
      });
      const children = visit(n.children, n.id, enabled && n.included);
      if (q && !n.title.toLowerCase().includes(q) && !children) return;
      html += `<div class="row ${current === n.id ? "active" : ""} ${group ? "group" : ""} ${enabled && n.included ? "" : "disabled"}">${group ? `<button data-do="fold" data-id="${n.id}" title="折叠目录">${icon(opened ? "down" : "right")}</button>` : ""}<button class="stretch" data-do="chapter" data-id="${n.id}" title="${esc(n.title)}">${icon(group ? "folder" : "file")}<span>${esc(n.title)}</span></button><button class="more" data-do="more" data-id="${n.id}" title="章节操作">${icon("more")}</button></div>`;
      if (opened && children) html += `<div class="branch">${children}</div>`;
    });
    return html;
  }
  $("tree").innerHTML = visit(state.tree) || '<p class="muted">暂无章节</p>';
}
$("find").oninput = tree;
function status(label = "已保存") {
  $("saved").innerHTML = icon("cloud") + label;
}
function refresh(next) {
  state = next;
  $("title").textContent = state.metadata.title;
  document.title = state.metadata.title + " · 合页";
  all('[data-do="undo"]').forEach((b) => (b.disabled = !state.can_undo));
  all('[data-do="redo"]').forEach((b) => (b.disabled = !state.can_redo));
  tree();
  status();
}
async function open(next) {
  dismiss();
  $("home").hidden = true;
  $("work").hidden = false;
  panels();
  folded.clear();
  $("find").value = "";
  dirty = false;
  proposal = null;
  preview = false;
  current = null;
  mode = "agent";
  job = null;
  active("preview", false);
  refresh(next);
  $("message").value = "";
  $("scope").value = "chapter";
  $("reference").value = "";
  $("reference").hidden = true;
  $("asset").hidden = true;
  await select(
    flattened.find((n) => n.enabled && n.segments.length)?.id ||
      flattened[0]?.id,
  );
  welcome();
  await loadSettings();
}
function clearSelection() {
  selection = null;
  selectedLine = null;
  $("selection").hidden = true;
  $("scope").options[2].disabled = true;
  if ($("scope").value === "selection") $("scope").value = "chapter";
  all(".marked").forEach((p) => p.classList.remove("marked"));
}
async function select(id) {
  const version = ++generation;
  current = id;
  tree();
  clearSelection();
  chapter = null;
  dirty = false;
  $("paper").scrollTop = 0;
  const n = node();
  $("paper").hidden = preview && !!n;
  $("preview").hidden = !preview || !n;
  $("position").textContent = n
    ? flattened.indexOf(n) + 1 + " / " + flattened.length
    : "";
  $("words").textContent = "";
  $("page").textContent = "";
  if (!n) {
    $("scope").value = "book";
    $("page").innerHTML =
      "<h2>添加书籍内容</h2><p>导入文件，或在采集记录中查看进度。</p>" +
      button("add", "添加内容", "primary");
    showPanel(mode);
    return;
  }
  const data = await api(project("chapter?node=" + id));
  if (version !== generation) return;
  if (data.revision !== state.revision)
    throw Error("版本已更新，请从我的项目重新打开。");
  chapter = data;
  if (preview)
    $("preview").src =
      base + "/api" + project("preview?node=" + id + "&r=" + state.revision);
  const match = n.title.match(/^(第\s*[^\s章卷节回]+\s*[章卷节回])\s*(.+)$/);
  const title = match
    ? `<div class="kicker">${esc(match[1])}</div><h1>${esc(match[2])}</h1>`
    : `<h1>${esc(n.title)}</h1>`;
  $("page").innerHTML =
    title +
    data.rows
      .map((r, i) => {
        if (!i && r.heading && (r.text.trim() === n.title || n.body_title))
          return "";
        return `<p data-line="${i}" ${r.editable ? 'contenteditable="plaintext-only" spellcheck="false"' : 'title="保留原书中的富文本、链接或脚注"'} class="${r.heading ? "heading" : ""}">${esc(r.text)}</p>`;
      })
      .join("");
  if (!data.rows.length)
    $("page").insertAdjacentHTML(
      "beforeend",
      n.children.length
        ? '<p class="muted">从目录选择章节。</p>'
        : '<p class="muted">请在预览中查看图片或原书版式。</p>',
    );
  if (!n.segments.length) $("scope").value = "book";
  $("words").textContent =
    data.text.replace(/\s/g, "").length.toLocaleString() +
    " 字 · " +
    (preview ? "成书预览" : "正文编辑");
  showPanel(mode);
}
$("page").oninput = () => {
  dirty = true;
  clearSelection();
  status("待保存");
};
window.onbeforeunload = (e) => {
  if (dirty) {
    e.preventDefault();
    e.returnValue = "";
  }
};
async function save() {
  if (writing) return writing;
  if (!dirty || !chapter) return;
  const changes = all("#page [contenteditable]")
    .map((el) => ({
      line: +el.dataset.line,
      text: el.innerText.replace(/\r/g, "").replace(/\n$/, ""),
    }))
    .filter((x) => chapter.rows[x.line].text !== x.text);
  if (!changes.length) {
    dirty = false;
    status();
    return;
  }
  const id = current;
  status("保存中");
  $("page").inert = true;
  writing = (async () => {
    try {
      const next = await api(project("edit"), {
        revision: state.revision,
        operations: [{ op: "paragraphs", id, changes }],
        description: "编辑正文",
      });
      refresh(next);
      dirty = false;
      await select(id);
    } catch (e) {
      status("未保存");
      throw e;
    } finally {
      $("page").inert = false;
      writing = null;
    }
  })();
  return writing;
}
async function update(action, payload = {}, focus) {
  await save();
  const result = await api(project(action), {
    revision: state.revision,
    ...payload,
  });
  if (result.revision !== state.revision) {
    proposal = null;
    welcome();
  }
  refresh(result);
  dismiss();
  await select(
    focus && nodeById(focus)
      ? focus
      : node()
        ? current
        : flattened.find((n) => n.segments.length)?.id || flattened[0]?.id,
  );
  return result;
}
const nodeById = (id) => flattened.find((n) => n.id === id);
const edit = (operations, description, focus) =>
  update("edit", { operations, description }, focus);
async function importFile(file) {
  notify("正在导入…");
  const result = await api(
    file.name.endsWith(".epubstudio")
      ? "/restore"
      : "/import?name=" + encodeURIComponent(file.name),
    file,
  );
  await open(result);
  notify("导入完成");
}
async function upload(file, type) {
  await save();
  const result = await api(
    project(
      "upload?mode=" +
        type +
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
  await select(current || flattened[0]?.id);
  notify("已保存");
}
const zone = document.querySelector(".newbook");
zone.ondragover = (e) => {
  e.preventDefault();
  zone.classList.add("drag");
};
zone.ondragleave = () => zone.classList.remove("drag");
zone.ondrop = (e) => {
  e.preventDefault();
  zone.classList.remove("drag");
  if (e.dataTransfer.files[0]) importFile(e.dataTransfer.files[0]).catch(error);
};

function showPanel(name) {
  mode = name;
  ["agent", "style", "info"].forEach((tab) => active(tab, tab === name));
  $("assistant").hidden = name !== "agent";
  $("details").hidden = name === "agent";
  const n = node(),
    meta = state.metadata,
    template = state.template_details;
  const ref = $("reference").value;
  $("reference").innerHTML =
    option("", "选择排版来源", ref) +
    option("template", "当前模板", ref) +
    (template?.samples || [])
      .map((s) => option(s.id, "样本 · " + s.label, ref))
      .join("") +
    flattened
      .filter((e) => e.enabled && e.segments.length)
      .map((e) => option(e.id, "章节 · " + e.title, ref))
      .join("");
  if (name === "info") {
    $("details").innerHTML =
      "<h3>书籍信息</h3>" +
      field("书名", "bookTitle", meta.title) +
      field("作者", "author", meta.author) +
      field("语言", "language", meta.language) +
      `<label>简介<textarea id="description" rows="4">${esc(meta.description)}</textarea></label>` +
      button("metaSave", "保存书籍信息", "primary") +
      "<h3>封面</h3>" +
      (state.cover.kind !== "none"
        ? `<img src="${base}/api${project("cover")}?r=${state.revision}" alt="当前封面">`
        : "") +
      button("cover", "上传 PNG / JPEG") +
      (template?.cover_available
        ? button("templateCover", "使用模板封面")
        : "") +
      (state.cover.kind !== "none" ? button("noCover", "取消封面") : "");
  } else if (name === "style") {
    $("details").innerHTML =
      "<h3>模板与样式</h3>" +
      button("template", "选择模板 EPUB") +
      (template
        ? `<small>${esc(template.filename)} · 仅提取版式</small><label>模板样本<select id="sample">${template.samples.map((s) => option(s.id, s.label, state.template.sample_id)).join("")}</select></label>`
        : "") +
      `<label>排版范围<select id="styleScope"><option value="book">全书</option>${n?.segments.length ? '<option value="chapter">当前章节</option>' : ""}</select></label><div id="values"></div>` +
      button("styleSave", "应用排版", "primary") +
      button("preview", "切换成书预览");
    $("styleScope").onchange = styleValues;
    styleValues();
  }
}
function styleValues() {
  const v = {
    ...state.style,
    ...($("styleScope").value === "chapter" ? node()?.style : {}),
  };
  $("values").innerHTML =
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
      .join("")}</select></label><small>数值留空时跟随模板。</small>`;
  all("#values input").forEach((el) => {
    el.step = "0.1";
    el.placeholder = "跟随模板";
  });
}
async function saveStyle() {
  const values = { heading_align: $("heading_align").value };
  for (const id of ["indent", "line_height", "paragraph_gap"])
    values[id] = $(id).value === "" ? null : Number($(id).value);
  const ops = [
    $("styleScope").value === "book"
      ? { op: "style", values }
      : { op: "chapter_style", id: current, values },
  ];
  if ($("sample") && $("sample").value !== state.template.sample_id)
    ops.push({ op: "sample", sample_id: $("sample").value });
  await edit(ops, "调整排版");
  notify("排版已保存");
}
function structure() {
  const n = node();
  if (!n) return actions.add();
  const siblings = flattened.filter((e) => e.parent === n.parent),
    following = siblings[n.index + 1];
  modal(
    "章节与目录",
    `<p>${esc(n.title)}</p><div class="inline">${button("rename", "改标题")}${button("up", "上移")}${button("down", "下移")}${button("include", n.included ? "排除" : "纳入")}</div><br>
    <label>移到目录下<select id="parent">${option("", "顶层", n.parent)}${flattened
      .filter((e) => e.id !== current)
      .map((e) => option(e.id, e.title, n.parent))
      .join("")}</select></label>${button("move", "移至该层末尾")}
    <br><label>分卷至<select id="end">${siblings
      .slice(n.index)
      .map((e) => option(e.id, e.title))
      .join(
        "",
      )}</select></label>${field("卷名", "volumeTitle", "新卷")}<div class="inline">${button("volume", "创建分卷")}${n.children.length && !n.segments.length ? button("ungroup", "解除分卷") : ""}</div><br>
    ${chapter?.rows.length ? `<label>分章位置<select id="line">${chapter.rows.map((r, i) => option(i, i + 1 + " · " + r.text.slice(0, 30), selectedLine?.line ?? 1)).join("")}</select></label><div class="inline">${button("split", selectedLine?.start ? "从选中位置分章" : "从段前分章")}${following ? button("merge", "合并下一章") : ""}</div>` : ""}`,
  );
}
function rename() {
  if (node())
    modal(
      "修改章节标题",
      field("目录标题", "renameTo", node().title) +
        '<label class="inline"><input type="checkbox" id="syncTitle" checked>同步正文标题</label><div class="actions">' +
        button("renameSave", "保存标题", "primary") +
        "</div>",
    );
}
async function loadSettings() {
  settings = await api("/settings");
  $("model").textContent = settings.model || "尚未连接模型";
}
async function configure() {
  await loadSettings();
  modal(
    "Agent 设置",
    field("API 地址", "endpoint", settings.url, "url") +
      field("API Key", "secret", "", "password") +
      `<small id="keyHint"></small>` +
      field("模型名", "modelName", settings.model) +
      `<p class="muted">支持 OpenAI 风格的 Chat Completions。发送请求时，模型会收到指令、范围内的目录及候选标题和站点提示。选择文字后会发送选中内容。</p><p class="muted">设置保存在此实例。更改地址将清除旧密钥。</p><div class="actions">${button("clearKey", "移除密钥")}${button("reset", "清空设置")}${button("test", "保存并测试")}${button("configure", "保存", "primary")}</div>`,
  );
  $("endpoint").placeholder = "https://api.example.org/v1";
  $("modelName").placeholder = "手动输入模型名";
  $("secret").autocomplete = "new-password";
  $("secret").placeholder = settings.has_key
    ? "已保存 · 留空沿用，填写可更换"
    : "可留空用于本机网关";
  $("endpoint").oninput = () => {
    $("secret").value = "";
    $("secret").placeholder = "请为新地址单独填写密钥";
  };
}
async function configureSave(test = false, clearKey = false) {
  const body = {
    url: $("endpoint").value,
    model: $("modelName").value,
    key: clearKey ? "" : $("secret").value,
    clear_key: clearKey,
  };
  $("secret").value = "";
  await api("/settings", body);
  await loadSettings();
  if (test) {
    $("warning").textContent = "正在测试…";
    await api("/settings/test", {});
  }
  dismiss();
  notify(test ? "连接成功，设置已保存" : "设置已保存");
}
function welcome() {
  $("thread").innerHTML =
    `<h3>${icon("spark")}Agent</h3><p>可以帮你分章、整理目录、调整排版和清理站点广告。每项改动都会先显示给你核对。</p>${button("detect", "按正文中的卷章标题分章", "example")}${button("noise", "找出并删除本章的站点广告", "example")}${button("copy", "把第三章的排版套用到全书", "example")}<small>正文改写请在中间的编辑区手动完成。</small>`;
}
function capture() {
  const s = window.getSelection();
  if (!s.rangeCount || s.isCollapsed) return;
  const range = s.getRangeAt(0),
    startNode = range.startContainer,
    p = (startNode.nodeType === Node.ELEMENT_NODE
      ? startNode
      : startNode.parentElement
    )?.closest("[data-line]");
  if (!p || !p.contains(range.endContainer) || dirty) return;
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
}
$("page").onmouseup = capture;
$("page").onkeyup = capture;
$("page").ontouchend = () => setTimeout(capture, 100);
$("scope").onchange = () => {
  if ($("scope").value !== "selection") clearSelection();
};
function example(text, scope) {
  clearSelection();
  $("scope").value = scope;
  $("message").value = text;
  $("message").focus();
}
$("message").onkeydown = (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    $("chat").requestSubmit();
  }
};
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
$("chat").onsubmit = async (e) => {
  e.preventDefault();
  const message = $("message").value.trim();
  if (!message) return;
  if (!settings?.model) {
    await configure();
    return;
  }
  const send = $("chat").querySelector(".primary");
  if (send.disabled) return;
  clearNotice();
  send.disabled = true;
  let done;
  try {
    await save();
    const before = state.id,
      rev = state.revision,
      id = current,
      scope = $("scope").value;
    const caption =
      scope === "book"
        ? "全书"
        : scope === "selection"
          ? node()?.title + " · 第 " + (selection.line + 1) + " 段选中文字"
          : node()?.title;
    const intro = `<div class="bubble">${esc(message)}</div><h3>${icon("spark")}Agent</h3><small>范围 · ${esc(caption)}</small>`;
    $("thread").innerHTML =
      intro +
      '<div class="thinking" role="status"><canvas id="orb" aria-hidden="true" width="100" height="100"></canvas>正在分析，准备修改建议…</div>';
    done = thinking();
    proposal = null;
    const result = await api(project("agent/message"), {
      message,
      revision: rev,
      id,
      scope,
      selection,
      source: $("reference").value,
    });
    if (
      !state ||
      state.id !== before ||
      rev !== state.revision ||
      id !== current
    )
      return;
    $("message").value = "";
    proposal = result.items.length ? result : null;
    $("thread").innerHTML =
      intro +
      (result.items.length
        ? `<section class="diff"><b>修改建议 · ${result.items.length} 处</b>${result.items.map((r, i) => `<div><label><input type="checkbox" value="${i}" checked> ${esc(r.label)}</label><div class="minus">${esc(r.before)}</div><div class="plus">${esc(r.after)}</div></div>`).join("")}<div class="actions">${button("discard", "放弃")}${button("apply", icon("check") + "应用修改", "primary")}</div></section>`
        : `<p>${esc(result.notice)}</p>`);
    $("thread").scrollTop = 0;
  } catch (e) {
    $("thread").textContent = e.message;
  } finally {
    done?.();
    send.disabled = false;
  }
};
async function decide(apply) {
  if (!proposal) return;
  const selected = apply
    ? all(".diff input:checked").map((el) => +el.value)
    : [];
  if (apply && !selected.length)
    throw Error("请勾选要应用的项目，或放弃提案。");
  const result = await update("agent/decide", { id: proposal.id, selected });
  proposal = null;
  if (!apply) {
    welcome();
    notify("已放弃提案");
    return;
  }
  $("thread").innerHTML =
    `<h3>${icon("spark")}Agent</h3><p>已确认 ${selected.length} 项建议。</p>${button("undo", "撤销")}`;
  if (result.review) await review();
}

async function collect(url) {
  if (!state) await open(await api("/projects", {}));
  await save();
  modal("网页采集", "正在检查网页…");
  try {
    const created = await api(project("collection"), { task: "create", url });
    await monitor(created.id);
  } catch (e) {
    actions.add();
    error(e);
  }
}
$("collect").onsubmit = (e) => {
  e.preventDefault();
  collect($("url").value).catch(error);
};
async function historyList() {
  const jobs = await api(project("collections"));
  const names = {
    ready: "待核对",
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
          `<button class="example" data-do="job" data-id="${esc(j.id)}">${esc(j.title)} · ${names[j.status] || ""}</button>`,
      )
      .join("") || "暂无采集记录",
  );
}
async function monitor(id) {
  const pid = state.id;
  job = await api(project("collection?job=" + id));
  if (!state || state.id !== pid || !$("modal").open) return;
  if (job.status === "running") {
    modal(
      "正在采集与整理",
      `<p>${esc(job.title)}</p><progress></progress><p>${esc(job.logs.at(-1) || "正在读取章节…")}</p><small>关闭窗口后，可从「采集记录」继续查看。</small><div class="actions">${button("cancelJob", "停止采集")}</div>`,
    );
    clock = setTimeout(() => monitor(id).catch(error), 900);
    return;
  }
  const ready = job.status === "ready";
  const records = job.chapters
    .map((c) => `<div>${esc(c.title)} · ${c.chars} 字</div>`)
    .join("");
  modal(
    ready ? "核对采集内容" : "采集未完成",
    `<p>${esc(job.title)} · ${job.chapters.length} 章</p><div class="danger">${esc(job.error)}</div>
    ${job.reports.map((t) => `<p>${esc(t)}</p>`).join("")}
    <details open><summary>当前章节及顺序</summary>${records}</details>
    ${job.plan ? `<details id="planPanel"><summary>修改分章方案与去噪选择 · ${job.cleanup.length} 项清理</summary><p>保留段落编号，修改标题或移动整行。可将清理项的「删除」改为「保留」。修改后请重新校对。</p><textarea id="plan" spellcheck="false">${esc(job.plan)}</textarea></details>` : ""}
    <p class="muted">加入时会跳过已有的相同正文。之后可直接在工作台修改标题和顺序。</p><div class="actions">${button("retry", "重新采集")}${job.plan ? button("recheck", "重新校对") : ""}${ready && !job.blockers.length ? button("adopt", "加入当前项目", "primary") : ""}</div>`,
    true,
  );
  if ($("plan"))
    $("plan").oninput = () => {
      const b = document.querySelector('[data-do="adopt"]');
      if (b) b.disabled = $("plan").value !== job.plan;
    };
}
async function jobAction(task) {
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
  const next = await api(project("collection"), payload);
  await monitor(next.id);
}
async function review() {
  await save();
  modal("核对与导出", "正在核对目录、引用和资源…");
  const r = await api(project("report"));
  if (r.revision !== state.revision) throw Error("项目已更新，请重新打开。");
  const notes = [
    ...r.warnings,
    ...r.excluded.map((n) => "已排除 · " + n.title),
    ...r.duplicates.map(
      (group) => "可能重复 · " + group.map((x) => x.title).join(" / "),
    ),
  ];
  modal(
    "核对与导出",
    `<h3>${esc(state.metadata.title)}</h3><p class="muted">修订版 ${r.revision}</p><div class="counter"><div><b>${r.chapters}</b>章节</div><div><b>${r.chars.toLocaleString()}</b>文字</div><div><b>${r.images}</b>插图</div></div><p class="danger">${r.errors.map(esc).join("<br>")}</p><p>${r.errors.length ? "请先修复问题。" : "目录与文件引用检查通过。"}</p>${notes.map((n) => `<p class="muted">${esc(n)}</p>`).join("")}<small>项目备份包含原始文件和当前修改。TXT 只导出文字。</small><div class="actions">${button("backup", "项目备份")}${!r.errors.length ? button("txt", "确认并导出 TXT") + button("epub", "确认并导出 EPUB", "primary") : ""}</div>`,
  );
}
async function download(kind) {
  const backup = kind === "bundle";
  if (!backup) await api(project("confirm"), { revision: state.revision });
  const blob = await api(
    project(kind),
    backup ? undefined : { revision: state.revision },
    "blob",
  );
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download =
    state.metadata.title +
    (backup ? ".epubstudio" : kind === "txt" ? ".txt" : ".epub");
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  dismiss();
  notify("已生成 " + a.download);
}
function sourceTab(web) {
  $("collect").hidden = !web;
  $("drop").hidden = web;
  active("web", web);
  active("file", !web);
}
async function go(id) {
  if (!id) return;
  await save();
  await select(id);
  if (small.matches) toggle("left", false);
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
const actions = {
  home,
  web: () => sourceTab(true),
  file: () => sourceTab(false),
  import: () => pick(".txt,.epub,.epubstudio", importFile),
  open: async (b) => open(await api("/projects/" + b.dataset.id)),
  grid: () => {
    $("shelf").classList.remove("list");
    active("grid", true);
    active("list", false);
  },
  list: () => {
    $("shelf").classList.add("list");
    active("grid", false);
    active("list", true);
  },
  help: () =>
    modal(
      "使用合页",
      "<p>输入公开目录网址，或拖入 TXT、可重排 EPUB 和项目备份。只处理已获授权的作品。</p><p>选择章节后直接编辑段落，按 ⌘ / Ctrl + S 保存。通过「章节」调整顺序与层级。排版、预览后打开「核对与导出」。</p><p>Agent 可选，需先在设置中配置模型。所有建议都可逐项核对、应用和撤销。</p>",
    ),
  settings: configure,
  configure: () => configureSave(),
  test: () => configureSave(true),
  clearKey: () => configureSave(false, true),
  reset: async () => {
    await api("/settings", { clear: true });
    await loadSettings();
    dismiss();
    notify("设置已清空");
  },
  dismiss,
  close: () => {
    toggle("left", false);
    toggle("right", false);
  },
  left: () => toggle("left"),
  right: () => {
    if ($("work").classList.contains("hide-right")) showPanel("agent");
    toggle("right");
  },
  find: () => {
    $("find").hidden = !$("find").hidden;
    $("find").value = "";
    tree();
    $("find").focus();
  },
  fold: (b) => {
    const id = b.dataset.id;
    if (folded.has(id)) folded.delete(id);
    else folded.add(id);
    tree();
  },
  chapter: (b) => go(b.dataset.id),
  more: async (b) => {
    await go(b.dataset.id);
    structure();
  },
  prev: () => go(flattened[flattened.indexOf(node()) - 1]?.id),
  next: () => go(flattened[flattened.indexOf(node()) + 1]?.id),
  preview: async () => {
    await save();
    preview = !preview;
    active("preview", preview);
    await select(current);
    if (small.matches) actions.close();
  },
  save: async () => {
    await save();
    notify("已保存");
  },
  undo: () => update("undo"),
  redo: () => update("redo"),
  review,
  epub: () => download("export"),
  txt: () => download("txt"),
  backup: () => download("bundle"),
  add: () =>
    modal(
      "添加内容",
      `<p>新来源会加入当前项目。</p>${button("source", icon("upload") + "导入 TXT / EPUB")}<br>${field("公开章节或目录网址", "extraURL", $("url").value, "url")}<div class="actions">${button("history", "采集记录")}${button("extra", "开始采集", "primary")}</div>`,
    ),
  extra: () => collect($("extraURL").value),
  source: () => pick(".txt,.epub", (f) => upload(f, "source")),
  history: historyList,
  job: (b) => monitor(b.dataset.id),
  retry: () => jobAction("download"),
  recheck: () => jobAction("review"),
  adopt: () => jobAction("apply"),
  cancelJob: () => jobAction("cancel"),
  structure,
  rename,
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
  info: () => {
    showPanel("info");
    toggle("right", true);
  },
  style: () => {
    showPanel("style");
    toggle("right", true);
  },
  agent: () => {
    showPanel("agent");
    toggle("right", true);
  },
  metaSave: () =>
    edit(
      [
        {
          op: "metadata",
          values: {
            title: $("bookTitle").value,
            author: $("author").value,
            description: $("description").value,
            language: $("language").value,
          },
        },
      ],
      "修改书籍信息",
    ),
  cover: () => pick(".png,.jpg,.jpeg", (f) => upload(f, "cover")),
  templateCover: () =>
    edit([{ op: "cover", kind: "template" }], "使用模板封面"),
  noCover: () => edit([{ op: "cover", kind: "none" }], "移除封面"),
  asset: () => pick(".png,.jpg,.jpeg", (f) => upload(f, "cover_asset")),
  template: () => pick(".epub", (f) => upload(f, "template")),
  styleSave: saveStyle,
  reference: () => {
    $("reference").hidden = !$("reference").hidden;
    $("asset").hidden = $("reference").hidden;
    if ($("reference").hidden) $("reference").value = "";
  },
  detect: () => example("按正文中的卷章标题分章", "book"),
  noise: () => example("找出并删除本章的站点广告", "chapter"),
  copy: () => {
    const chapters = flattened.filter((n) => n.enabled && n.segments.length);
    const src =
      chapters.find((n) => /^第\s*[三3]\s*章/.test(n.title)) || chapters[2];
    if (!src) throw Error("请通过 + 选择已有的章节或模板。");
    $("reference").hidden = false;
    $("reference").value = src.id;
    example("把「" + src.title + "」的排版套用到全书", "book");
  },
  apply: () => decide(true),
  discard: () => decide(false),
};
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-do]");
  if (!b || b.disabled) return;
  e.preventDefault();
  b.disabled = true;
  $("warning").textContent = "";
  try {
    await actions[b.dataset.do](b);
  } catch (e) {
    error(e);
  } finally {
    b.disabled = false;
    if (state && ["undo", "redo"].includes(b.dataset.do))
      b.disabled = !state["can_" + b.dataset.do];
  }
});
document.onkeydown = (e) => {
  if (state && (e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") {
    e.preventDefault();
    save().catch(error);
  }
};
home().catch(error);
