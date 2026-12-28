// Headless shelf regression with an isolated Web library and synthetic books.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { setTimeout: delay } = require('node:timers/promises');
const { chromium } = require('playwright');

async function test(page) {
  const action = name => page.locator('[data-do="' + name + '"]:visible').first();
  const click = name => action(name).click();
  const status = text => page.locator('#modal').filter({ hasText: text }).waitFor();
  await page.evaluate(async () => {
    for (const title of ['甲', '乙', '丙']) {
      const file = new File(['第一章 开头\n' + title + '的正文。'], title + '.txt');
      await api('/import?name=' + encodeURIComponent(file.name), file);
    }
    await home();
  });
  const writes = [];
  const confirms = [];
  page.on('request', request => {
    if (request.url().endsWith('/export-batch')) writes.push(request.postDataJSON().ids);
    if (request.url().endsWith('/confirm')) confirms.push(request.url());
  });
  await page.locator('#selectBooks').click();
  await click('shelfSelectAll');
  await click('shelfExport');
  await status('批量导出完成');
  await status('已生成 3 本 EPUB');
  assert.equal(writes.length, 1);
  assert.equal(writes[0].length, 3);
  assert.equal(confirms.length, 0);
  await page.keyboard.press('Escape');

  // Edit + undo + empty book partial failure: valid books export immediately, only failed item retries.
  const emptyId = await page.evaluate(async () => {
    const targets = books.slice(0, 2);
    const saved = await api('/projects/' + targets[0].id + '/edit', {
      revision: targets[0].revision, operations: [{op: 'metadata', values: {author: '修订'}}],
    });
    await api('/projects/' + targets[0].id + '/undo', {revision: saved.revision});
    await api('/projects/' + targets[1].id + '/edit', {
      revision: targets[1].revision, operations: [{op: 'metadata', values: {author: '新版'}}],
    });
    const empty = await api('/projects', {title: '空书'});
    await home();
    return empty.id;
  });
  await page.locator('#selectBooks').click();
  await click('shelfSelectAll');
  await click('shelfExport');
  await status('部分导出成功');
  await status('已生成 3 本 EPUB');
  await status('可重试 1 本');
  assert.equal(writes.length, 2);
  assert.equal(writes[1].length, 4);

  // Fix the empty book and retry only the unfinished item from the modal.
  await page.evaluate(async id => {
    const file = new File(['第一章 补充\n终于有正文。'], '补充.txt');
    const latest = await api('/projects/' + id);
    await api('/projects/' + id + '/upload?mode=source&name=' + encodeURIComponent(file.name) + '&revision=' + latest.revision, file);
  }, emptyId);
  await click('batchWrite');
  await status('批量导出完成');
  await status('已生成 4 本 EPUB');
  assert.deepEqual(writes[2], [emptyId]);
  await page.keyboard.press('Escape');

  // Editor single-book export works directly without confirmation and keeps optional report expandable.
  await page.evaluate(async () => {
    await open(await api('/projects/' + books[0].id));
  });
  await click('review');
  await action('epub').waitFor();
  await page.locator('#exportCheck > details > summary').waitFor();
  const [download] = await Promise.all([page.waitForEvent('download'), click('epub')]);
  assert.ok(download.suggestedFilename().endsWith('.epub'));
  const savedPath = await download.path();
  assert.ok(fs.readFileSync(savedPath).subarray(0, 2).toString() === 'PK');
  assert.equal(confirms.length, 0);
}

async function main() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'studio-export-'));
  const server = spawn('python3', ['app.py', '--no-browser', '--listen', '127.0.0.1', '--port', '0', '--data-dir', root],
    { cwd: process.argv[2] || path.join(__dirname, '..'), stdio: 'ignore' });
  let browser;
  try {
    browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH });
    const runtime = path.join(root, 'runtime.json');
    for (let i = 0; i < 100 && !fs.existsSync(runtime); i++) await delay(100);
    const { url, key } = JSON.parse(fs.readFileSync(runtime));
    const page = await browser.newPage();
    page.setDefaultTimeout(6000);
    await page.goto(url + '/?key=' + key);
    await page.waitForSelector('#libraryTitle');
    await test(page);
    console.log('Shelf direct export, partial failure retry and editor export passed.');
  } finally {
    if (server.exitCode === null && server.kill()) await once(server, 'exit');
    if (browser) await browser.close();
    fs.rmSync(root, { recursive: true, force: true });
  }
}
main().catch(error => { console.error(error.message); process.exitCode = 1; });
