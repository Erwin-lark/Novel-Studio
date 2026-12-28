// Appended only to the bundled editor. The existing editor owns revisions,
// drafts and Agent scope. AppKit receives presentation state, never credentials.
const macStudio = (() => {
  let lastBooks, lastTree, composingText = false, textRedo = false;
  // Keep a visible verb beside every app-owned icon in the manuscript and sheets.
  for (const [action, label] of Object.entries({
    prev: "上一章", next: "下一章", closePanel: "收起", reference: "参考", dismiss: "关闭",
  })) actionEl(action).append(label);
  $("chat").querySelector('[type="submit"]').append("发送");
  $("location").classList.add("macLocation");
  $("desk").querySelector("article").prepend($("location"));
  function post(data) {
    window.webkit.messageHandlers.studio.postMessage(JSON.stringify(data));
  }
  function publish() {
    if (!state && !$("shelf").hasChildNodes()) return;
    if (!state && document.title !== "合页 · Novel-Studio") document.title = "合页 · Novel-Studio";
    if (!state || lastTree !== state.tree) textRedo = false;
    const data = {
      id: state?.id || "", title: state ? $("title").textContent : "", current: current || "",
      mode: mode || "", preview, modal: $("modal").open, composing: composing || composingText,
      dirty: dirty || draft, saving: $("saved").textContent === "保存中",
      undo: !!state?.can_undo || dirty || draft, redo: !!state?.can_redo || textRedo,
      prev: !actionEl("prev").disabled, next: !actionEl("next").disabled,
      typing: document.activeElement.matches("input,textarea"),
    };
    if (lastBooks !== books) {
      data.books = lastBooks = books;
      if (binding?.result) data.createdBook = binding.result.id;
    }
    if (state && lastTree !== state.tree) {
      lastTree = state.tree;
      const outline = (rows, enabled = true) => rows.map((n) => ({
        id: n.id, title: n.title, enabled: enabled && n.included,
        children: outline(n.children, enabled && n.included),
      }));
      data.tree = outline(state.tree);
    } else if (!state) lastTree = null;
    post(data);
  }
  document.addEventListener("focusin", publish);
  document.addEventListener("focusout", () => {
    composingText = false;
    queueMicrotask(publish);
  });
  document.addEventListener("compositionstart", () => { composingText = true; publish(); });
  document.addEventListener("compositionend", () => { composingText = false; publish(); });
  document.addEventListener("input", (event) => {
    textRedo = event.inputType === "historyUndo";
  });
  const changes = new MutationObserver(publish);
  for (const id of ["work", "modal", "drawer", "shelf"]) {
    changes.observe($(id), {subtree: true, childList: true, attributes: true,
      attributeFilter: ["open", "hidden", "aria-busy", "aria-pressed"]});
  }
  function historyAction(action) {
    const input = document.activeElement;
    if (input.matches("input,textarea") || dirty || draft || textRedo) {
      if (document.execCommand(action) && (dirty || draft) && !pending().length) {
        dirty = draft = false;
        status();
      }
      return;
    }
    if (!$("modal").open && state?.["can_" + action]) return actions[action]();
  }
  async function send(action, value) {
    if (actionBusy || composingText || composing) return "请先完成当前操作。";
    manuscript.close(true);
    if ($("modal").open && !["undo", "redo"].includes(action)) return "请先完成当前对话框。";
    actionBusy = true;
    try {
      if (action === "undo" || action === "redo") {
        await historyAction(action);
      } else if (action === "open" || action === "openAgent") {
        await save();
        await open(await api("/projects/" + value));
        if (action === "openAgent") await actions.agent();
      } else if (action === "batchExport") {
        await exportShelf(value);
      } else if (action === "bind") {
        await beginBinding(value);
      } else if (action === "moveNode") {
        await edit([{op: "move", ...value}], "调整目录层级", value.id);
      } else if (action === "chapter") {
        if (!nodeById(value)) throw Error("章节已更改，请重新选择。");
        await go(value);
      } else if (action === "save") {
        await save();
      } else if (action === "next" || action === "prev") {
        await go(actionEl(action).dataset.id);
      } else if (action === "trash") {
        deletedBooks = await api("/trash");
        post({trash: deletedBooks});
      } else if (action === "remove" || action === "restore") {
        const items = action === "remove" ? books : deletedBooks;
        try {
          for (const id of value) {
            const book = items.find((b) => b.id === id);
            if (book) await api("/projects/" + id + "/" + action, {revision: book.revision});
          }
        } finally {
          await home();
          if (action === "restore") {
            deletedBooks = await api("/trash");
            post({trash: deletedBooks});
          }
        }
      } else {
        await actions[action]();
      }
      return "";
    } catch (e) {
      return e.message || "操作未完成，请重试。";
    } finally {
      actionBusy = false;
      publish();
    }
  }
  publish();
  function progress(index, total) {
    const bar = $("dialogbody").querySelector("progress");
    if (!bar || !shelfBatch?.writing) return;
    bar.max = total;
    bar.value = index;
    bar.previousElementSibling.textContent = "正在导出第 " + (index + 1) + " / " + total + " 本…";
  }
  return {send, historyAction, progress, get composing() { return composingText; }};
})();
