// Keep the existing per-paragraph text editors and the project's revision stack.
// DOM positions use UTF-16. Every offset sent to the engine counts code points.
function manuscriptEditor(page) {
  const mac = /Mac|iPhone|iPad/.test(navigator.platform);
  const native = window.webkit?.messageHandlers?.studio;
  const formats = {
    bold: ['加粗', 'B'], italic: ['斜体', 'I'], underline: ['下划线', 'U'],
    strike: ['删除线', 'Shift+X'], clear: ['清除文字格式', '\\'],
  };
  const alignments = {default: '跟随版式', left: '左对齐', center: '居中', right: '右对齐', justify: '两端对齐'};
  const menu = document.createElement('div');
  menu.id = 'formatMenu';
  menu.setAttribute('role', 'menu');
  menu.setAttribute('aria-label', '正文编辑');
  menu.hidden = true;
  document.body.append(menu);
  let target, pressedRange, dragStart, inputMethod = false;

  function paragraph(row, line) {
    let content = '', position = 0;
    if (row.runs) {
      const chars = [...row.text];
      for (const [start, end, marks] of row.runs) {
        content += esc(chars.slice(position, start).join('')) + '<span data-marks="' + esc(marks.join(' ')) + '">' +
          esc(chars.slice(start, end).join('')) + '</span>';
        position = end;
      }
      content += esc(chars.slice(position).join(''));
    } else content = esc(row.text);
    const editable = row.editable
      ? 'role="textbox" aria-multiline="true" aria-label="正文第 ' + (line + 1) + ' 段" contenteditable="plaintext-only" spellcheck="false"'
      : 'title="原书富文本、链接或脚注"';
    return '<p data-line="' + line + '" data-align="' + (row.align || 'default') + '" ' + editable +
      ' class="' + (row.heading ? 'heading' : '') + '">' + content + '</p>';
  }

  function read(el) {
    const line = +el.dataset.line;
    const text = el.textContent === chapter.rows[line].text && !el.querySelector('br, div')
      ? chapter.rows[line].text : el.innerText.replace(/\r/g, '').replace(/\n$/, '');
    const result = {line, text};
    if (!chapter.rows[line].runs) return result;
    // Plaintext-only editing can split a span or insert a line break. Send
    // intervals, never user HTML. Refuse to guess if the draft is ambiguous.
    result.runs = [];
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    let index = 0, offset = 0;
    for (let part = walker.nextNode(); part; part = walker.nextNode()) {
      while (text[index] === '\n' && !part.data.startsWith('\n')) {
        index++;
        offset++;
      }
      // At the end of a block, WebKit and Blink append a caret placeholder
      // newline to the final text node. The saved text omits it too.
      const data = part.data.endsWith('\n') && index + part.length === text.length + 1
        ? part.data.slice(0, -1) : part.data;
      if (!text.startsWith(data, index)) throw Error('段落换行位置已变化，请核对文字后重试。');
      const marks = part.parentElement.closest('[data-marks]')?.dataset.marks;
      const end = offset + [...data].length;
      if (marks && offset < end) result.runs.push([offset, end, marks.split(' ')]);
      index += data.length;
      offset = end;
    }
    return result;
  }

  const block = node => (node?.nodeType === 1 ? node : node?.parentElement)?.closest('#page p[data-line]');
  function rangeNow() {
    const s = getSelection();
    if (!s.rangeCount || s.isCollapsed || preview || !chapter || !node()?.enabled || inputMethod || actionBusy) return;
    const range = s.getRangeAt(0);
    if (block(range.startContainer) && block(range.endContainer)) return range.cloneRange();
  }
  function inside(range, event) {
    return range && [...range.getClientRects()].some(rect =>
      event.clientX >= rect.left && event.clientX <= rect.right && event.clientY >= rect.top && event.clientY <= rect.bottom);
  }
  function offsetIn(el, node, offset) {
    const prefix = document.createRange();
    prefix.selectNodeContents(el);
    prefix.setEnd(node, offset);
    return [...prefix.toString()].length;
  }
  function snapshot(range) {
    const from = block(range.startContainer), to = block(range.endContainer);
    const start = offsetIn(from, range.startContainer, range.startOffset);
    const end = offsetIn(to, range.endContainer, range.endOffset);
    const lines = [];
    for (let el = from; el; el = el.nextElementSibling) {
      if (!el.isContentEditable) return;
      const row = read(el);
      row.lo = el === from ? start : 0;
      row.hi = el === to ? end : [...row.text].length;
      if (row.lo < row.hi) {
        row.hasBreaks = el.textContent !== row.text && !!el.querySelector('br, div');
        lines.push(row);
      }
      if (el === to) break;
    }
    if (!lines.length) return;
    const counts = {bold: 0, italic: 0, underline: 0, strike: 0};
    let total = 0;
    for (const row of lines) {
      total += row.hi - row.lo;
      for (const [lo, hi, marks] of row.runs || []) {
        const overlap = Math.max(0, Math.min(hi, row.hi) - Math.max(lo, row.lo));
        for (const key of marks) counts[key] += overlap;
      }
    }
    const checks = {};
    for (const [key, count] of Object.entries(counts)) checks[key] = count === total ? 'true' : count ? 'mixed' : 'false';
    const align = new Set(lines.map(row => chapter.rows[row.line].align || 'default'));
    return {range, lines, checks, align, generation, revision: state.revision, chapterId: current, from, to};
  }

  // WebKit can hold a cross-paragraph range while painting only the first
  // editing host. Paint each part while dragging and while the menu has focus.
  function highlight(range) {
    if (!CSS.highlights) return;
    const from = block(range?.startContainer), to = block(range?.endContainer);
    if (!from || !to || (from === to && !target)) {
      CSS.highlights.delete('manuscript');
      return;
    }
    const highlights = new Highlight();
    for (let el = from; el; el = el.nextElementSibling) {
      const segment = range.cloneRange();
      if (el !== from) segment.setStart(el, 0);
      if (el !== to) segment.setEnd(el, el.childNodes.length);
      highlights.add(segment);
      if (el === to) break;
    }
    CSS.highlights.set('manuscript', highlights);
  }
  document.addEventListener('selectionchange', () => {
    if (target) return;
    const s = getSelection();
    highlight(s.rangeCount && !s.isCollapsed ? s.getRangeAt(0) : null);
  });

  function selectAcross(anchor, start, focus, end) {
    // WebKit clamps a selection to its editing host. Suspend the editing
    // boundaries only while installing the range, including reverse drags.
    const s = getSelection();
    s.setBaseAndExtent(anchor, start, focus, end);
    if (block(s.focusNode) === block(focus)) return;
    const hosts = [block(anchor), block(focus)].filter(p => p?.isContentEditable);
    try {
      for (const p of hosts) p.removeAttribute('contenteditable');
      s.setBaseAndExtent(anchor, start, focus, end);
    } finally {
      for (const p of hosts) p.setAttribute('contenteditable', 'plaintext-only');
    }
  }
  function restore(range) {
    const first = block(range.startContainer);
    first?.focus({preventScroll:true});
    if (first !== block(range.endContainer))
      return selectAcross(range.startContainer, range.startOffset, range.endContainer, range.endOffset);
    const s = getSelection();
    s.removeAllRanges();
    s.addRange(range);
  }
  function point(line, offset) {
    const p = page.querySelector('[data-line="' + line + '"]');
    if (!p) return;
    const walker = document.createTreeWalker(p, NodeFilter.SHOW_TEXT);
    for (let part = walker.nextNode(); part; part = walker.nextNode()) {
      const chars = [...part.data];
      if (offset <= chars.length) return [part, chars.slice(0, offset).join('').length];
      offset -= chars.length;
    }
  }
  function reselect({first, last, start, end}) {
    const a = point(first, start), b = point(last, end);
    if (!a || !b) return;
    const range = new Range();
    range.setStart(...a);
    range.setEnd(...b);
    restore(range);
    capture();
  }
  function close(returnFocus = false) {
    if (!target) return;
    const {range, from} = target;
    target = null;
    menu.hidden = true;
    if (returnFocus && from.isConnected) {
      restore(range);
      highlight(range);
    } else CSS.highlights?.delete('manuscript');
  }
  function shortcut(key) {
    if (!mac) return 'Ctrl+' + key;
    return (key.startsWith('Shift+') ? '⇧⌘' : '⌘') + key.at(-1);
  }
  function item(id, title, key = '', checked, disabled = false) {
    const role = checked === undefined ? 'menuitem' : 'menuitemcheckbox';
    const state = checked === undefined ? '' : ' aria-checked="' + checked + '"';
    const label = key ? '<kbd aria-hidden="true">' + shortcut(key) + '</kbd>' : '';
    return '<button tabindex="-1" type="button" role="' + role + '" data-command="' + id + '"' + state +
      (disabled ? ' disabled' : '') + '>' + title + label + '</button>';
  }
  function group(name, items, inline = false) {
    return '<div role="group" aria-label="' + name + '"' + (inline ? ' class="inline"' : '') + '>' + items + '</div>';
  }
  function placeMenu(range, x, y) {
    const scale = menu.getBoundingClientRect().width / menu.offsetWidth;
    menu.style.maxHeight = (innerHeight - 12) / scale + 'px';
    const {width, height} = menu.getBoundingClientRect();
    const bounds = range.getBoundingClientRect();
    let left = x + 6, top = y + 5;
    if (bounds.right + width + 18 < innerWidth) left = bounds.right + 10;
    else if (bounds.left > width + 18) left = bounds.left - width - 10;
    else {
      // Keep the selected words visible on small screens. Scroll the menu
      // when only the space above or below the selection is available.
      const above = bounds.top - 14, below = innerHeight - bounds.bottom - 14;
      const room = Math.max(above, below);
      left = (innerWidth - width) / 2;
      if (room > 190) {
        menu.style.maxHeight = room / scale + 'px';
        top = below >= above ? bounds.bottom + 8 : bounds.top - Math.min(height, above) - 8;
      }
    }
    const bottom = innerHeight - menu.getBoundingClientRect().height - 6;
    menu.style.left = Math.max(6, Math.min(left, innerWidth - width - 6)) / scale + 'px';
    menu.style.top = Math.max(6, Math.min(top, bottom)) / scale + 'px';
  }
  function show(range, x, y) {
    const next = snapshot(range);
    if (!next) return false;
    close();
    target = next;
    const {from, to, lines, align, checks} = target;
    const multi = from !== to;
    const selected = lines.length > 1 ? '所选 ' + lines.length + ' 段' : '所在段落';
    const currentAlign = align.size === 1 ? alignments[[...align][0]] : '混合';
    menu.innerHTML = group('选中文字', '<div class="scope">选中文字</div>' +
      Object.entries(formats).map(([key, [name, hotkey]]) => item(key, name, hotkey, checks[key],
        key === 'clear' && Object.values(checks).every(value => value === 'false'))).join('')) +
      group(selected, '<div class="scope">' + selected + '</div>' +
        Object.entries(alignments).map(([key, name]) => item(key, name, '', String(align.size === 1 && align.has(key)))).join(''), true) +
      group('本章', item('chapterStyle', '本章排版…') + item('split', '从选区起点分章…', '', undefined,
        !!node().children.length || (!lines[0].line && !lines[0].lo))) +
      group('历史', item('undo', '撤销', 'Z', undefined, !dirty && !draft && !state.can_undo) +
        item('redo', '重做', 'Shift+Z', undefined, !state.can_redo && !document.queryCommandEnabled('redo')), true) +
      group('编辑', item('cut', '剪切', '', undefined, multi) + item('copy', mac ? '拷贝' : '复制') +
        item('paste', '粘贴', '', undefined, multi) + item('all', '全选'), true) +
      '<div class="systemHint">Shift + 右键打开系统菜单</div>';
    menu.querySelector('.inline .scope').textContent += ' · ' + currentAlign;
    highlight(range);
    menu.hidden = false;
    menu.scrollTop = 0;
    placeMenu(range, x, y);
    menu.querySelector('button').focus({preventScroll:true});
    return true;
  }

  // Saving a draft turns newlines into separate paragraphs. Resolve both
  // endpoints against those paragraphs, then verify the exact saved text.
  async function savedRange(lines, chapterId) {
    const changes = dirty ? pending().find(op => op.op === 'paragraphs')?.changes || [] : [];
    const changed = new Set(changes.map(change => change.line));
    let shift = 0;
    for (const change of changes) {
      if (change.line < lines[0].line) shift += change.text.split('\n').length - 1;
    }
    const saved = [];
    for (const row of lines) {
      if (row.hasBreaks) throw Error('请先保存换行修改，再选择文字排版。');
      const parts = changed.has(row.line) ? row.text.split('\n') : [row.text];
      let offset = 0;
      for (const [index, text] of parts.entries()) {
        const length = [...text].length;
        const start = Math.max(0, row.lo - offset), end = Math.min(length, row.hi - offset);
        if (start < end) saved.push({line: row.line + shift + index, text, start, end});
        offset += length + 1;
      }
      shift += parts.length - 1;
    }
    if (!saved.length) throw Error('请选择正文文字。');
    await save();
    if (current !== chapterId || saved.some(row => row.text !== chapter.rows[row.line]?.text))
      throw Error('正文已变化，请重新选择文字。');
    return {first: saved[0].line, last: saved.at(-1).line, start: saved[0].start, end: saved.at(-1).end};
  }
  async function execute(command, context) {
    if (inputMethod || context.generation !== generation || context.revision !== state.revision ||
        !context.from.isConnected || preview || !node()?.enabled) return;
    const {lines, checks, chapterId, range, from, to} = context;
    if (command === 'copy' || command === 'cut' || command === 'paste') {
      if (command !== 'copy' && from !== to) return;
      if (native) return native.postMessage(command + ':');
      if (command === 'paste') {
        const text = await navigator.clipboard?.readText().catch(() => null);
        if (text == null) throw Error('请按 ' + shortcut('V') + ' 粘贴。');
        const active = getSelection();
        if (!active.rangeCount || range.compareBoundaryPoints(Range.START_TO_START, active.getRangeAt(0)) ||
            range.compareBoundaryPoints(Range.END_TO_END, active.getRangeAt(0))) return;
        document.execCommand('insertText', false, text);
      } else if (!document.execCommand(command)) throw Error('请使用系统编辑菜单。');
      return;
    }
    if (command === 'all') return getSelection().selectAllChildren(from);
    if (command === 'undo' || command === 'redo') return historyAction(command);
    if (command === 'clear' && Object.values(checks).every(value => value === 'false')) return;
    const positions = await savedRange(lines, chapterId);
    if (command === 'chapterStyle') {
      if (mode !== 'style') await changePane('style');
      $('styleScope').value = 'chapter';
      styleValues();
      $('line_height').focus();
      return;
    }
    if (command === 'split') {
      selectedLine = {line:positions.first, start:positions.start};
      structure();
      return;
    }
    const align = Object.hasOwn(alignments, command);
    if (align && context.align.size === 1 && context.align.has(command)) return;
    const mark = align ? 'align' : command;
    const value = align ? command : checks[command] !== 'true';
    const label = align ? '段落对齐 · ' + alignments[command] : formats[command][0];
    await edit([{op:'format', id:current, ...positions, mark, value}], label);
    reselect(positions);
  }

  async function historyAction(command) {
    if (native) return macStudio.historyAction(command);
    if (dirty || draft || (command === 'redo' && document.queryCommandEnabled('redo'))) {
      if (document.execCommand(command) && !pending().length) {
        dirty = draft = false;
        status();
      }
    } else if (state['can_' + command]) {
      await actions[command]();
      page.focus({preventScroll:true});
    }
  }
  function run(command, context) {
    close(true);
    if (context) perform(() => execute(command, context));
  }
  menu.onmousedown = event => event.preventDefault();
  menu.onclick = event => {
    const button = event.target.closest('button:enabled');
    if (button) run(button.dataset.command, target);
  };
  document.addEventListener('pointerdown', event => {
    if (!menu.contains(event.target)) close();
  }, true);
  window.addEventListener('blur', () => close());
  window.addEventListener('resize', () => close(true));
  $('paper').addEventListener('scroll', () => close(true));
  page.addEventListener('compositionstart', () => { inputMethod = true; close(); });
  page.addEventListener('compositionend', () => { inputMethod = false; });
  page.addEventListener('focusout', () => { inputMethod = false; });

  // Editable paragraphs are separate browser editing hosts. Native drags stop
  // at the first host boundary. Extend the actual range across that boundary.
  function extend(event) {
    if (inputMethod || event.ctrlKey || event.button !== 0 || (event.type === 'mousemove' && event.buttons !== 1)) return;
    const s = getSelection(), anchor = block(s.anchorNode), end = block(event.target);
    if (!anchor || !end || anchor === end || anchor !== dragStart) return;
    const caret = document.caretPositionFromPoint?.(event.clientX, event.clientY);
    const fallback = !caret && document.caretRangeFromPoint?.(event.clientX, event.clientY);
    const focus = caret?.offsetNode || fallback?.startContainer;
    if (!end.contains(focus)) return;
    event.preventDefault();
    selectAcross(s.anchorNode, s.anchorOffset, focus, caret?.offset ?? fallback.startOffset);
  }
  page.addEventListener('mousemove', extend);
  page.addEventListener('mouseup', extend, true);
  page.addEventListener('beforeinput', event => {
    const s = getSelection();
    if (!s.isCollapsed && block(s.anchorNode) !== block(s.focusNode)) event.preventDefault();
  });
  page.addEventListener('copy', event => {
    const s = getSelection();
    if (!s.rangeCount) return;
    const range = s.getRangeAt(0);
    if (!block(range.startContainer) || !block(range.endContainer) ||
        block(range.startContainer) === block(range.endContainer)) return;
    const parts = range.cloneContents().querySelectorAll('[data-line]');
    if (!parts.length) return;
    event.preventDefault();
    event.clipboardData.setData('text/plain', [...parts].map(p => p.textContent).join('\n'));
  });
  page.addEventListener('mousedown', event => {
    dragStart = event.button === 0 && !event.ctrlKey ? block(event.target) : null;
    pressedRange = undefined;
    if ((event.button !== 2 && !(event.ctrlKey && mac)) || event.shiftKey) return;
    pressedRange = rangeNow() || null;
    if (!inside(pressedRange, event)) return;
    if (mac && event.button === 0 && event.ctrlKey) show(pressedRange, event.clientX, event.clientY);
    event.preventDefault();
  });
  page.addEventListener('contextmenu', event => {
    const range = pressedRange === undefined ? rangeNow() : pressedRange;
    pressedRange = undefined;
    if (target) return event.preventDefault();
    if (event.shiftKey || inputMethod || !inside(range, event)) return;
    if (show(range, event.clientX, event.clientY)) event.preventDefault();
  });
  document.addEventListener('keydown', event => {
    if (event.isComposing || event.keyCode === 229 || inputMethod || preview || !chapter) return;
    const {key} = event;
    if (target) {
      const items = [...menu.querySelectorAll('button:enabled')];
      const index = items.indexOf(document.activeElement);
      const next = {ArrowDown:index+1, ArrowUp:index-1, ArrowRight:index+1, ArrowLeft:index-1, Home:0, End:items.length-1};
      if (Object.hasOwn(next, key)) {
        event.preventDefault();
        items[(next[key]+items.length)%items.length].focus();
        return;
      }
      if (key === 'Escape' || key === 'Tab') {
        event.preventDefault();
        event.stopImmediatePropagation();
        close(true);
        return;
      }
      if (!event.ctrlKey && !event.metaKey) return;
    } else if (!page.contains(event.target)) return;
    if (key === 'ContextMenu' || (event.shiftKey && key === 'F10')) {
      const range = rangeNow();
      if (!range) return;
      const rect = range.getBoundingClientRect();
      if (show(range, rect.left, rect.bottom)) event.preventDefault();
      return;
    }
    if (!(event.metaKey || event.ctrlKey) || event.altKey) return;
    const keyName = (event.shiftKey ? 'Shift+' : '') + key.toUpperCase();
    const command = Object.keys(formats).find(id => formats[id][1] === keyName);
    if (command) {
      const range = target?.range || rangeNow();
      if (!range) return;
      event.preventDefault();
      run(command, target || snapshot(range));
    } else if (!native && ['Z','Shift+Z','Y'].includes(keyName)) {
      event.preventDefault();
      close(true);
      perform(() => historyAction(keyName === 'Z' ? 'undo' : 'redo'));
    } else if (target) close(true);
  }, true);
  return {paragraph, read, close};
}
