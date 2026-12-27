"use strict";

// A batch belongs to one dialog. The server checks the source revisions again
// on confirmation and returns the same project if the response was lost.
let binding = null;
function endBinding() {
  const b = binding;
  binding = null;
  picker = null;
  $("picker").value = "";
  $("modal").classList.remove("binding");
  if (b.batch) api(transferPath("close", b.batch), {}).catch(() => {});
}
async function beginBinding(ids) {
  const b = binding = {items: [], serial: 0, title: "新合订本", author: "", template: "", include: true};
  $("modal").classList.add("binding");
  modal("合页 · 合并书籍", '<p role="status">正在准备临时书单…</p>' + button("dismiss", "取消"));
  try {
    Object.assign(b, await api("/migration/binding", {}));
    if (b !== binding) return api(transferPath("close", b.batch), {});
    if (ids.length) await addBooks(b, ids.map(id => books.find(book => book.id === id)));
    else chooseBooks(b);
  } catch (err) {
    if (b !== binding) return;
    endBinding();
    modal("无法开始合订", '<p role="alert">' + esc(err.message) + '</p>' + button("dismiss", "返回书架"));
  }
}
function chooseBooks(b) {
  const available = books.filter(book => !b.items.some(item => item.source.id === book.id));
  modal("合页 · 合并书籍",
    `<h3>将多本书按顺序合成一本新 EPUB</h3>
    <p class="muted">至少选择两本。可混合添加本地文件和书架项目，确认前可调整顺序。原书保留在原处。</p>
    <button class="masterDrop" data-do="bindLocal">${icon("upload")}选择本地文件或拖到这里</button>
    <p class="muted">TXT、可重排 EPUB、项目备份、无 DRM 的 MOBI · 每本最多 100 MiB，最多 ${b.limit} 本。${b.mobi ? "" : "MOBI 需要安装 Calibre。"}</p>
    ${available.length ? `<h4>从书架选择</h4><div class="transferShelf" id="bindShelf">${available.map(book => `<label class="transferCheck"><input type="checkbox" value="${esc(book.id)}"><span>${esc(book.title)}<small>${esc(book.author || "未填写作者")} · ${book.chapters} 章 · ${esc(book.id.slice(0,8))}</small></span></label>`).join("")}</div>` : ""}
    <div class="actions">${b.items.length ? button("bindList", "返回书单") : button("dismiss", "取消")}${available.length ? '<button data-do="bindSelected" class="primary" disabled>添加所选书籍</button>' : ""}</div>`, true);
  if ($("bindShelf")) $("bindShelf").onchange = () => {
    const n = all("#bindShelf input:checked").length;
    actionEl("bindSelected").disabled = !n;
    actionEl("bindSelected").textContent = n ? "添加所选 " + n + " 本" : "添加所选书籍";
  };
  const drop = actionEl("bindLocal");
  drop.ondragover = e => e.preventDefault();
  drop.ondrop = e => {
    e.preventDefault();
    const files = [...e.dataTransfer.files];
    if (files.length) perform(() => addBooks(b, files));
  };
}
function chooseLocal(b, replace) {
  pick(".txt,.epub,.epubstudio,.mobi", async files => {
    if (b !== binding) return;
    if (!replace) return addBooks(b, files);
    await api(transferPath("remove", b.batch, {key: replace.key}), {});
    replace.key = String(++b.serial);
    replace.source = files;
    await readBooks(b, [replace]);
  }, !replace);
}
function addBooks(b, sources) {
  if (sources.length + b.items.length > b.limit) throw Error("一次最多添加 " + b.limit + " 本书。");
  const items = sources.map(source => ({key: String(++b.serial), source}));
  b.items.push(...items);
  return readBooks(b, items);
}
async function readBooks(b, items) {
  for (const [i, item] of items.entries()) {
    if (binding !== b) return;
    const {key, source} = item;
    const file = source instanceof File;
    modal("读取合订来源", `<p role="status">正在读取 ${i+1} / ${items.length} · ${esc(source.name || source.title)}</p>${button("dismiss", "取消合订")}`);
    try {
      item.info = await api(transferPath("stage", b.batch, file ? {key, name: source.name} : {key}),
                            file ? source : {project: source.id});
      item.error = "";
    } catch (err) { item.error = err.message; }
  }
  if (binding === b) bindingList(b);
}
function bindingList(b, focusKey) {
  const templates = b.items.filter(item => item.info?.template);
  if (!templates.some(item => item.key === b.template)) b.template = "";
  const rows = b.items.map(({key, source, info, error}, i) => {
    const name = info?.title || source.name || source.title;
    const origin = source.id ? "书架 · " + source.id.slice(0, 8) : "本地 · " + source.name + (info ? " · " + info.fingerprint : "");
    return `<li data-key="${key}" draggable="true">
      <span class="ordinal">${i + 1}</span>
      <div><strong>${esc(name)}</strong><small>${esc(origin)}${info ? " · " + info.chapters + " 章" : ""}</small></div>
      <div class="bindTools">${error ? button("bindRetry", "重试") + (source.id ? "" : button("bindReplace", "重选文件")) :
        '<button data-do="bindUp" ' + (i ? "" : "disabled") + '>上移</button><button data-do="bindDown" ' + (i < b.items.length - 1 ? "" : "disabled") + '>下移</button>'}
      ${button("bindRemove", "移除", "plain")}</div>${error ? '<small role="alert" class="danger">' + esc(error) + '</small>' : ""}</li>`;
  });
  modal("合页 · 合并书籍", `<div class="bindMetadata">${field("新书名称", "bindTitle", b.title)}${field("作者（可选）", "bindAuthor", b.author)}</div>
    <div class="inline"><h3>收录顺序</h3><span class="spacer"></span>${button("bindMore", "添加书籍")}</div>
    <small>从上到下合订。拖动书名或用上移、下移调整顺序。每本书保留一层书名目录。</small>
    <ol id="bindRows">${rows.join("")}</ol>
    <label>合订排版<select id="bindTemplate">${option("", "保留各书样式 · TXT 使用简洁排版", b.template)}${templates.map(it => option(it.key, "借用第 " + (b.items.indexOf(it) + 1) + " 本 · " + it.info.title, b.template)).join("")}</select></label>
    <label class="inline" id="bindIncludeRow"><input type="checkbox" id="bindInclude" ${b.include ? "checked" : ""}>同时收录模板正文</label>
    <small role="status" id="bindHint"></small>
    <div class="actions">${button("dismiss", "取消合订")}${button("bindReview", "预览目录与正文", "primary")}</div>`, true);
  const sync = () => {
    b.title = $("bindTitle").value;
    b.author = $("bindAuthor").value;
    b.template = $("bindTemplate").value;
    b.include = $("bindInclude").checked;
    $("bindIncludeRow").hidden = !b.template;
    const count = b.items.filter(it => it.info && (it.key !== b.template || b.include)).length;
    $("bindHint").textContent = b.items.some(it => it.error) ? "请重试、重选或移除读取失败的来源。" :
      count < 2 ? "请至少收录两本书。" : !b.title.trim() ? "请填写新书名称。" :
      (b.template && !b.include ? "只借用模板排版。" : "") + "将收录 " + count + " 本，优先使用首个可用封面。";
    actionEl("bindReview").disabled = !b.title.trim() || count < 2 || b.items.some(it => it.error);
  };
  for (const id of ["bindTitle", "bindAuthor", "bindTemplate", "bindInclude"]) $(id).oninput = sync;
  sync();
  const list = $("bindRows");
  let dragged;
  list.ondragstart = e => {
    dragged = e.target.closest("li").dataset.key;
    e.dataTransfer.setData("text/plain", dragged);
  };
  list.ondragover = e => { if (dragged) e.preventDefault(); };
  list.ondrop = e => {
    e.preventDefault();
    const target = e.target.closest("li");
    if (dragged && target && !actionBusy) moveBook(b, dragged, target.dataset.key);
  };
  list.ondragend = () => { dragged = null; };
  if (focusKey) list.querySelector('[data-key="' + focusKey + '"] button:enabled')?.focus();
}
function moveBook(b, key, target) {
  const from = b.items.findIndex(item => item.key === key);
  const to = b.items.findIndex(item => item.key === target);
  if (from < 0 || to < 0 || from === to) return;
  b.items.splice(to, 0, b.items.splice(from, 1)[0]);
  bindingList(b, key);
  $("bindHint").textContent = "已将《" + (b.items[to].info?.title || b.items[to].source.name) + "》移至第 " + (to + 1) + " 位。";
}
async function reviewBinding(b) {
  modal("核对合订本", '<p role="status">正在检查章节、图片和链接…</p>' + button("dismiss", "取消合订"));
  try {
    const review = await api(transferPath("review", b.batch), {
      title: b.title, author: b.author, order: b.items.map(it => it.key), template: b.template, include: b.include,
    });
    if (b !== binding) return;
    b.review = review.review;
    const first = review.tree.find(n => n.body);
    const toc = review.tree.map(n => option(n.id, "　".repeat(n.depth) + n.title, first.id)).join("");
    modal("核对合订本", `<h3>${esc(b.title)} · ${review.chapters} 章 · ${review.images} 幅插图</h3>
      <small>按目录顺序创建一个独立项目。生成后可编辑书籍资料、封面与排版，再核对并导出 EPUB。</small>
      <div class="bindPreview"><label>目录与卷章<select id="bindChapter" size="9">${toc}</select></label>
      <iframe id="bindPage" title="合订章节预览" sandbox></iframe></div>
      ${review.warnings.length || review.duplicates ? `<details><summary>来源提示 · ${review.duplicates} 组疑似重复</summary>${review.warnings.map(w => "<p>" + esc(w) + "</p>").join("")}</details>` : ""}
      <div class="actions">${button("dismiss", "取消合订")}${button("bindList", "返回书单")}${button("bindConfirm", "生成合订本", "primary")}</div>`, true);
    const chapter = $("bindChapter");
    chapter.onchange = () => {
      $("bindPage").src = base + "/api" + transferPath("preview", b.batch, {review: b.review, chapter: chapter.value});
    };
    chapter.onchange();
  } catch (error) {
    if (b === binding) { bindingList(b); throw error; }
  }
}
async function confirmBinding(b) {
  b.saving = true;
  modal("生成合订本", '<p role="status">正在保存到我的书架…</p>');
  actionEl("dismiss", $("modal")).disabled = true;
  try {
    b.result = await api(transferPath("confirm", b.batch), {review: b.review});
    modal("合订本已保存", `<h3>${esc(b.result.title)}</h3><p>已添加到「我的书架」。打开新书后，选择「核对与导出」保存 EPUB。</p>
      <div class="actions">${button("dismiss", "返回书架")}${button("bindOpen", "打开合订本", "primary")}</div>`);
  } catch (err) {
    modal("保存结果待核对", '<p role="alert">' + esc(err.message) + '</p><p>可在当前窗口重试，或返回书架查看结果。</p><div class="actions">' +
      button("dismiss", "返回书架") + button("bindList", "调整书单") + button("bindConfirm", "重试保存", "primary") + '</div>');
  } finally {
    b.saving = false;
    actionEl("dismiss", $("modal")).disabled = false;
    books = await api("/projects");
    shelf();
  }
}
const bindingItem = button => binding.items.find(it => it.key === button.closest("li").dataset.key);
function shiftBook(button, step) {
  const item = bindingItem(button);
  moveBook(binding, item.key, binding.items[binding.items.indexOf(item) + step]?.key);
}
const bindingActions = {
  bind: () => beginBinding([...shelfSelection]),
  bindMore: () => chooseBooks(binding),
  bindLocal: () => chooseLocal(binding),
  bindSelected: () => addBooks(binding, all("#bindShelf input:checked").map(el => books.find(book => book.id === el.value))),
  bindList: () => bindingList(binding),
  bindUp: b => shiftBook(b, -1),
  bindDown: b => shiftBook(b, 1),
  bindReplace: b => chooseLocal(binding, bindingItem(b)),
  bindRetry: b => readBooks(binding, [bindingItem(b)]),
  bindRemove: async button => {
    const b = binding;
    const index = b.items.indexOf(bindingItem(button));
    await api(transferPath("remove", b.batch, {key: b.items[index].key}), {});
    if (binding !== b) return;
    b.items.splice(index, 1);
    if (b.items.length) bindingList(b, b.items[Math.min(index, b.items.length - 1)].key);
    else chooseBooks(b);
  },
  bindReview: () => reviewBinding(binding),
  bindConfirm: () => confirmBinding(binding),
  bindOpen: async () => {
    const b = binding;
    const result = await api("/projects/" + b.result.id);
    if (binding === b) await open(result);
  },
};
