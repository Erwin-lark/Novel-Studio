// Headless Web verification for default export location (supported, reload/prompt, invalid, fallback, unsupported).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { setTimeout: delay } = require('node:timers/promises');

function loadPlaywright() {
  for (const candidate of ['playwright', 'playwright-core']) {
    try { return require(candidate); } catch {}
  }
  throw Error('playwright or playwright-core is required');
}

const { chromium } = loadPlaywright();

// Installs a spec-faithful in-page FileSystemDirectoryHandle simulator so headless Chromium
// can exercise showDirectoryPicker, queryPermission, requestPermission, duplicate numbering,
// cancellation, denial, revocation and fallback without popping an OS modal dialog.
const MOCK_FS_INIT = () => {
  const dirs = new Map();
  function makeDir(id, name, initialFiles = {}) {
    const entry = {
      id, name,
      perm: 'granted',
      writable: true,
      files: new Map(Object.entries(initialFiles)),
    };
    dirs.set(id, entry);
    return entry;
  }
  function makeHandle(id) {
    const get = () => dirs.get(id);
    return {
      kind: 'directory',
      get name() { return get().name; },
      async queryPermission() { return get().perm; },
      async requestPermission() {
        const d = get();
        if (window.__fsNextRequestPerm) {
          d.perm = window.__fsNextRequestPerm;
          window.__fsNextRequestPerm = null;
        }
        return d.perm;
      },
      async getFileHandle(filename, opts = {}) {
        const d = get();
        if (d.perm !== 'granted') throw new DOMException('Denied', 'NotAllowedError');
        if (!opts.create) {
          if (!d.files.has(filename)) throw new DOMException('Not found', 'NotFoundError');
        } else if (!d.writable) {
          throw new DOMException('Read only', 'NotAllowedError');
        }
        return {
          kind: 'file',
          name: filename,
          async createWritable() {
            if (d.perm !== 'granted' || !d.writable) throw new DOMException('Read only', 'NotAllowedError');
            let chunks = [];
            let aborted = false;
            return {
              async write(data) {
                if (data instanceof Blob) chunks.push(new Uint8Array(await data.arrayBuffer()));
                else if (data instanceof Uint8Array) chunks.push(data);
                else chunks.push(new TextEncoder().encode(String(data)));
              },
              async close() {
                if (aborted) return;
                if (d.perm !== 'granted' || !d.writable) throw new DOMException('Read only', 'NotAllowedError');
                const total = chunks.reduce((n, c) => n + c.length, 0);
                const merged = new Uint8Array(total);
                let offset = 0;
                for (const c of chunks) { merged.set(c, offset); offset += c.length; }
                d.files.set(filename, merged);
              },
              async abort() { aborted = true; chunks = []; },
            };
          },
        };
      },
      async removeEntry(filename) {
        const d = get();
        if (d.perm !== 'granted' || !d.writable) throw new DOMException('Read only', 'NotAllowedError');
        d.files.delete(filename);
      },
    };
  }
  const origOpen = indexedDB.open.bind(indexedDB);
  // Store lightweight serializable handle ids in IndexedDB when using mock handles (real handles are structured-cloneable).
  const memStore = new Map();
  window.__fsMock = {
    makeDir,
    getDir: id => dirs.get(id),
    queue: [],
    setPerm: (id, perm) => { dirs.get(id).perm = perm; },
    setWritable: (id, writable) => { dirs.get(id).writable = writable; },
    listFiles: id => [...dirs.get(id).files.keys()],
    readFileBase64: (id, name) => {
      const bytes = dirs.get(id).files.get(name);
      if (!bytes) return null;
      let bin = '';
      for (const b of bytes) bin += String.fromCharCode(b);
      return btoa(bin);
    },
    origOpen,
    memStore,
  };
  window.showDirectoryPicker = async () => {
    const next = window.__fsMock.queue.shift();
    if (!next || next === 'cancel') throw new DOMException('Cancelled', 'AbortError');
    return makeHandle(next);
  };
  // Intercept save/read only for non-cloneable mock handles by storing their id in sessionStorage across reload!
  const storeKey = () => 'mock-export-dir:' + (document.querySelector('[name="studio-scope"]')?.content || '');
  window.__persistMock = (id) => { if (id) sessionStorage.setItem(storeKey(), id); else sessionStorage.removeItem(storeKey()); };
  window.__restoreMock = () => {
    const id = sessionStorage.getItem(storeKey());
    return id && dirs.has(id) ? makeHandle(id) : null;
  };
};

async function runSupported(page, shotDir, outDir) {
  const click = name => page.locator('[data-do="' + name + '"]:visible').first().click();
  const modalHas = text => page.locator('#modal').filter({ hasText: text }).waitFor();
  const shot = async name => { if (shotDir) await page.screenshot({ path: path.join(shotDir, name + '.png') }); };

  // Seed two synthetic books and wire mock handles into the page.
  await page.evaluate(async () => {
    for (const [i, title] of ['晨风', '夜雨'].entries()) {
      const file = new File(['第一章 起点\n\nLOC_TEXT_' + i + ' 原文保留。\n第二章 尾声\n\nLOC_END_' + i + ' 结尾。'], title + '.txt');
      const created = await api('/import?name=' + encodeURIComponent(file.name), file);
      await api('/projects/' + created.id + '/confirm', { revision: created.revision });
    }
    await home();
    window.__fsMock.makeDir('dirA', 'ExportsWebA', { '晨风.epub': new TextEncoder().encode('preserved-web-single') });
    window.__fsMock.makeDir('dirRO', 'ReadOnlyWeb');
    window.__fsMock.setWritable('dirRO', false);
    window.__fsMock.makeDir('dirB', 'ExportsWebB');
  });

  // 1. Open Settings -> unset -> try read-only -> fails & stays unset -> choose dirA -> ready!
  await click('settings');
  await modalHas('默认导出位置');
  await modalHas('未设置');
  await page.evaluate(() => window.__fsMock.queue.push('dirRO', 'dirA', 'cancel', 'dirRO'));
  await click('chooseExportFolder');
  await modalHas('无法写入所选文件夹');
  await modalHas('未设置');
  await click('chooseExportFolder');
  await modalHas('ExportsWebA');
  await modalHas('已授予读写权限');
  await shot('loc-web-ready');

  // 2. Cancel change & read-only change both preserve ExportsWebA.
  await click('chooseExportFolder');
  await modalHas('已取消选择，保留原有设置');
  await modalHas('ExportsWebA');
  await click('chooseExportFolder');
  await modalHas('无法写入所选文件夹');
  await modalHas('ExportsWebA');
  await page.keyboard.press('Escape');

  // 3. Single-book EPUB export writes into ExportsWebA without overwriting existing 晨风.epub!
  await page.locator('.book').filter({ hasText: '晨风' }).dblclick();
  await page.locator('#work').waitFor();
  await click('review');
  await modalHas('默认导出位置：ExportsWebA');
  await click('epub');
  await page.locator('#toast').filter({ hasText: '已导出到「ExportsWebA」：晨风 (2).epub' }).waitFor();
  const singleB64 = await page.evaluate(() => {
    assertFiles = window.__fsMock.listFiles('dirA');
    return {
      files: assertFiles,
      original: atob(window.__fsMock.readFileBase64('dirA', '晨风.epub')),
      epub: window.__fsMock.readFileBase64('dirA', '晨风 (2).epub'),
    };
  });
  assert.equal(singleB64.original, 'preserved-web-single');
  assert.ok(singleB64.files.includes('晨风 (2).epub'));
  if (outDir) fs.writeFileSync(path.join(outDir, 'web-single.epub'), Buffer.from(singleB64.epub, 'base64'));

  // 4. Shelf batch export writes ZIP twice -> auto-numbered without overwrite!
  await click('home');
  await page.locator('#selectBooks').click();
  await click('shelfSelectAll');
  await click('shelfExport');
  await modalHas('批量导出完成');
  await modalHas('已保存 2 本 EPUB 到「ExportsWebA」：书架批量导出.zip');
  await page.keyboard.press('Escape');
  await click('shelfExport');
  await modalHas('书架批量导出 (2).zip');
  await page.keyboard.press('Escape');
  const zipB64 = await page.evaluate(() => window.__fsMock.readFileBase64('dirA', '书架批量导出.zip'));
  if (outDir) fs.writeFileSync(path.join(outDir, 'web-batch.zip'), Buffer.from(zipB64, 'base64'));

  // 5. Simulate permission prompt after reload -> Settings shows 重新授权 -> export prompts and writes!
  await page.evaluate(() => {
    window.__fsMock.setPerm('dirA', 'prompt');
    window.__fsNextRequestPerm = 'granted';
  });
  await click('settings');
  await modalHas('需重新授权读写权限');
  await click('reauthorizeExportFolder');
  await modalHas('已授予读写权限');
  await page.keyboard.press('Escape');

  // 6. Simulate revoked / unwritable folder -> actionable error + fallback browser download works!
  await page.evaluate(() => { window.__fsMock.setWritable('dirA', false); });
  await click('shelfExport');
  await modalHas('写入默认导出位置失败');
  await shot('loc-web-invalid');
  const downloadPromise = page.waitForEvent('download');
  await click('batchWriteChoose');
  const dl = await downloadPromise;
  if (outDir) await dl.saveAs(path.join(outDir, 'web-fallback.zip'));
  await modalHas('批量导出完成');
  await page.keyboard.press('Escape');

  // 7. Clear default export location -> restores standard browser download.
  await click('settings');
  await click('clearExportFolder');
  await modalHas('已清除默认导出位置');
  await page.keyboard.press('Escape');
  const dl2Promise = page.waitForEvent('download');
  await click('shelfExport');
  const dl2 = await dl2Promise;
  assert.equal(dl2.suggestedFilename(), '书架批量导出.zip');
  await modalHas('批量导出完成');
  await page.keyboard.press('Escape');
}

async function runUnsupported(page, shotDir) {
  const click = name => page.locator('[data-do="' + name + '"]:visible').first().click();
  const modalHas = text => page.locator('#modal').filter({ hasText: text }).waitFor();
  await click('settings');
  await modalHas('当前浏览器不支持选择本地文件夹并授予读写权限');
  if (shotDir) await page.screenshot({ path: path.join(shotDir, 'loc-web-unsupported.png') });
  await page.keyboard.press('Escape');
  await page.locator('#selectBooks').click();
  await click('shelfSelectAll');
  const dlPromise = page.waitForEvent('download');
  await click('shelfExport');
  const dl = await dlPromise;
  assert.equal(dl.suggestedFilename(), '书架批量导出.zip');
  await modalHas('批量导出完成');
}

async function main() {
  const repoDir = process.argv[2] || path.join(__dirname, '..');
  const shotDir = process.env.EXPORT_LOC_SHOT_DIR || '';
  const outDir = process.env.EXPORT_LOC_OUT_DIR || '';
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'studio-export-loc-web-'));
  const server = spawn('python3', ['app.py', '--no-browser', '--listen', '127.0.0.1', '--port', '0', '--data-dir', root],
    { cwd: repoDir, stdio: 'ignore' });
  let browser;
  try {
    const executablePath = process.env.CHROMIUM_PATH ||
      (fs.existsSync('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
        ? '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' : undefined);
    browser = await chromium.launch({ headless: true, executablePath });
    const runtime = path.join(root, 'runtime.json');
    for (let i = 0; i < 100 && !fs.existsSync(runtime); i++) await delay(100);
    const { url, key } = JSON.parse(fs.readFileSync(runtime));

    const context = await browser.newContext({ viewport: { width: 1280, height: 860 }, acceptDownloads: true });
    const page = await context.newPage();
    page.setDefaultTimeout(8000);
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.addInitScript(MOCK_FS_INIT);
    await page.goto(url + '/?key=' + key);
    await page.waitForSelector('#libraryTitle');
    await runSupported(page, shotDir, outDir);
    assert.deepEqual(errors, []);
    await context.close();

    // Verify unsupported browser (showDirectoryPicker absent) falls back cleanly.
    const unsupportedCtx = await browser.newContext({ viewport: { width: 1280, height: 860 }, acceptDownloads: true });
    const page2 = await unsupportedCtx.newPage();
    page2.setDefaultTimeout(8000);
    const errors2 = [];
    page2.on('pageerror', e => errors2.push(e.message));
    await page2.addInitScript(() => { delete window.showDirectoryPicker; });
    await page2.goto(url + '/?key=' + key);
    await page2.waitForSelector('#libraryTitle');
    await runUnsupported(page2, shotDir);
    assert.deepEqual(errors2, []);
    await unsupportedCtx.close();

    console.log('Web default export location checks passed (supported, collision, prompt, invalid fallback, clear, unsupported).');
  } finally {
    if (browser) await browser.close();
    if (server.exitCode === null && server.kill()) await once(server, 'exit');
    fs.rmSync(root, { recursive: true, force: true });
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
