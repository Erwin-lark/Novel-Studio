// Optional headless regression for the shared Mac/Web dialog. No source site is contacted.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { setTimeout: delay } = require('node:timers/promises');
const { chromium } = require('playwright');

async function saveAndReopen(page) {
  const book = await page.evaluate(async () => {
    const file = new File(['第一章 开头\n起点。\n第二章 结尾\n终点。'], '同名书.txt');
    const item = await api('/import?name=sample.txt', file);
    await open(item);
    await go(item.tree[1].id);
    return item;
  });
  const edit = '**/api/projects/' + book.id + '/edit';
  const text = page.locator('#page [contenteditable]').last();
  await text.fill('待保存的结尾。');
  await page.route(edit, async route => {
    const result = await route.fetch();
    assert.equal(result.status(), 200);
    await route.abort(); // The engine committed the edit but the editor lost its reply.
  }, { times: 1 });
  await page.locator('#saved').click();
  await page.waitForSelector('#saveError');
  assert.equal(await text.innerText(), '待保存的结尾。');
  await page.evaluate(() => save());
  await page.evaluate(() => sessionStorage.clear());
  await page.reload();
  await page.waitForSelector('#libraryTitle');
  const loaded = await page.evaluate(async id => {
    await open(await api('/projects/' + id));
    return { current, revision: state.revision };
  }, book.id);
  assert.deepEqual(loaded, { current: book.tree[1].id, revision: book.revision + 1 });
  assert.equal(await text.innerText(), '待保存的结尾。');
  await page.evaluate(() => home());
  // v1.3.1 stores its position only in the current tab. Adopt it on first reopen.
  const restored = await page.evaluate(async () => {
    const file = new File(['第一章 旧书\n起点。\n第二章 来信\n信件。'], '同名书.txt');
    const legacy = await api('/import?name=sample.txt', file);
    bookmark(legacy.id, legacy.tree[1].id);
    await open(legacy);
    return { expected: legacy.tree[1].id, selected: current, saved: (await api('/projects/' + legacy.id)).bookmark };
  });
  assert.equal(restored.selected, restored.expected);
  assert.equal(restored.saved, restored.expected);
  await page.evaluate(() => home());
}

async function test(page) {
  const address = 'https://forum.example.test/thread?tid=17&author=甲&from=a%2Bb&x=2&x=1';
  const body = { title: '样本', chapters: [{ title: '第一章', id: 'f'.repeat(64) }] };
  const click = name => page.locator('[data-do="' + name + '"]:visible').first().click();
  const requests = [];
  let reads = 0;
  let finishCatalog;
  await page.route('**/api/catalog', async route => {
    assert.equal(route.request().postDataJSON().url, address);
    if (++reads === 1) return route.fulfill({ status: 400, json: { error: '目录暂时不可用' } });
    if (reads === 4) await new Promise(resolve => { finishCatalog = resolve; });
    await route.fulfill({ json: body });
  });
  let polls = 0;
  await page.route('**/api/projects/*/collection**', async route => {
    const request = route.request();
    if (request.method() === 'POST') {
      const data = request.postDataJSON();
      requests.push(data);
      if (requests.length === 1) return route.abort(); // Lost creation reply
      return route.fulfill({ json: { id: data.request_id } });
    }
    const url = new URL(request.url());
    assert.equal(url.searchParams.get('job'), requests[0].request_id);
    if (++polls === 1) return route.fulfill({ status: 503, json: { error: '读取中断' } });
    return route.fulfill({ json: {
      project_id: url.pathname.split('/').at(-2), id: requests[0].request_id, url: address,
      title: '样本', status: 'failed', error: '连接失败', chapters: [], reports: [],
    } });
  });

  await page.evaluate(async () => { await open(await api('/projects', {})); });
  await click('add');
  await page.fill('#extraURL', address);
  await page.keyboard.press('Escape');
  await click('add');
  assert.equal(await page.inputValue('#extraURL'), address);
  await click('extra');
  await page.waitForSelector('#extraURL');
  assert.equal(await page.textContent('#warning'), '目录暂时不可用');
  for (let attempt = 0; attempt < 2; attempt++) {
    assert.equal(await page.inputValue('#extraURL'), address);
    await click('extra');
    await page.locator('[data-do=collectPages]').evaluate(button => { button.click(); button.click(); });
    await page.waitForSelector(attempt ? '[data-do=job]' : '#extraURL');
  }
  assert.equal(requests.length, 2);
  assert.equal(requests[0].url, address);
  assert.deepEqual(requests[1], requests[0]);
  await click('job');
  await page.waitForSelector('[data-do=retry]');
  assert.equal(polls, 2);
  await page.locator('#dialogbody [data-do=web]').click();
  assert.equal(await page.inputValue('#extraURL'), address);
  const started = page.waitForRequest('**/api/catalog');
  await click('extra');
  await started;
  await page.keyboard.press('Escape');
  await page.evaluate(async () => { await open(await api('/projects', { title: '另一部书' })); });
  await click('add');
  const finished = page.waitForResponse('**/api/catalog');
  finishCatalog();
  await finished;
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  assert.equal(await page.inputValue('#extraURL'), '');
  assert.match(await page.innerText('#dialogbody'), /另一部书/);
  assert.equal(requests.length, 2);
}

async function main() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'studio-collection-'));
  const server = spawn('python3', ['app.py', '--no-browser', '--listen', '127.0.0.1', '--port', '0', '--data-dir', root],
    { cwd: process.argv[2] || path.join(__dirname, '..'), stdio: 'ignore' });
  let browser;
  try {
    browser = await chromium.launch({ headless: true });
    const runtime = path.join(root, 'runtime.json');
    for (let i = 0; i < 100 && !fs.existsSync(runtime); i++) await delay(100);
    const { url, key } = JSON.parse(fs.readFileSync(runtime));
    const page = await browser.newPage();
    page.setDefaultTimeout(6000);
    await page.goto(url + '/?key=' + key);
    await page.waitForSelector('#libraryTitle');
    await saveAndReopen(page);
    await test(page);
    console.log('Save retry, progress, append dialog, exact URL, polling and target isolation passed.');
  } finally {
    if (server.exitCode === null && server.kill()) await once(server, 'exit');
    if (browser) await browser.close();
    fs.rmSync(root, { recursive: true, force: true });
  }
}
main().catch(error => { console.error(error.message); process.exitCode = 1; });
