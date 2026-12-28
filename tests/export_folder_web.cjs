// Node.js integration tests for Web default export folder settings, IndexedDB persistence,
// File System Access API directory writing, fallback download/ZIP, and recovery flows.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const vm = require('node:vm');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { setTimeout: delay } = require('node:timers/promises');

function createMockIndexedDB(backingMap) {
  return {
    open(name) {
      const req = {};
      queueMicrotask(() => {
        if (!backingMap.has(name)) backingMap.set(name, new Map());
        const dbStores = backingMap.get(name);
        const db = {
          objectStoreNames: { contains: (s) => dbStores.has(s) },
          createObjectStore: (s) => {
            if (!dbStores.has(s)) dbStores.set(s, new Map());
          },
          transaction(storeName) {
            const store = dbStores.get(storeName) || new Map();
            const tx = { oncomplete: null, onerror: null };
            return {
              set oncomplete(fn) {
                tx.oncomplete = fn;
                queueMicrotask(() => fn && fn());
              },
              get oncomplete() { return tx.oncomplete; },
              set onerror(fn) { tx.onerror = fn; },
              objectStore() {
                return {
                  get(key) {
                    const r = {};
                    queueMicrotask(() => {
                      r.result = store.get(key);
                      r.onsuccess && r.onsuccess();
                    });
                    return r;
                  },
                  put(val, key) {
                    const r = {};
                    queueMicrotask(() => {
                      store.set(key, val);
                      r.onsuccess && r.onsuccess();
                    });
                    return r;
                  },
                  delete(key) {
                    const r = {};
                    queueMicrotask(() => {
                      store.delete(key);
                      r.onsuccess && r.onsuccess();
                    });
                    return r;
                  },
                };
              },
            };
          },
          close() {},
        };
        req.result = db;
        req.onupgradeneeded && req.onupgradeneeded();
        req.onsuccess && req.onsuccess();
      });
      return req;
    },
  };
}

class MockDirectoryHandle {
  constructor(dirPath, opts = {}) {
    this.dirPath = dirPath;
    this.name = opts.name || path.basename(dirPath);
    this.permission = opts.permission || 'granted';
    this.promptResult = opts.promptResult || 'granted';
    this.deleted = Boolean(opts.deleted);
  }
  async queryPermission() {
    return this.permission;
  }
  async requestPermission() {
    if (this.permission === 'prompt') {
      this.permission = this.promptResult;
    }
    return this.permission;
  }
  _ensureLive() {
    if (this.deleted || !fs.existsSync(this.dirPath)) {
      const err = new Error('Directory missing');
      err.name = 'NotFoundError';
      throw err;
    }
    if (this.permission !== 'granted') {
      const err = new Error('Permission denied');
      err.name = 'NotAllowedError';
      throw err;
    }
  }
  async *keys() {
    this._ensureLive();
    for (const entry of fs.readdirSync(this.dirPath)) {
      yield entry;
    }
  }
  async getFileHandle(name, options = {}) {
    this._ensureLive();
    const target = path.join(this.dirPath, name);
    if (!fs.existsSync(target)) {
      if (!options.create) {
        const err = new Error('File not found');
        err.name = 'NotFoundError';
        throw err;
      }
    }
    return {
      name,
      async createWritable() {
        const chunks = [];
        return {
          async write(data) {
            if (data instanceof Blob) {
              chunks.push(Buffer.from(await data.arrayBuffer()));
            } else if (data instanceof ArrayBuffer || ArrayBuffer.isView(data)) {
              chunks.push(Buffer.from(data.buffer || data));
            } else {
              chunks.push(Buffer.from(String(data)));
            }
          },
          async close() {
            fs.writeFileSync(target, Buffer.concat(chunks));
          },
          async abort() {},
        };
      },
    };
  }
}

function makeElement(id = '') {
  const listeners = new Map();
  let _innerHTML = '';
  let _textContent = '';
  const el = {
    id,
    tagName: 'DIV',
    dataset: {},
    style: {},
    hidden: false,
    disabled: false,
    open: false,
    value: '',
    checked: false,
    readOnly: false,
    inert: false,
    options: [{ disabled: false }, { disabled: false }, { disabled: false }],
    classList: {
      _set: new Set(),
      add(...c) { c.forEach(x => this._set.add(x)); },
      remove(...c) { c.forEach(x => this._set.delete(x)); },
      toggle(c, f) { if (f === undefined) { if (this._set.has(c)) this._set.delete(c); else this._set.add(c); } else if (f) this._set.add(c); else this._set.delete(c); },
      contains(c) { return this._set.has(c); },
    },
    children: [],
    childNodes: [],
    firstElementChild: null,
    lastElementChild: null,
    previousElementSibling: null,
    nextElementSibling: null,
    attributes: new Map(),
    setAttribute(k, v) { this.attributes.set(k, String(v)); },
    getAttribute(k) { return this.attributes.get(k) ?? null; },
    removeAttribute(k) { this.attributes.delete(k); },
    hasChildNodes() { return false; },
    append() {},
    prepend() {},
    before() {},
    after() {},
    replaceChildren() { _innerHTML = ''; },
    insertAdjacentHTML() {},
    focus() {},
    click() {
      this.clicked = (this.clicked || 0) + 1;
      for (const fn of listeners.get('click') || []) fn({ preventDefault() {}, target: el });
    },
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    removeEventListener(type, fn) {
      const list = listeners.get(type);
      if (list) listeners.set(type, list.filter(f => f !== fn));
    },
    showModal() { this.open = true; },
    close() {
      this.open = false;
      for (const fn of listeners.get('close') || []) fn({});
    },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    closest() { return null; },
    contains() { return false; },
    getClientRects() { return [1]; },
    get innerHTML() { return _innerHTML; },
    set innerHTML(v) { _innerHTML = String(v); },
    get textContent() { return _textContent; },
    set textContent(v) { _textContent = String(v); },
  };
  return el;
}

function loadAppContext({ baseUrl, cookie, idbBacking, pickerImpl, secure = true, hasPicker = true }) {
  const elements = new Map();
  const baseIds = [
    'home', 'work', 'shelf', 'search', 'sort', 'libraryTitle', 'selectedCount', 'menuCount',
    'selectBooks', 'jobCount', 'shelfSidebar', 'dropHint', 'title', 'saved', 'saveError',
    'left', 'right', 'desk', 'paper', 'page', 'preview', 'words', 'position', 'location',
    'find', 'tree', 'total', 'panelTitle', 'assistant', 'details', 'model', 'thread',
    'proposalActions', 'chat', 'selection', 'scopeText', 'message', 'scope', 'reference',
    'asset', 'drawer', 'modal', 'caption', 'dialogbody', 'settingsStatus', 'warning',
    'toast', 'picker', 'transferFiles', 'endpoint', 'secret', 'modelName',
    'exportFolderBadge', 'exportFolderBox', 'webFolderReauth', 'webFolderChoose',
    'webFolderFallback', 'webFolderCancel',
  ];
  for (const id of baseIds) elements.set(id, makeElement(id));
  elements.get('drawer').firstElementChild = makeElement('left');
  elements.get('drawer').firstElementChild.querySelector = () => makeElement();
  elements.get('chat').querySelector = () => makeElement();
  elements.get('assistant').querySelector = () => makeElement();

  const downloads = [];
  const doc = {
    title: '',
    activeElement: elements.get('libraryTitle'),
    getElementById(id) {
      if (!elements.has(id)) elements.set(id, makeElement(id));
      return elements.get(id);
    },
    querySelector(sel) {
      if (sel === '[name="studio-base"]') return { content: '' };
      if (sel.startsWith('[data-do="')) return makeElement();
      return null;
    },
    querySelectorAll() { return []; },
    createElement(tag) {
      const el = makeElement();
      el.tagName = tag.toUpperCase();
      if (tag === 'a') {
        el.click = () => downloads.push({ href: el.href, download: el.download });
      }
      return el;
    },
    addEventListener() {},
  };

  const blobStore = new Map();
  let blobCounter = 0;
  const MockURL = {
    createObjectURL(blob) {
      const u = `blob:mock/${++blobCounter}`;
      blobStore.set(u, blob);
      return u;
    },
    revokeObjectURL(u) { blobStore.delete(u); },
  };

  const win = {
    document: doc,
    location: { protocol: 'http:' },
    isSecureContext: secure,
    indexedDB: createMockIndexedDB(idbBacking),
    matchMedia: () => ({ matches: false, onchange: null }),
    ResizeObserver: class { observe() {} },
    URL: MockURL,
    Blob,
    File,
    TextEncoder,
    Uint8Array,
    crypto: globalThis.crypto,
    console,
    setTimeout,
    clearTimeout,
    queueMicrotask,
    fetch: async (url, opts = {}) => {
      const target = url.startsWith('http') ? url : baseUrl + url;
      const headers = { ...(opts.headers || {}), Cookie: cookie, Connection: 'close' };
      return globalThis.fetch(target, { ...opts, headers });
    },
    manuscriptEditor: () => ({ close() {}, paragraph: (r) => `<p>${r.text}</p>`, read: (x) => x }),
    beginTransfer: () => {},
    transferActions: {},
    bindingActions: {},
    transfer: null,
    binding: null,
    endBinding: () => {},
    endTransfer: () => {},
  };
  if (hasPicker) {
    win.showDirectoryPicker = pickerImpl;
  }
  win.window = win;
  win.self = win;

  const appCode = fs.readFileSync(path.join(__dirname, '..', 'web/static/app.js'), 'utf8');
  const ctx = vm.createContext(win);
  vm.runInContext(appCode, ctx, { filename: 'app.js' });
  vm.runInContext(`
    globalThis.__exportTest = {
      exportFolderStore,
      configure,
      runExportFolderSetting,
      api,
      open,
      home,
      download,
      review,
      exportShelf,
      writeBatch,
      getShelfBatch() { return shelfBatch; },
      get shelfSelection() { return shelfSelection; },
      set shelfSelection(v) { shelfSelection = v; },
    };
  `, ctx);
  // Trigger element click helper inside modal for dynamic buttons created via innerHTML
  function clickModalButton(id) {
    const html = elements.get('dialogbody').innerHTML;
    assert.ok(html.includes(`id="${id}"`), `Expected button #${id} in dialogbody`);
    return elements.get(id).click();
  }
  return { win, ctx, api: ctx.__exportTest, doc, elements, downloads, blobStore, clickModalButton };
}

async function runTests() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'studio-web-export-'));
  const exportDir = fs.mkdtempSync(path.join(os.tmpdir(), 'studio-web-target-'));
  const altDir = fs.mkdtempSync(path.join(os.tmpdir(), 'studio-web-alt-'));
  const server = spawn(
    'python3',
    ['app.py', '--no-browser', '--listen', '127.0.0.1', '--port', '0', '--data-dir', root],
    { cwd: path.join(__dirname, '..'), stdio: 'ignore' },
  );

  try {
    const runtime = path.join(root, 'runtime.json');
    for (let i = 0; i < 100 && !fs.existsSync(runtime); i++) await delay(100);
    assert.ok(fs.existsSync(runtime), 'runtime.json was not created');
    const { url: baseUrl, key } = JSON.parse(fs.readFileSync(runtime, 'utf8'));

    const loginResp = await globalThis.fetch(`${baseUrl}/?key=${key}`, { redirect: 'manual' });
    assert.equal(loginResp.status, 303);
    const setCookie = loginResp.headers.get('set-cookie');
    assert.ok(setCookie, 'Expected session cookie');
    const cookie = setCookie.split(';')[0];

    // 1. Verify restricted browser / non-secure context fallback
    {
      const idb = new Map();
      const env = loadAppContext({ baseUrl, cookie, idbBacking: idb, hasPicker: false, secure: true });
      await delay(50);
      const st = await env.api.exportFolderStore.status();
      assert.equal(st.state, 'unsupported');
      assert.match(st.detail, /不支持 File System Access/);
      await env.api.configure();
      assert.equal(env.elements.get('exportFolderBadge').textContent, '浏览器受限');
      assert.match(env.elements.get('exportFolderBox').innerHTML, /浏览器默认下载/);

      const insecureEnv = loadAppContext({ baseUrl, cookie, idbBacking: idb, hasPicker: false, secure: false });
      await delay(50);
      const insecureSt = await insecureEnv.api.exportFolderStore.status();
      assert.equal(insecureSt.state, 'unsupported');
      assert.match(insecureSt.detail, /安全上下文/);

      // Create & confirm a book, verify export falls back cleanly to saveBlob
      const imported = await env.api.api('/import?name=' + encodeURIComponent('降级测试.txt'),
        new File(['第一章 起始\n这是正文。'], '降级测试.txt'));
      await env.api.open(imported);
      await env.api.download('export');
      assert.equal(env.downloads.length, 1);
      assert.equal(env.downloads[0].download, '降级测试.epub');
      const blob = env.blobStore.get(env.downloads[0].href);
      const buf = Buffer.from(await blob.arrayBuffer());
      assert.equal(buf.slice(0, 2).toString(), 'PK');
    }

    // 2. Verify File System Access API flow: choose, cancel-preserves, restart-reauth,
    //    single export + collision protection, batch export + partial failure, missing folder recovery, clear.
    const idbBacking = new Map();
    const primaryHandle = new MockDirectoryHandle(exportDir);
    let pickerBehavior = async () => primaryHandle;
    let env = loadAppContext({
      baseUrl,
      cookie,
      idbBacking,
      pickerImpl: (...args) => pickerBehavior(...args),
    });
    await delay(50);

    // Unset initially
    assert.equal((await env.api.exportFolderStore.status()).state, 'unset');
    await env.api.configure();
    assert.equal(env.elements.get('exportFolderBadge').textContent, '未设置');

    // Choose valid directory
    await env.api.runExportFolderSetting('choose');
    assert.equal(env.elements.get('exportFolderBadge').textContent, '已授权');
    assert.match(env.elements.get('exportFolderBox').innerHTML, new RegExp(path.basename(exportDir)));

    // Cancel picker (AbortError) keeps existing setting intact
    pickerBehavior = async () => {
      const err = new Error('User cancelled');
      err.name = 'AbortError';
      throw err;
    };
    await env.api.runExportFolderSetting('choose');
    assert.equal((await env.api.exportFolderStore.status()).state, 'valid');
    assert.match(env.elements.get('settingsStatus').textContent, /已取消选择，原默认导出设置保持不变/);

    // Deny permission on new directory keeps existing setting intact
    pickerBehavior = async () => new MockDirectoryHandle(altDir, { permission: 'prompt', promptResult: 'denied' });
    await env.api.runExportFolderSetting('choose');
    assert.equal((await env.api.exportFolderStore.status()).path, path.basename(exportDir));
    assert.match(env.elements.get('settingsStatus').textContent, /未授予读写权限，原默认导出设置保持不变/);

    // Simulate browser restart: new VM context, same IndexedDB, handle reverts to 'prompt'
    primaryHandle.permission = 'prompt';
    primaryHandle.promptResult = 'granted';
    env = loadAppContext({
      baseUrl,
      cookie,
      idbBacking,
      pickerImpl: (...args) => pickerBehavior(...args),
    });
    await delay(50);
    const afterRestart = await env.api.exportFolderStore.status();
    assert.equal(afterRestart.state, 'needs_permission');
    assert.equal(afterRestart.path, path.basename(exportDir));

    // Re-authorize in Settings
    await env.api.configure();
    assert.equal(env.elements.get('exportFolderBadge').textContent, '需重新授权');
    await env.api.runExportFolderSetting('reauth');
    assert.equal(env.elements.get('exportFolderBadge').textContent, '已授权');

    // Single-book export (EPUB & TXT) directly to authorized directory + collision protection
    const bookA = await env.api.api('/import?name=' + encodeURIComponent('春风集.txt'),
      new File(['第一章 序\n这是第一本书的正文内容。'], '春风集.txt'));
    await env.api.open(bookA);
    await env.api.download('export');
    await env.api.download('export'); // Duplicate filename must not overwrite!
    await env.api.download('txt');
    assert.equal(env.downloads.length, 0, 'Should write directly to directory instead of browser download');
    const firstEpub = path.join(exportDir, '春风集.epub');
    const secondEpub = path.join(exportDir, '春风集 (2).epub');
    const firstTxt = path.join(exportDir, '春风集.txt');
    assert.ok(fs.existsSync(firstEpub));
    assert.ok(fs.existsSync(secondEpub));
    assert.ok(fs.existsSync(firstTxt));
    assert.equal(fs.readFileSync(firstEpub).slice(0, 2).toString(), 'PK');
    assert.match(fs.readFileSync(firstTxt, 'utf8'), /第一本书的正文内容/);

    // Batch shelf export directly into authorized directory without any confirmation gate
    await env.api.home();
    const bookB = await env.api.api('/import?name=' + encodeURIComponent('春风集.txt'),
      new File(['第一章 再版\n这是第二本书的正文内容。'], '春风集.txt'));
    const unconfirmed = await env.api.api('/import?name=' + encodeURIComponent('未确认.txt'),
      new File(['第一章 草稿\n无需核对直接导出。'], '未确认.txt'));
    const edited = await env.api.api(`/projects/${unconfirmed.id}/edit`, {
      revision: unconfirmed.revision,
      operations: [{ op: 'metadata', values: { author: '作者乙' } }],
    });
    await env.api.api(`/projects/${unconfirmed.id}/undo`, { revision: edited.revision });
    await env.api.home();
    env.api.shelfSelection = new Set([bookA.id, bookB.id, unconfirmed.id]);
    await env.api.exportShelf();
    assert.ok(fs.existsSync(path.join(exportDir, '春风集 (3).epub')));
    assert.ok(fs.existsSync(path.join(exportDir, '春风集 (4).epub')));
    assert.ok(fs.existsSync(path.join(exportDir, '未确认.epub')));
    assert.equal(env.elements.get('caption').textContent, '批量导出完成');
    assert.match(env.elements.get('dialogbody').innerHTML, /已保存 3 本 EPUB/);

    // Partial failure with an empty book writes valid items and retries only the failed item
    const emptyBook = await env.api.api('/projects', { title: '空书测试' });
    await env.api.home();
    env.api.shelfSelection = new Set([bookA.id, emptyBook.id]);
    await env.api.exportShelf();
    assert.ok(fs.existsSync(path.join(exportDir, '春风集 (5).epub')));
    assert.equal(env.elements.get('caption').textContent, '部分导出成功');
    assert.match(env.elements.get('dialogbody').innerHTML, /已保存 1 本 EPUB/);
    assert.match(env.elements.get('dialogbody').innerHTML, /可重试 1 本/);
    const latestEmpty = await env.api.api('/projects/' + emptyBook.id);
    await env.api.api(`/projects/${emptyBook.id}/upload?mode=source&name=${encodeURIComponent('补章.txt')}&revision=${latestEmpty.revision}`,
      new File(['第一章 补章\n现在可以导出。'], '补章.txt'));
    await env.api.writeBatch();
    assert.ok(fs.existsSync(path.join(exportDir, '空书测试.epub')));
    assert.equal(env.elements.get('caption').textContent, '批量导出完成');
    assert.match(env.elements.get('dialogbody').innerHTML, /已保存 2 本 EPUB/);

    // Editor review() opens direct export dialog with optional report
    await env.api.open(await env.api.api('/projects/' + bookA.id));
    await env.api.review();
    assert.equal(env.elements.get('caption').textContent, '导出');
    assert.match(env.elements.get('dialogbody').innerHTML, /检查报告（可选参考）/);
    assert.doesNotMatch(env.elements.get('dialogbody').innerHTML, /确认并导出/);

    // Missing directory during export triggers recovery modal and supports one-time fallback download
    primaryHandle.deleted = true;
    await env.api.open(await env.api.api('/projects/' + bookA.id));
    const dlPromise = env.api.download('export');
    await delay(20);
    assert.equal(env.elements.get('caption').textContent, '默认导出文件夹不可用');
    env.clickModalButton('webFolderFallback');
    await dlPromise;
    assert.equal(env.downloads.length, 1);
    assert.equal(env.downloads[0].download, '春风集.epub');
    // Original saved handle in IDB was NOT wiped by one-time fallback
    assert.equal((await env.api.exportFolderStore.status()).state, 'missing');

    // Missing directory during batch export supports cancel (preserving shelfBatch) and ZIP fallback
    await env.api.home();
    env.api.shelfSelection = new Set([bookA.id]);
    const batchCancelPromise = env.api.exportShelf();
    await delay(20);
    assert.equal(env.elements.get('caption').textContent, '默认导出文件夹不可用');
    env.clickModalButton('webFolderCancel');
    await batchCancelPromise;
    assert.ok(env.api.getShelfBatch(), 'shelfBatch should be preserved when cancelling folder prompt');
    assert.match(env.elements.get('dialogbody').innerHTML, /已取消写入默认导出文件夹/);

    const batchFallbackPromise = env.api.writeBatch();
    await delay(20);
    assert.equal(env.elements.get('caption').textContent, '默认导出文件夹不可用');
    env.clickModalButton('webFolderFallback');
    await batchFallbackPromise;
    assert.equal(env.downloads.at(-1).download, '书架批量导出.zip');
    assert.equal((await env.api.exportFolderStore.status()).state, 'missing');

    // Clear removes handle and restores normal browser/ZIP download
    await env.api.configure();
    await env.api.runExportFolderSetting('clear');
    assert.equal((await env.api.exportFolderStore.status()).state, 'unset');
    await env.api.home();
    env.api.shelfSelection = new Set([bookA.id]);
    await env.api.exportShelf();
    assert.equal(env.downloads.at(-1).download, '书架批量导出.zip');

    console.log('Web default export folder settings, IDB persistence, FS Access & fallbacks passed.');
  } finally {
    if (server.exitCode === null && server.kill()) await once(server, 'exit');
    fs.rmSync(root, { recursive: true, force: true });
    fs.rmSync(exportDir, { recursive: true, force: true });
    fs.rmSync(altDir, { recursive: true, force: true });
  }
}

runTests().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
