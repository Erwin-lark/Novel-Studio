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
  page.on('request', request => {
    if (request.url().endsWith('/export-batch')) writes.push(request.postDataJSON().ids);
  });
  await page.locator('#selectBooks').click();
  await click('shelfSelectAll');
  await click('shelfExport');
  await status('待核对 3 本');
  await click('batchReview');
  await action('batchConfirm').waitFor();
  await page.keyboard.press('Escape');
  await click('shelfExport');
  await status('待核对 3 本');
  await click('batchReview');
  for (let i = 0; i < 3; i++) await click('batchConfirm');
  await status('可导出 3 本');
  assert.equal(writes.length, 0);

  // Two changes after confirmation must lead back through both reports on retry.
  const changed = await page.evaluate(async () => {
    const targets = books.slice(0, 2);
    for (const book of targets) {
      await api('/projects/' + book.id + '/edit', {
        revision: book.revision, operations: [{op: 'metadata', values: {author: '修订'}}],
      });
    }
    return targets.map(book => book.id);
  });
  await click('batchWrite');
  await status('部分导出成功');
  await status('待核对 2 本');
  await click('batchReview');
  await click('batchConfirm');
  await click('batchConfirm');
  await click('batchWrite');
  await status('已生成 3 本 EPUB');
  assert.deepEqual(writes.map(ids => ids.length), [3, 2]);
  assert.deepEqual(writes[1], changed);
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
    console.log('Shelf review, cancellation and partial export retry passed.');
  } finally {
    if (server.exitCode === null && server.kill()) await once(server, 'exit');
    if (browser) await browser.close();
    fs.rmSync(root, { recursive: true, force: true });
  }
}
main().catch(error => { console.error(error.message); process.exitCode = 1; });
