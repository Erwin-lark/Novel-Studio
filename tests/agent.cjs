// Run with Playwright Chromium. The web app and its test gateway use disposable loopback ports.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { createServer } = require('node:http');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { setTimeout: delay } = require('node:timers/promises');
const { chromium } = require('playwright');

async function test(page, endpoint, calls) {
  const click = name => page.locator('[data-do="' + name + '"]:visible').first().click();
  const status = page.locator('#settingsStatus');
  const warning = page.locator('#warning');
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await click('settings');
  await page.fill('#endpoint', endpoint);
  await page.fill('#secret', 'test-placeholder');
  await page.fill('#modelName', 'reject');
  await click('test');
  await warning.waitFor();
  assert.match(await warning.innerText(), /设置已保存.*测试失败.*401/);
  assert.equal(await page.inputValue('#secret'), '');
  await page.fill('#modelName', 'sample');
  await click('test');
  await status.filter({ hasText: '连接成功' }).waitFor();
  assert.ok(await page.locator('#modal').isVisible());
  assert.deepEqual(calls.map(c => c.path), ['/v1/chat/completions', '/v1/chat/completions']);
  for (const call of calls) {
    assert.ok(call.hasPlaceholder);
    assert.deepEqual(call.messages, [{ role: 'user', content: 'Reply only OK.' }]);
  }
  await page.fill('#endpoint', 'http://example.test/v1');
  assert.ok(await status.isHidden());
  await click('test');
  await warning.waitFor();
  assert.match(await warning.innerText(), /保存失败.*回环/);
  assert.equal(calls.length, 2);
  await page.keyboard.press('Escape');
  await page.evaluate(async () => {
    const file = new File(['第一章 岸边\n晴天。\n第二章 小岛\n雨天。'], 'sample.txt');
    await open(await api('/import?name=sample.txt', file));
  });
  await click('agent');
  await page.locator('#page [contenteditable]').last().fill('待保存。');
  await page.fill('#message', '章名是什么？');
  await click('settings');
  assert.equal(await page.inputValue('#modelName'), 'sample');
  await click('test');
  await status.filter({ hasText: '连接成功' }).waitFor();
  await click('dismiss');
  assert.deepEqual(await page.evaluate(() => [dirty, mode, document.activeElement.id]), [true, 'agent', 'message']);
  assert.equal(await page.inputValue('#message'), '章名是什么？');
  assert.equal(await page.locator('#page [contenteditable]').last().innerText(), '待保存。');
  await page.press('#message', 'Enter');
  await page.locator('.reply').waitFor();
  assert.equal(await page.innerText('.reply'), '<b>岸边</b>');
  assert.equal(await page.locator('.reply b').count(), 0);
  await page.fill('#message', '再说一次');
  await page.press('#message', 'Enter');
  await page.locator('.reply').nth(1).waitFor();
  assert.deepEqual(calls.at(-1).messages.map(m => m.role), ['system', 'user', 'assistant', 'user']);
  await click('newChat');
  await page.fill('#message', '新问题');
  await page.press('#message', 'Enter');
  await page.locator('.reply').waitFor();
  assert.deepEqual(calls.at(-1).messages.map(m => m.role), ['system', 'user']);
  await click('next');
  await page.locator('.reply').waitFor({ state: 'hidden' });
  assert.deepEqual(errors, []);
}

async function main() {
  const calls = [];
  const gateway = createServer(async (request, response) => {
    const chunks = [];
    for await (const chunk of request) chunks.push(chunk);
    const { messages, model } = JSON.parse(Buffer.concat(chunks));
    const hasPlaceholder = request.headers.authorization === 'Bearer test-placeholder';
    calls.push({ path: request.url, hasPlaceholder, messages });
    const content = messages.length === 1 ? 'OK' : JSON.stringify({ reply: '<b>岸边</b>' });
    response.writeHead(model === 'reject' ? 401 : 200);
    response.end(JSON.stringify({ choices: [{ message: { content } }] }));
  });
  gateway.listen(0, '127.0.0.1');
  await once(gateway, 'listening');
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'studio-agent-'));
  const server = spawn('python3', ['app.py', '--no-browser', '--listen', '127.0.0.1', '--port', '0', '--data-dir', root],
    { cwd: path.join(__dirname, '..'), stdio: 'ignore' });
  let browser;
  try {
    browser = await chromium.launch({ headless: true });
    const runtime = path.join(root, 'runtime.json');
    for (let i = 0; i < 100 && !fs.existsSync(runtime); i++) await delay(100);
    const { url, key } = JSON.parse(fs.readFileSync(runtime));
    const page = await browser.newPage();
    page.setDefaultTimeout(6000);
    await page.goto(url + '/?key=' + key);
    await test(page, 'http://127.0.0.1:' + gateway.address().port + '/v1', calls);
    console.log('Agent settings, retry, drafts, follow-ups and reset passed.');
  } finally {
    if (browser) await browser.close();
    if (server.exitCode === null && server.kill()) await once(server, 'exit');
    gateway.close();
    fs.rmSync(root, { recursive: true, force: true });
  }
}
main().catch(error => { console.error(error.message); process.exitCode = 1; });
