"use strict";

// A batch is local to this dialog. Server drafts stay outside the library until
// each confirmation succeeds. Reuse each item's key on every request retry.
let transfer = null;
const transferPath = (op, batch, params = {}) =>
  "/migration/" + op + "?" + new URLSearchParams({ batch, ...params });

function endTransfer() {
  const t = transfer;
  transfer = null;
  t.stop = true;
  $("modal").classList.remove("transfer");
  $("transferFiles").value = "";
  $("transferFiles").onchange = null;
  $("picker").value = "";
  picker = null;
  if (t.batch) {
    api(transferPath("close", t.batch), {})
      .catch(() => {})
      .finally(async () => {
        if (t.confirmed && !state) {
          const latest = await api("/projects");
          if (!state) {
            books = latest;
            shelf();
          }
        }
      })
      .catch(error);
  }
}
function transferScreen(step, contents) {
  $("modal").classList.add("transfer");
  const steps = ["选母版", "选书籍", "看效果", "取新书"];
  modal(
    "排版迁移",
    `<ol class="transferSteps">${steps.map((name, i) => `<li ${step === i ? 'aria-current="step"' : ""}><span>${i + 1}</span>${name}</li>`).join("")}</ol>${contents}`,
    true,
  );
}
function beginTransfer() {
  if (transfer) endTransfer();
  transfer = { items: [], stop: false, serial: 0 };
  transferScreen(
    0,
    `<h3>选择一本排版母版</h3><p class="muted">借用卷章标题、正文和分隔符的排版。每本目标书保留自己的内容与封面。</p>
    <button class="masterDrop" data-do="masterFile">${icon("upload")}导入母版 EPUB</button>
    ${books.length ? `<h4>或从书架选择</h4><div class="transferShelf">${books.map((b, i) => `<button data-do="masterShelf" data-i="${i}"><span>${esc(b.title)}<small>${esc(b.author || "未填写作者")} · ${b.chapters} 章</small></span>${icon("right")}</button>`).join("")}</div>` : ""}
    <div class="actions">${button("dismiss", "取消")}</div>`,
  );
}
async function readMaster(t, source) {
  if (t !== transfer) return;
  const file = source instanceof File;
  transferScreen(
    0,
    `<p role="status">正在读取 ${esc(source.name || source.title)} 的版式…</p>${button("dismiss", "取消")}`,
  );
  try {
    const info = await api(
      "/migration/master" +
        (file ? "?name=" + encodeURIComponent(source.name) : ""),
      file ? source : { project: source.id },
    );
    if (t !== transfer) return api(transferPath("close", info.batch), {});
    Object.assign(t, info, { source });
    transferScreen(
      0,
      `<div class="transferMaster"><span>母版</span><strong>${esc(info.title)}</strong>${button("restartTransfer", "重选", "")}</div>
      <label>样式来源<select id="transferSample">${info.choices.map((o) => option(o.id, o.label, "0")).join("")}</select></label>
      <label class="transferCheck"><input type="checkbox" id="ornaments">带入标题和分隔符的小型 PNG 装饰</label>
      <p class="muted">选定的样式会用于每本目标书的所有章节。装饰图片可能带有图案或文字，请核对后使用。</p>
      <div class="actions">${button("dismiss", "取消")}${button("useMaster", "选择目标书籍 " + icon("arrow"), "primary")}</div>`,
    );
  } catch (e) {
    if (t === transfer) {
      beginTransfer();
      error(e);
    }
  }
}
function masterLine(t) {
  return `<div class="transferMaster"><span>母版</span><div><strong>${esc(t.title)}</strong><small>${esc(t.sampleName)}${t.ornaments ? " · 含装饰" : ""}</small></div>${!t.confirmed && !t.running ? button("restartTransfer", t.items.length ? "重新开始" : "重选", "") : ""}</div>`;
}
function targetPicker(t) {
  const available = books.filter(
    (b) => b.id !== t.source.id && !t.items.some((it) => it.source.id === b.id),
  );
  transferScreen(
    1,
    `${masterLine(t)}<h3>选择要套用版式的书</h3>
    <button class="masterDrop" data-do="localTargets">${icon("plus")}选择本地文件，可多选</button>
    <p class="muted">TXT、EPUB、MOBI · 每本最多 100 MiB，每批最多 ${t.limit} 本。${t.mobi ? "" : "MOBI 需在运行合页的电脑上安装 Calibre，或设置 NOVEL_EBOOK_CONVERT 后重启。"}</p>
    ${available.length ? `<h4>从书架多选</h4><div class="transferShelf" id="transferShelf">${available.map((b) => `<label class="transferCheck"><input type="checkbox" value="${esc(b.id)}"><span>${esc(b.title)}<small>${esc(b.author || "未填写作者")} · ${b.chapters} 章</small></span></label>`).join("")}</div>` : ""}
    <div class="actions">${t.items.length ? button("transferList", "返回清单") : button("restartTransfer", "返回选母版")}${available.length ? '<button class="primary" data-do="shelfTargets" disabled>添加所选书籍</button>' : ""}</div>`,
  );
  if ($("transferShelf"))
    $("transferShelf").onchange = () => {
      const count = all("#transferShelf input:checked").length;
      const b = actionEl("shelfTargets");
      b.disabled = !count;
      b.textContent = count ? "添加 " + count + " 本" : "添加所选书籍";
    };
}
function transferDone(t) {
  return t.items.filter((it) => it.result).length;
}
function transferRow(it, i, t) {
  const name =
    it.result?.title || it.info?.title || it.source.name || it.source.title;
  const status = it.result
    ? "已生成"
    : it.error
      ? "失败"
      : it.active
        ? it.active
        : it.info
          ? "待生成"
          : "待解析";
  const count = it.info?.chapters.filter((ch) => ch.body).length;
  const extra = it.info
    ? `${it.info.author || "未填写作者"} · ${count} 章${it.info.cover ? " · 有封面" : ""}`
    : "";
  const content = `<span class="transferIndex">${String(i + 1).padStart(2, "0")}</span><span><strong>${esc(name)}</strong><small>${esc([it.source.name || "书架项目", extra].filter(Boolean).join(" · "))}</small></span>`;
  const op = (action, text) =>
    `<button data-do="${action}" data-i="${i}" aria-label="${text}第 ${i + 1} 本">${text}</button>`;
  return `<li class="transferRow" data-index="${i}">
    ${it.info && !t.running ? `<button data-do="viewTarget" data-i="${i}" class="transferTitle" aria-pressed="${t.selected === it}">${content}</button>` : `<div class="transferTitle">${content}</div>`}
    <div class="transferOps"><span class="${it.error ? "danger" : it.result ? "success" : "muted"}">${status}</span>
    ${t.running ? "" : it.result ? op("editTransfer", "编辑") + op("getTransfer", "下载") : (it.error || !it.info ? op("retryTransfer", "重试") : "") + ((!t.confirmed || !it.info) && it.source instanceof File ? op("replaceTransfer", "重选") : "") + op("removeTarget", "移除")}</div>
    ${it.error ? `<small class="danger">${esc(it.error)}</small>` : ""}</li>`;
}
function transferList(t, focusIndex) {
  const done = transferDone(t),
    ready = t.items.filter((it) => it.info && !it.result && !it.error).length,
    failed = t.items.filter((it) => it.error).length;
  if (!t.selected?.info || !t.items.includes(t.selected))
    t.selected = t.items.find((it) => it.info);
  const pending = t.items.filter((it) => !it.info && !it.error && !it.active);
  const main = t.running
    ? button("stopTransfer", "停止后续处理")
    : `${pending.length ? button("resumeTransfer", "继续解析 " + pending.length + " 本") : ""}${!t.confirmed ? button("moreTargets", icon("plus") + "添加书籍") : ""}${done ? button("allTransfers", icon("download") + "下载全部 ZIP", ready ? "border" : "primary") : ""}${ready ? button("confirmTransfer", "确认生成 " + ready + " 本新书", "primary") : ""}`;
  transferScreen(
    t.confirmed ? 3 : 2,
    `${masterLine(t)}
    <div class="transferCounts" role="status"><strong>${t.running ? t.running + " " + t.progress + " / " + t.total : `共 ${t.items.length} 本`}</strong><span>${ready} 本待生成 · ${done} 本已生成${failed && !t.running ? button("viewFailures", failed + " 本失败", "danger") : ""}</span></div>
    ${t.running ? `<progress aria-label="批次进度" max="${t.total}" value="${t.progress}"></progress>` : ""}
    <div class="transferGrid ${t.running || !t.selected ? "compact" : ""}"><ol class="transferRows">${t.items.map((it, i) => transferRow(it, i, t)).join("")}</ol>
    ${t.running || !t.selected ? "" : '<div id="transferPreview"></div>'}</div>
    <p class="muted">${t.running ? "完成当前书后停止，其余书可继续处理。" : done ? "新书已存入书架。下载的是本批生成时的版本。" : "选择书名核对章节。每本另存为迁移版，原书保留。"}</p>
    <div class="actions">${!t.running ? button("dismiss", t.confirmed ? "返回书架" : "取消", "") : ""}${main}</div>`,
  );
  if ($("transferPreview")) showTransferPreview(t);
  const row = document.querySelector(`[data-index="${focusIndex}"]`);
  if (t.running) actionEl("stopTransfer").focus({ preventScroll: true });
  if (row) {
    row.scrollIntoView({ block: "nearest" });
    if (!t.running) row.querySelector("button")?.focus({ preventScroll: true });
  }
}
function showTransferPreview(t) {
  const it = t.selected,
    info = it.info;
  it.chapter ||= (
    info.chapters.find((ch) => ch.text) || info.chapters.find((ch) => ch.body)
  ).id;
  const target = $("transferPreview");
  target.innerHTML = `<strong>${esc(info.title)}</strong><select id="transferChapter" aria-label="预览章节">${info.chapters.map((ch) => option(ch.id, ch.title, it.chapter)).join("")}</select><iframe sandbox title="套用母版后的章节预览" id="transferPage"></iframe>`;
  const render = () => {
    it.chapter = $("transferChapter").value;
    $("transferPage").src =
      base +
      "/api" +
      transferPath("preview", t.batch, { key: it.key, chapter: it.chapter });
  };
  $("transferChapter").onchange = render;
  render();
}
async function processTransfers(t, items, confirm = false) {
  if (t !== transfer || t.running || !items.length) return;
  if (confirm) t.confirmed = true;
  t.stop = false;
  t.running = confirm ? "正在生成" : "正在解析";
  t.total = items.length;
  t.progress = 0;
  for (const it of items) {
    if (t.stop || t !== transfer) break;
    const file = it.source instanceof File;
    it.error = null;
    it.active = t.running;
    transferList(t, t.items.indexOf(it));
    try {
      if (confirm)
        it.result = await api(
          transferPath("confirm", t.batch, { key: it.key }),
          {},
        );
      else {
        if (file && it.source.size > 100 * 1024 * 1024)
          throw Error("文件超过 100 MiB，请选择较小的书。");
        it.info = await api(
          transferPath("stage", t.batch, {
            key: it.key,
            ...(file ? { name: it.source.name } : {}),
          }),
          file ? it.source : { project: it.source.id },
        );
      }
    } catch (e) {
      it.error =
        e instanceof TypeError
          ? confirm
            ? "未收到生成结果。重试可找回已完成的新书。"
            : "连接中断，请重试。"
          : e.message || "操作失败，请重试。";
    }
    it.active = null;
    t.progress++;
  }
  t.running = null;
  if (t === transfer)
    transferList(
      t,
      items.length === 1 && items[0].error
        ? t.items.indexOf(items[0])
        : undefined,
    );
}
async function addTargets(t, sources) {
  if (t !== transfer) return;
  if (sources.length + t.items.length > t.limit)
    throw Error("每批最多 " + t.limit + " 本，请减少选择。");
  const added = sources.map((source) => ({ source, key: String(++t.serial) }));
  t.items.push(...added);
  await processTransfers(t, added);
}
function chooseFiles(t, replace) {
  const input = $("transferFiles");
  input.multiple = !replace;
  input.value = "";
  input.onchange = () => {
    const files = [...input.files];
    if (!files.length || t !== transfer) return;
    perform(async () => {
      if (replace) {
        await api(transferPath("remove", t.batch, { key: replace.key }), {});
        if (t !== transfer) return;
        replace.info = null;
        replace.chapter = null;
        replace.key = String(++t.serial);
        replace.source = files[0];
        await processTransfers(t, [replace]);
      } else await addTargets(t, files);
    });
  };
  input.click();
}
const transferActions = {
  restartTransfer: () => {
    if (transfer.items.length)
      transferScreen(
        0,
        '<h3>重新选择母版？</h3><p>本批清单和预览将清空，原书会保留。</p><div class="actions">' +
          button("transferList", "返回清单") +
          button("resetTransfer", "重新选母版", "primary") +
          "</div>",
      );
    else beginTransfer();
  },
  resetTransfer: beginTransfer,
  masterFile: () => {
    const t = transfer;
    pick(".epub", (file) => readMaster(t, file));
  },
  masterShelf: (b) => readMaster(transfer, books[Number(b.dataset.i)]),
  useMaster: async () => {
    const t = transfer,
      sample = $("transferSample");
    t.sampleName = sample.selectedOptions[0].text;
    const info = await api(transferPath("choose", t.batch), {
      sample: sample.value,
      decorations: $("ornaments").checked,
    });
    if (t === transfer) {
      t.ornaments = info.ornaments;
      targetPicker(t);
    }
  },
  localTargets: () => chooseFiles(transfer),
  shelfTargets: () =>
    addTargets(
      transfer,
      all("#transferShelf input:checked").map((e) =>
        books.find((b) => b.id === e.value),
      ),
    ),
  viewFailures: () => {
    const index = transfer.items.findIndex((it) => it.error);
    if (transfer.items[index].info) {
      transfer.selected = transfer.items[index];
      transferList(transfer);
    }
    const row = document.querySelector('[data-index="' + index + '"]');
    row.querySelector("[data-do=retryTransfer]").focus();
    row.scrollIntoView({ block: "nearest" });
  },
  resumeTransfer: () =>
    processTransfers(
      transfer,
      transfer.items.filter((it) => !it.info && !it.error),
    ),
  moreTargets: () => targetPicker(transfer),
  transferList: () => transferList(transfer),
  viewTarget: (b) => {
    const t = transfer;
    t.selected = t.items[Number(b.dataset.i)];
    all("[data-do=viewTarget]").forEach((el) =>
      el.setAttribute("aria-pressed", String(b === el)),
    );
    showTransferPreview(t);
    b.closest(".transferRow").scrollIntoView({ block: "nearest" });
    if (matchMedia("(max-width:720px)").matches) $("transferChapter").focus();
  },
  removeTarget: async (b) => {
    const t = transfer,
      i = Number(b.dataset.i),
      it = t.items[i];
    await api(transferPath("remove", t.batch, { key: it.key }), {});
    if (t !== transfer) return;
    t.items.splice(i, 1);
    if (t.items.length) transferList(t, Math.min(i, t.items.length - 1));
    else {
      t.confirmed = false;
      targetPicker(t);
    }
  },
  replaceTransfer: (b) =>
    chooseFiles(transfer, transfer.items[Number(b.dataset.i)]),
  retryTransfer: (b) => {
    const it = transfer.items[Number(b.dataset.i)];
    return processTransfers(transfer, [it], !!it.info);
  },
  confirmTransfer: () =>
    processTransfers(
      transfer,
      transfer.items.filter((it) => it.info && !it.result && !it.error),
      true,
    ),
  editTransfer: async (b) => {
    const t = transfer;
    const book = await api(
      "/projects/" + t.items[Number(b.dataset.i)].result.id,
    );
    if (t === transfer) await open(book);
  },
  getTransfer: (b) =>
    transferDownload("download", transfer.items[Number(b.dataset.i)].key),
  allTransfers: () => transferDownload("archive", ""),
};
function transferDownload(op, key) {
  const a = document.createElement("a");
  a.href = base + "/api" + transferPath(op, transfer.batch, { key });
  a.download = "";
  a.click();
}
