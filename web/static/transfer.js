"use strict";

// A batch is local to this dialog. Server drafts stay outside the library until
// each confirmation succeeds. Reuse each item's key on every request retry.
let transfer = null;
const transferPath = (op, batch, params = {}) =>
  "/migration/" + op + "?" + new URLSearchParams({ batch, ...params });

const roleNames = {
  chapter: "章页版型",
  volume: "卷页版型",
  cover: "保留封面",
  front: "保留前页",
  back: "保留后页",
  omit: "跳过",
};

function isEpubSource(src) {
  if (!src) return false;
  if (src instanceof File) return /\.epub$/i.test(src.name);
  return true;
}

function sourceLabel(src) {
  if (!src) return "";
  return src instanceof File ? src.name : src.title;
}

function closeBatchToken(batch) {
  if (!batch) return Promise.resolve();
  return api(transferPath("close", batch), {}).catch(() => {});
}

function endTransfer() {
  const t = transfer;
  transfer = null;
  if (!t) return;
  t.stop = true;
  $("modal").classList.remove("transfer");
  $("transferFiles").value = "";
  $("transferFiles").onchange = null;
  $("picker").value = "";
  picker = null;
  if (t.batch) {
    closeBatchToken(t.batch)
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
  const steps = ["选书与规则", "预览与导出"];
  modal(
    "排版迁移",
    `<ol class="transferSteps twoSteps">${steps
      .map(
        (name, i) =>
          `<li ${step === i ? 'aria-current="step"' : ""}><span>${i + 1}</span>${name}</li>`,
      )
      .join("")}</ol>${contents}`,
    true,
  );
}

function newTransferState() {
  return {
    masterSource: null,
    targetSources: [],
    mode: "full",
    sample: "0",
    ornaments: true,
    fullIndex: 0,
    options: {
      title_from: "source",
      author_fallback: false,
      keep_cover: true,
      keep_front: true,
      keep_back: true,
    },
    roleOverrides: {},
    matterModes: {},
    advancedOpen: false,
    pagesReviewOpen: false,
    showAllPages: false,
    batch: null,
    masterInfo: null,
    plan: null,
    items: [],
    stop: false,
    serial: 0,
    confirmed: false,
    selected: null,
  };
}

function beginTransfer() {
  if (transfer) endTransfer();
  transfer = newTransferState();
  renderSetup(transfer);
}

function canSwapTransfer(t) {
  return Boolean(
    t.masterSource &&
      t.targetSources.length === 1 &&
      isEpubSource(t.targetSources[0]) &&
      !t.confirmed &&
      !t.running,
  );
}

function formatCharsCount(chars) {
  if (!chars) return "";
  if (chars >= 10000) return `约 ${(chars / 10000).toFixed(1)} 万字`;
  return `${chars} 字`;
}

function renderMasterSlot(t) {
  if (!t.masterSource) {
    return `<div class="transferCardBody">
      <button class="masterDrop" data-do="masterFile">${icon("upload")}选择源本 EPUB</button>
      ${
        books.length
          ? `<label class="transferInlineLabel">或从书架选择源本
              <select id="masterShelfSelect">
                <option value="">请选择书架项目…</option>
                ${books.map((b, i) => `<option value="${i}">${esc(b.title)}（${esc(b.author || "未填作者")} · ${b.chapters} 章）</option>`).join("")}
              </select>
            </label>`
          : ""
      }
    </div>`;
  }
  const info = t.masterInfo;
  const plan = t.plan;
  const sum = plan?.summary;
  const badges = sum
    ? [
        sum.cover ? "封面" : "",
        sum.front ? `前置页 ${sum.front}` : "",
        sum.volume ? `卷版式 ${sum.volume}` : "",
        sum.chapter ? `章版式 ${sum.chapter}` : "",
        sum.back ? `后置页 ${sum.back}` : "",
      ]
        .filter(Boolean)
        .join(" · ")
    : "";
  return `<div class="transferPickedCard">
    <div class="masterIdentity">
      ${plan?.thumbnail ? `<img alt="源本封面" src="${base}/api${transferPath("cover", t.batch, { index: t.fullIndex })}">` : ""}
      <div>
        <strong>${esc(plan?.title || info?.title || sourceLabel(t.masterSource))}</strong>
        <small>${esc((plan?.author || (t.masterSource instanceof File ? "" : t.masterSource.author) || "源本未标注作者") + (badges ? " · " + badges : ""))}</small>
        <small class="muted">${esc(t.masterSource instanceof File ? t.masterSource.name : "来自书架")}</small>
      </div>
    </div>
    ${t.masterLoading ? '<p class="muted" role="status">正在解析源本结构与样式…</p>' : ""}
    <div class="transferCardOps">
      <button type="button" class="border" data-do="masterFile">更换文件</button>
      ${books.length ? `<button type="button" class="border" data-do="clearMaster">从书架重选</button>` : `<button type="button" class="border" data-do="clearMaster">清除</button>`}
    </div>
  </div>`;
}

function renderTargetSlot(t) {
  const available = books.filter(
    (b) =>
      !(t.masterSource && !(t.masterSource instanceof File) && b.id === t.masterSource.id) &&
      !t.targetSources.some((s) => !(s instanceof File) && s.id === b.id),
  );
  const pickedList = t.targetSources.length
    ? `<ul class="transferTargetChips">${t.targetSources
        .map(
          (src, i) => `<li>
            <span><strong>${esc(sourceLabel(src))}</strong><small>${src instanceof File ? "本地文件 · " + (src.size / (1024 * 1024)).toFixed(1) + " MiB" : "书架项目 · " + src.chapters + " 章"}</small></span>
            <button type="button" class="border" data-do="removeSetupTarget" data-i="${i}" aria-label="移除 ${esc(sourceLabel(src))}">移除</button>
          </li>`,
        )
        .join("")}</ul>`
    : "";
  return `<div class="transferCardBody">
    ${pickedList}
    <button class="masterDrop" data-do="localTargets">${icon("plus")}${t.targetSources.length ? "继续添加正文书" : "选择正文书（EPUB / TXT / MOBI）"}</button>
    ${
      available.length
        ? `<label class="transferInlineLabel">或从书架添加正文书
            <select id="targetShelfSelect">
              <option value="">请选择书架项目…</option>
              ${available.map((b) => `<option value="${esc(b.id)}">${esc(b.title)}（${esc(b.author || "未填作者")} · ${b.chapters} 章）</option>`).join("")}
            </select>
          </label>`
        : ""
    }
    <p class="muted">支持多选，每本最多 100 MiB；仅提取正文与章节结构，不会修改原文件。</p>
  </div>`;
}

function effectiveMatterPages(t) {
  return (t.plan?.pages || [])
    .map((p, idx) => ({ ...p, idx, role: t.roleOverrides[idx] || p.role }))
    .filter((p) => p.role === "front" || p.role === "back");
}

function effectiveMatterMode(t, p) {
  if (p.role === "front" && !t.options.keep_front) return "omit";
  if (p.role === "back" && !t.options.keep_back) return "omit";
  if (t.matterModes[p.idx]) return t.matterModes[p.idx];
  return p.default_matter_mode || (p.replaceable ? "replace" : "omit");
}

function matterSummaryInfo(t, p) {
  const mode = effectiveMatterMode(t, p);
  if (mode === "replace") {
    return {
      badge: "源本样式 + 正文书内容",
      tone: "ok",
      detail:
        p.matter_kind === "titlepage"
          ? "填入正文书书籍信息（无对应内容则跳过）"
          : "匹配正文书对应内容（无对应则自动跳过）",
    };
  }
  if (mode === "keep_source") {
    return {
      badge: "保留源本原文与样式",
      tone: "warn",
      detail: "沿用源本此页全部文字与样式",
    };
  }
  const disabledByGroup =
    (p.role === "front" && !t.options.keep_front) ||
    (p.role === "back" && !t.options.keep_back);
  return {
    badge: "跳过此页",
    tone: "muted",
    detail: disabledByGroup
      ? "已在高级微调中关闭"
      : p.matter_kind === "reader_guide"
        ? "阅读器设置说明，目标书无对应内容"
        : p.fallback_reason || "已设置为跳过",
  };
}

function renderMatterSummary(t) {
  if (t.mode !== "full" || !t.plan) return "";
  const pages = effectiveMatterPages(t);
  if (!pages.length) {
    return `<div class="transferMatterSummary">
      <div class="transferMatterSummaryHead"><strong>前后附页处理摘要</strong><small class="muted">源本无前置或后置附页</small></div>
    </div>`;
  }
  return `<div class="transferMatterSummary">
    <div class="transferMatterSummaryHead">
      <strong>前后附页处理摘要</strong>
      <small class="muted">默认保留源本视觉样式并替换为正文书内容；可在下方「高级微调 → 前后附页内容」逐页修改</small>
    </div>
    <ul class="transferMatterList">
      ${pages
        .map((p) => {
          const info = matterSummaryInfo(t, p);
          return `<li>
            <span class="transferMatterName"><strong>${esc(p.label)}</strong><small>${esc(p.matter_kind_label || (p.role === "front" ? "前置" : "后置"))} · ${esc(p.path)}</small></span>
            <span class="transferMatterState"><em class="transferMatterBadge" data-tone="${info.tone}">${esc(info.badge)}</em><small class="muted">${esc(info.detail)}</small></span>
          </li>`;
        })
        .join("")}
    </ul>
  </div>`;
}

function renderAdvancedOptions(t) {
  const info = t.masterInfo;
  if (!info) return "";
  if (t.mode === "style") {
    return `<details class="transferAdvanced" open>
      <summary>文字样式选项</summary>
      <div class="transferAdvancedBody">
        <label>样式来源<select id="transferSample">${info.choices.map((o) => option(o.id, o.label, t.sample)).join("")}</select></label>
        <label class="transferCheck"><input type="checkbox" id="ornaments" ${t.ornaments ? "checked" : ""}>带入标题和分隔符的小型 PNG 装饰</label>
      </div>
    </details>`;
  }
  const plan = t.plan;
  const pages = plan?.pages || [];
  const matterPages = effectiveMatterPages(t);
  const specialPages = pages
    .map((p, idx) => ({ ...p, idx, role: t.roleOverrides[idx] || p.role }))
    .filter((p) => t.showAllPages || p.role !== "chapter");
  const roleCountLabel = plan?.summary
    ? `封面 ${plan.summary.cover} · 前置 ${plan.summary.front} · 卷版式 ${plan.summary.volume} · 章版式 ${plan.summary.chapter} · 后置 ${plan.summary.back}`
    : `${pages.length} 页`;
  return `<details class="transferAdvanced" ${t.advancedOpen ? "open" : ""}>
    <summary>高级微调（可选）</summary>
    <div class="transferAdvancedBody">
      ${
        info.fullSources.length > 1
          ? `<label>源本版本<select id="fullSource">${info.fullSources.map((label, i) => option(String(i), label, String(t.fullIndex))).join("")}</select></label>`
          : ""
      }
      <div class="transferOptionGrid">
        <label>书名来源
          <select id="optTitleFrom">
            ${option("source", "使用源本标题（推荐）", t.options.title_from)}
            ${option("target", "保留正文书标题", t.options.title_from)}
          </select>
        </label>
        <div class="transferCheckGroup">
          <label class="transferCheck"><input type="checkbox" id="optAuthorFallback" ${t.options.author_fallback ? "checked" : ""}>源本未填作者时，补充正文书作者</label>
          <label class="transferCheck"><input type="checkbox" id="optKeepCover" ${t.options.keep_cover ? "checked" : ""}>沿用源本封面与封面页</label>
          <label class="transferCheck"><input type="checkbox" id="optKeepFront" ${t.options.keep_front ? "checked" : ""}>启用源本前置附页（默认保留样式、替换为正文书内容）</label>
          <label class="transferCheck"><input type="checkbox" id="optKeepBack" ${t.options.keep_back ? "checked" : ""}>启用源本后置附页（默认保留样式、替换为正文书内容）</label>
        </div>
      </div>
      ${
        matterPages.length
          ? `<div class="transferMatterSection">
              <div class="transferMatterSectionHead">
                <strong>前后附页内容</strong>
                <small class="muted">每张附页可单独设置：用源本样式填入正文书内容、保留源本原文或跳过。</small>
              </div>
              <div class="transferMatterRows">${matterPages
                .map((p) => {
                  const mode = effectiveMatterMode(t, p);
                  const groupOff =
                    (p.role === "front" && !t.options.keep_front) ||
                    (p.role === "back" && !t.options.keep_back);
                  return `<label class="transferMatterRow ${groupOff ? "is-disabled" : ""}">
                    <span>
                      <strong>${esc(p.label)}</strong>
                      <small>${esc(p.matter_kind_label || "")} · ${esc(p.path)}</small>
                      ${!p.replaceable && p.fallback_reason ? `<small class="transferMatterWarn">${esc(p.fallback_reason)}</small>` : ""}
                    </span>
                    <select data-matter-index="${p.idx}" ${groupOff ? "disabled" : ""}>
                      <option value="replace" ${mode === "replace" ? "selected" : ""} ${p.replaceable ? "" : "disabled"}>使用源本样式 + 填入正文书对应内容</option>
                      <option value="keep_source" ${mode === "keep_source" ? "selected" : ""}>保留源本原文字与样式</option>
                      <option value="omit" ${mode === "omit" ? "selected" : ""}>跳过此页</option>
                    </select>
                  </label>`;
                })
                .join("")}</div>
            </div>`
          : ""
      }
      ${
        pages.length
          ? `<details class="transferPagesReview" ${t.pagesReviewOpen ? "open" : ""}>
              <summary>核对页面用途 · ${esc(roleCountLabel)}</summary>
              <p class="muted">已自动识别封面、前后附页、分卷页和正文章页版型。如某页识别有误，可手动改选；章页和卷页只取版式，不会带入源本正文。</p>
              <div class="pageRoles">${specialPages
                .map(
                  (p) =>
                    `<label><span>${esc(p.label)}<small>${esc(p.path)}</small></span><select data-page-index="${p.idx}">${Object.entries(
                      roleNames,
                    )
                      .map(([key, label]) => option(key, label, p.role))
                      .join("")}</select></label>`,
                )
                .join("")}</div>
              ${
                pages.some((p) => p.role === "chapter") && !t.showAllPages
                  ? `<button type="button" class="border" data-do="showAllMasterPages">展开全部 ${pages.length} 页（含所有章节）</button>`
                  : ""
              }
            </details>`
          : ""
      }
    </div>
  </details>`;
}

function renderSetup(t) {
  const ready = Boolean(t.masterInfo && !t.masterLoading && t.targetSources.length && (t.mode === "style" || t.plan));
  transferScreen(
    0,
    `<div class="transferDual">
      <section class="transferSlot" aria-label="源本选择">
        <div class="transferSlotHead">
          <span class="transferBadge">1. 源本</span>
          <small>沿用样式、封面、元数据、字体与前后附页</small>
        </div>
        ${renderMasterSlot(t)}
      </section>
      <div class="transferSwapCol">
        <button type="button" class="border transferSwapBtn" data-do="swapTransfer" ${canSwapTransfer(t) ? "" : "disabled"} title="对调源本与正文书">
          ${icon("undo")}<span>对调两本书</span>
        </button>
      </div>
      <section class="transferSlot" aria-label="正文书选择">
        <div class="transferSlotHead">
          <span class="transferBadge">2. 正文书</span>
          <small>仅提取正文内容与正文章节结构</small>
        </div>
        ${renderTargetSlot(t)}
      </section>
    </div>

    <fieldset class="transferMode">
      <legend>迁移方案</legend>
      <label class="transferCheck transferModeCard">
        <input type="radio" name="mode" value="full" ${t.mode === "full" ? "checked" : ""}>
        <span><strong>除正文和正文章节结构外，全部沿用源本（推荐）</strong>
        <small>保留源本封面、CSS 样式、字体、装饰图与前后附页视觉样式；前后附页文字默认替换为正文书对应内容，正文原样迁入。</small></span>
      </label>
      <label class="transferCheck transferModeCard">
        <input type="radio" name="mode" value="style" ${t.mode === "style" ? "checked" : ""}>
        <span><strong>仅迁移基础文字样式</strong>
        <small>保留正文书自己的封面与书名资料，只套用源本的基础字距、行距、缩进等排版样式。</small></span>
      </label>
    </fieldset>

    ${renderMatterSummary(t)}
    ${t.plan?.warnings?.length && t.mode === "full" ? `<p class="transferNote">${t.plan.warnings.map(esc).join(" ")}</p>` : ""}
    ${renderAdvancedOptions(t)}

    <div class="actions">
      ${button("dismiss", "取消")}
      <button type="button" class="primary" data-do="startAnalysis" ${ready ? "" : "disabled"}>开始分析并预览 ${icon("arrow")}</button>
    </div>`,
  );
  bindSetupEvents(t);
}

function bindSetupEvents(t) {
  const masterSel = $("masterShelfSelect");
  if (masterSel) {
    masterSel.onchange = () => {
      if (masterSel.value === "") return;
      loadMasterSource(t, books[Number(masterSel.value)]);
    };
  }
  const targetSel = $("targetShelfSelect");
  if (targetSel) {
    targetSel.onchange = () => {
      if (!targetSel.value) return;
      const picked = books.find((b) => b.id === targetSel.value);
      if (picked) {
        t.targetSources.push(picked);
        renderSetup(t);
      }
    };
  }
  const modeField = document.querySelector(".transferMode");
  if (modeField) {
    modeField.onchange = (e) => {
      if (e.target.name !== "mode") return;
      t.mode = e.target.value;
      if (t.mode === "full" && t.masterInfo && !t.plan && !t.masterLoading) {
        inspectMasterPlan(t);
      } else {
        renderSetup(t);
      }
    };
  }
  if ($("transferSample")) {
    $("transferSample").onchange = () => {
      t.sample = $("transferSample").value;
    };
  }
  if ($("ornaments")) {
    $("ornaments").onchange = () => {
      t.ornaments = $("ornaments").checked;
    };
  }
  if ($("fullSource")) {
    $("fullSource").onchange = () => {
      t.fullIndex = Number($("fullSource").value);
      t.roleOverrides = {};
      t.matterModes = {};
      inspectMasterPlan(t);
    };
  }
  const advEl = document.querySelector(".transferAdvanced");
  if (advEl) {
    advEl.ontoggle = () => {
      t.advancedOpen = advEl.open;
    };
  }
  const revEl = document.querySelector(".transferPagesReview");
  if (revEl) {
    revEl.ontoggle = () => {
      t.pagesReviewOpen = revEl.open;
    };
  }
  if ($("optTitleFrom")) {
    $("optTitleFrom").onchange = () => {
      t.options.title_from = $("optTitleFrom").value;
    };
  }
  if ($("optAuthorFallback")) {
    $("optAuthorFallback").onchange = () => {
      t.options.author_fallback = $("optAuthorFallback").checked;
    };
  }
  if ($("optKeepCover")) {
    $("optKeepCover").onchange = () => {
      t.options.keep_cover = $("optKeepCover").checked;
    };
  }
  if ($("optKeepFront")) {
    $("optKeepFront").onchange = () => {
      t.options.keep_front = $("optKeepFront").checked;
      renderSetup(t);
    };
  }
  if ($("optKeepBack")) {
    $("optKeepBack").onchange = () => {
      t.options.keep_back = $("optKeepBack").checked;
      renderSetup(t);
    };
  }
  all(".transferMatterRows select").forEach((sel) => {
    sel.onchange = () => {
      t.matterModes[Number(sel.dataset.matterIndex)] = sel.value;
      renderSetup(t);
    };
  });
  all(".pageRoles select").forEach((sel) => {
    sel.onchange = () => {
      t.roleOverrides[Number(sel.dataset.pageIndex)] = sel.value;
      renderSetup(t);
    };
  });
}

async function loadMasterSource(t, source) {
  if (t !== transfer) return;
  const oldBatch = t.batch;
  t.batch = null;
  t.masterInfo = null;
  t.plan = null;
  t.roleOverrides = {};
  t.matterModes = {};
  t.showAllPages = false;
  t.masterSource = source;
  t.masterLoading = true;
  renderSetup(t);
  if (oldBatch) closeBatchToken(oldBatch);
  const file = source instanceof File;
  try {
    const info = await api(
      "/migration/master" + (file ? "?name=" + encodeURIComponent(source.name) : ""),
      file ? source : { project: source.id },
    );
    if (t !== transfer || t.masterSource !== source) {
      closeBatchToken(info.batch);
      return;
    }
    t.batch = info.batch;
    t.masterInfo = info;
    t.fullIndex = 0;
    if (t.mode === "full") {
      await inspectMasterPlan(t);
    } else {
      t.masterLoading = false;
      renderSetup(t);
    }
  } catch (e) {
    if (t === transfer) {
      t.masterSource = null;
      t.masterLoading = false;
      renderSetup(t);
      error(e);
    }
  }
}

async function inspectMasterPlan(t) {
  if (!t.batch || t !== transfer) return;
  t.masterLoading = true;
  renderSetup(t);
  try {
    const plan = await api(transferPath("inspect", t.batch), { index: t.fullIndex });
    if (t !== transfer) return;
    t.plan = plan;
    t.masterLoading = false;
    renderSetup(t);
  } catch (e) {
    if (t === transfer) {
      t.masterLoading = false;
      renderSetup(t);
      error(e);
    }
  }
}

function buildEffectiveRoles(t) {
  if (!t.plan) return null;
  return t.plan.pages.map((p, idx) => t.roleOverrides[idx] || p.role);
}

function buildEffectiveMatterModes(t) {
  const result = {};
  for (const p of effectiveMatterPages(t)) {
    result[String(p.idx)] = effectiveMatterMode(t, p);
  }
  return result;
}

async function startAnalysis(t) {
  if (t !== transfer || !t.masterInfo || !t.targetSources.length) return;
  try {
    const options =
      t.mode === "full"
        ? {
            mode: "full",
            index: t.fullIndex,
            roles: buildEffectiveRoles(t),
            options: { ...t.options, matter_modes: buildEffectiveMatterModes(t) },
          }
        : {
            mode: "style",
            sample: t.sample,
            decorations: t.ornaments,
          };
    // Ensure a clean batch if user navigated back from preview and re-ran.
    if (t.items.length) {
      const oldBatch = t.batch;
      t.items = [];
      t.selected = null;
      t.batch = null;
      await closeBatchToken(oldBatch);
      const file = t.masterSource instanceof File;
      const info = await api(
        "/migration/master" + (file ? "?name=" + encodeURIComponent(t.masterSource.name) : ""),
        file ? t.masterSource : { project: t.masterSource.id },
      );
      if (t !== transfer) {
        closeBatchToken(info.batch);
        return;
      }
      t.batch = info.batch;
      t.masterInfo = info;
      if (t.mode === "full") {
        t.plan = await api(transferPath("inspect", t.batch), { index: t.fullIndex });
      }
    }
    const chosen = await api(transferPath("choose", t.batch), options);
    if (t !== transfer) return;
    t.full = t.mode === "full";
    t.warnings = chosen.warnings || [];
    t.ornaments = chosen.ornaments || 0;
    t.sampleName = t.full
      ? `全部沿用源本 · ${t.plan.title}`
      : `仅迁移文字样式 · ${t.masterInfo.choices.find((c) => c.id === t.sample)?.label || ""}`;
    t.items = t.targetSources.map((source) => ({
      source,
      key: String(++t.serial),
    }));
    await processTransfers(t, t.items, false);
  } catch (e) {
    if (t === transfer) error(e);
  }
}

function transferDone(t) {
  return t.items.filter((it) => it.result).length;
}

function transferRow(it, i, t) {
  const name =
    it.result?.title ||
    it.info?.target ||
    it.info?.title ||
    it.source.name ||
    it.source.title;
  const status = it.result
    ? "已生成"
    : it.error
      ? "失败"
      : it.active
        ? it.active
        : it.info
          ? "待导出"
          : "待解析";
  const count = it.info?.chapters.filter((ch) => ch.body).length;
  const charsTxt = formatCharsCount(it.info?.chars);
  const extra = it.info
    ? [it.info.author || "未填作者", `${count} 章`, charsTxt, it.info.cover ? "含封面" : ""]
        .filter(Boolean)
        .join(" · ")
    : "";
  const content = `<span class="transferIndex">${String(i + 1).padStart(2, "0")}</span><span><strong>${esc(name)}</strong><small>${esc([it.source.name || "书架项目", extra].filter(Boolean).join(" · "))}</small></span>`;
  const op = (action, text, cls = "border") =>
    `<button type="button" class="${cls}" data-do="${action}" data-i="${i}" aria-label="${text}第 ${i + 1} 本">${text}</button>`;
  return `<li class="transferRow" data-index="${i}">
    ${
      it.info && !t.running
        ? `<button type="button" data-do="viewTarget" data-i="${i}" class="transferTitle" aria-pressed="${t.selected === it}">${content}</button>`
        : `<div class="transferTitle">${content}</div>`
    }
    <div class="transferOps">
      <span class="${it.error ? "danger" : it.result ? "success" : "muted"}">${status}</span>
      ${
        t.running
          ? ""
          : it.result
            ? op("editTransfer", "打开编辑") + op("getTransfer", "导出 EPUB", "primary")
            : (it.error || !it.info ? op("retryTransfer", "重试") : "") +
              op("removeTarget", "移除")
      }
    </div>
    ${it.info?.excluded?.length ? `<small class="muted">已自动排除正文书附页：${it.info.excluded.map(esc).join("、")}</small>` : ""}
    ${it.error ? `<small class="danger">${esc(it.error)}</small>` : ""}
  </li>`;
}

function transferList(t, focusIndex) {
  const done = transferDone(t),
    ready = t.items.filter((it) => it.info && !it.result && !it.error).length,
    failed = t.items.filter((it) => it.error).length;
  if (!t.selected?.info || !t.items.includes(t.selected))
    t.selected = t.items.find((it) => it.info);
  const pending = t.items.filter((it) => !it.info && !it.error && !it.active);
  const main = t.running
    ? button("stopTransfer", "停止处理")
    : `${pending.length ? button("resumeTransfer", "继续解析 " + pending.length + " 本") : ""}
       ${done > 1 ? button("allTransfers", icon("download") + "下载全部 ZIP", ready ? "border" : "primary") : ""}
       ${ready ? button("confirmTransfer", "生成并存入书架（" + ready + " 本）", "border") + button("confirmAndExport", "一键生成并导出 EPUB", "primary") : ""}`;

  const summaryBanner = `<div class="transferMaster">
    <span>${t.full ? "全部沿用源本" : "仅迁移样式"}</span>
    <div>
      <strong>${esc(t.masterInfo.title)} → ${t.items.length === 1 ? esc(sourceLabel(t.items[0].source)) : `${t.items.length} 本正文书`}</strong>
      <small>${esc(t.sampleName)}${t.warnings?.length ? " · " + esc(t.warnings[0]) : ""}</small>
    </div>
    ${!t.confirmed && !t.running ? button("backToSetup", "修改设置", "border") : ""}
  </div>`;

  transferScreen(
    1,
    `${summaryBanner}
    <div class="transferCounts" role="status">
      <strong>${t.running ? t.running + " " + t.progress + " / " + t.total : `共 ${t.items.length} 本`}</strong>
      <span>${ready} 本待生成 · ${done} 本已入架${failed && !t.running ? button("viewFailures", failed + " 本失败", "danger") : ""}</span>
    </div>
    ${t.running ? `<progress aria-label="批次进度" max="${t.total}" value="${t.progress}"></progress>` : ""}
    <div class="transferGrid ${t.running || !t.selected ? "compact" : ""}">
      <ol class="transferRows">${t.items.map((it, i) => transferRow(it, i, t)).join("")}</ol>
      ${t.running || !t.selected ? "" : '<div id="transferPreview"></div>'}
    </div>
    <p class="muted">${
      t.running
        ? "完成当前书后停止，不会修改任何原始文件。"
        : done
          ? "新书已存入书架。点击「导出 EPUB」将保存到默认导出文件夹（同名自动编号防覆盖）或弹出保存位置。"
          : "请先在右侧预览封面、前后附页、目录与正文章节排版，确认无误后一键生成或导出。"
    }</p>
    <div class="actions">
      ${!t.running ? button("dismiss", t.confirmed ? "完成并返回书架" : "取消", "") : ""}
      ${main}
    </div>`,
  );
  if ($("transferPreview")) showTransferPreview(t);
  const row = document.querySelector(`[data-index="${focusIndex}"]`);
  if (t.running) actionEl("stopTransfer")?.focus({ preventScroll: true });
  if (row) {
    row.scrollIntoView({ block: "nearest" });
    if (!t.running) row.querySelector("button")?.focus({ preventScroll: true });
  }
}

function showTransferPreview(t) {
  const it = t.selected,
    info = it.info;
  const firstProse = (
    info.chapters.find((ch) => ch.text) || info.chapters.find((ch) => ch.body)
  )?.id;
  it.chapter ||= firstProse;
  const pages = info.pages || [];
  const quickItems = [];
  const coverPage = pages.find((p) => p.role === "cover");
  const frontPages = pages.filter((p) => p.role === "front");
  const navPage = pages.find((p) => p.id === "nav");
  const backPages = pages.filter((p) => p.role === "back");
  if (coverPage) quickItems.push({ id: coverPage.id, label: "封面" });
  frontPages.slice(0, 3).forEach((p, idx) =>
    quickItems.push({ id: p.id, label: p.title || (frontPages.length > 1 ? `前置 ${idx + 1}` : "前置附页") }),
  );
  if (navPage) quickItems.push({ id: navPage.id, label: "目录" });
  if (firstProse) quickItems.push({ id: firstProse, label: "正文首章" });
  backPages.slice(0, 3).forEach((p, idx) =>
    quickItems.push({ id: p.id, label: p.title || (backPages.length > 1 ? `后置 ${idx + 1}` : "后置附页") }),
  );

  const report = info.matter_report || [];
  const reportHtml = report.length
    ? `<div class="transferMatterReport">
        <strong>附页处理结果</strong>
        <ul>${report
          .map(
            (r) =>
              `<li><span>${esc(r.label)}</span><small class="transferMatterBadge" data-tone="${
                r.action === "replaced" ? "ok" : r.action === "kept" ? "warn" : "muted"
              }">${esc(r.status_text)}</small></li>`,
          )
          .join("")}</ul>
      </div>`
    : "";

  const allOptions = [...pages, ...info.chapters];
  const target = $("transferPreview");
  target.innerHTML = `<div class="transferPreviewHead">
      <strong>${esc(info.title)}</strong>
      <small>${
        t.full
          ? `样式/封面/字体来自源本 · 正文（${info.chapters.filter((c) => c.body).length} 章 / ${formatCharsCount(info.chars)}）来自《${esc(info.target)}》`
          : `共 ${info.chapters.filter((c) => c.body).length} 章 · ${formatCharsCount(info.chars)}`
      }</small>
      ${info.warnings?.length ? `<small class="muted">${esc(info.warnings.slice(0, 2).join(" "))}</small>` : ""}
    </div>
    ${reportHtml}
    ${
      quickItems.length
        ? `<div class="transferQuickTabs" role="group" aria-label="快速切换预览">${quickItems
            .map(
              (q) =>
                `<button type="button" class="border" data-do="jumpPreview" data-chapter="${esc(q.id)}" aria-pressed="${it.chapter === q.id}">${esc(q.label)}</button>`,
            )
            .join("")}</div>`
        : ""
    }
    <select id="transferChapter" aria-label="选择预览页面或章节">${allOptions.map((ch) => option(ch.id, ch.title, it.chapter)).join("")}</select>
    <iframe sandbox title="迁移排版效果预览" id="transferPage"></iframe>`;

  const render = () => {
    it.chapter = $("transferChapter").value;
    all(".transferQuickTabs button").forEach((b) =>
      b.setAttribute("aria-pressed", String(b.dataset.chapter === it.chapter)),
    );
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
      if (confirm) {
        it.result = await api(
          transferPath("confirm", t.batch, { key: it.key }),
          {},
        );
      } else {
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
            ? "未收到生成结果，请重试。"
            : "连接中断，请重试。"
          : e.message || "操作失败，请重试。";
    }
    it.active = null;
    t.progress++;
  }
  t.running = null;
  if (t === transfer) {
    transferList(
      t,
      items.length === 1 && items[0].error
        ? t.items.indexOf(items[0])
        : undefined,
    );
  }
}

async function exportMigratedItem(t, it) {
  if (!it?.result) return;
  const rawName = (it.result.title || it.info?.title || "迁移新书") + ".epub";
  const filename = exportFolderStore.safeFileName(rawName, it.result.id);
  const apiDownloadPath = "/api" + transferPath("download", t.batch, { key: it.key });

  if (exportFolderStore.isMacNative()) {
    const res = await exportFolderStore.nativeCall({
      op: "exportProjectFile",
      path: apiDownloadPath,
      method: "GET",
      body: null,
      filename,
    });
    if (res?.cancelled) return;
    notify(
      res?.usedDefault
        ? `已保存到默认位置：${res.filename}`
        : `已导出 ${res?.filename || filename}`,
    );
    return;
  }

  let targetDir = await exportFolderStore.resolveWritableDirectoryOnClick();
  if (targetDir.mode === "unavailable") {
    const choice = await askWebUnavailableFolder(targetDir, { single: true });
    if (choice === "cancel") return;
    targetDir = choice === "fallback" ? { mode: "fallback" } : choice;
  }

  const response = await fetch(base + apiDownloadPath);
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw Error(err.error || "导出失败，请重试。");
  }
  const blob = await response.blob();

  if (targetDir.mode === "directory") {
    try {
      const savedName = await exportFolderStore.writeWithoutReplacing(
        targetDir.handle,
        filename,
        blob,
      );
      notify(`已保存到「${targetDir.name}」：${savedName}`);
      return;
    } catch (err) {
      await askWebUnavailableFolder(
        {
          mode: "unavailable",
          reason: err?.name === "NotFoundError" ? "missing" : "unauthorized",
          name: targetDir.name,
        },
        { single: true, blob, filename },
      );
      return;
    }
  }

  saveBlob(blob, filename);
  notify("已导出 " + filename);
}

function chooseTargetFiles(t) {
  const input = $("transferFiles");
  input.multiple = true;
  input.value = "";
  input.onchange = () => {
    const files = [...input.files];
    if (!files.length || t !== transfer) return;
    if (files.length + t.targetSources.length > (t.masterInfo?.limit || 30)) {
      error(Error("每批最多 30 本，请减少选择。"));
      return;
    }
    t.targetSources.push(...files);
    renderSetup(t);
  };
  input.click();
}

const transferActions = {
  masterFile: () => {
    const t = transfer;
    pick(".epub", (file) => loadMasterSource(t, file));
  },
  clearMaster: () => {
    const t = transfer;
    const oldBatch = t.batch;
    t.batch = null;
    t.masterSource = null;
    t.masterInfo = null;
    t.plan = null;
    t.roleOverrides = {};
    renderSetup(t);
    closeBatchToken(oldBatch);
  },
  localTargets: () => chooseTargetFiles(transfer),
  removeSetupTarget: (b) => {
    const t = transfer;
    t.targetSources.splice(Number(b.dataset.i), 1);
    renderSetup(t);
  },
  swapTransfer: () => {
    const t = transfer;
    if (!canSwapTransfer(t)) return;
    const prevMaster = t.masterSource;
    const prevTarget = t.targetSources[0];
    t.targetSources = [prevMaster];
    loadMasterSource(t, prevTarget);
  },
  showAllMasterPages: () => {
    transfer.showAllPages = true;
    renderSetup(transfer);
    document.querySelector(".transferPagesReview")?.setAttribute("open", "");
  },
  startAnalysis: () => startAnalysis(transfer),
  backToSetup: () => {
    const t = transfer;
    if (t.confirmed || t.running) return;
    renderSetup(t);
  },
  viewFailures: () => {
    const index = transfer.items.findIndex((it) => it.error);
    if (index < 0) return;
    if (transfer.items[index].info) {
      transfer.selected = transfer.items[index];
      transferList(transfer);
    }
    const row = document.querySelector('[data-index="' + index + '"]');
    row?.querySelector("[data-do=retryTransfer]")?.focus();
    row?.scrollIntoView({ block: "nearest" });
  },
  resumeTransfer: () =>
    processTransfers(
      transfer,
      transfer.items.filter((it) => !it.info && !it.error),
    ),
  viewTarget: (b) => {
    const t = transfer;
    t.selected = t.items[Number(b.dataset.i)];
    all("[data-do=viewTarget]").forEach((el) =>
      el.setAttribute("aria-pressed", String(b === el)),
    );
    showTransferPreview(t);
    b.closest(".transferRow")?.scrollIntoView({ block: "nearest" });
    if (matchMedia("(max-width:720px)").matches) $("transferChapter")?.focus();
  },
  jumpPreview: (b) => {
    if (!$("transferChapter")) return;
    $("transferChapter").value = b.dataset.chapter;
    $("transferChapter").onchange();
  },
  removeTarget: async (b) => {
    const t = transfer,
      i = Number(b.dataset.i),
      it = t.items[i];
    await api(transferPath("remove", t.batch, { key: it.key }), {});
    if (t !== transfer) return;
    t.items.splice(i, 1);
    t.targetSources.splice(i, 1);
    if (t.items.length) transferList(t, Math.min(i, t.items.length - 1));
    else {
      t.confirmed = false;
      renderSetup(t);
    }
  },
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
  confirmAndExport: async () => {
    const t = transfer;
    const targets = t.items.filter((it) => it.info && !it.result && !it.error);
    await processTransfers(t, targets, true);
    if (t !== transfer) return;
    const done = t.items.filter((it) => it.result);
    if (done.length === 1) {
      await exportMigratedItem(t, done[0]);
    } else if (done.length > 1) {
      transferDownload("archive", "");
    }
  },
  editTransfer: async (b) => {
    const t = transfer;
    const book = await api(
      "/projects/" + t.items[Number(b.dataset.i)].result.id,
    );
    if (t === transfer) await open(book);
  },
  getTransfer: (b) =>
    exportMigratedItem(transfer, transfer.items[Number(b.dataset.i)]),
  allTransfers: () => transferDownload("archive", ""),
};

function transferDownload(op, key) {
  const a = document.createElement("a");
  a.href = base + "/api" + transferPath(op, transfer.batch, { key });
  a.download = "";
  a.click();
}
