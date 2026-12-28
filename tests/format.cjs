// Optional headless regression. Run with node tests/format.cjs [webkit].
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { setTimeout: delay } = require('node:timers/promises');
const playwright = require('playwright');

async function test(page) {
  const text = '第一章 海岸\n潮水退去，海岸露出一串足迹。\n灯塔亮起时，远帆正穿过薄雾。\n雁群飞向北方。\n第二章 空山\n松间明月。';
  const chooser = page.waitForEvent('filechooser');
  await page.locator('#drop').click();
  await (await chooser).setFiles({name: '海岸.txt', mimeType: 'text/plain', buffer: Buffer.from(text)});
  const rows = page.locator('#page p');
  await rows.first().waitFor();
  await page.waitForFunction(() => !actionBusy);
  const menu = page.locator('#formatMenu');
  const item = name => menu.locator('[data-command="' + name + '"]');
  const read = () => page.evaluate(() => chapter.rows.map(row => row.runs || []));
  const idle = () => page.waitForFunction(() => !actionBusy);
  const key = async key => { await page.keyboard.press(key); await idle(); };
  const click = async name => { await item(name).click(); await idle(); };
  const point = (index, offset) => rows.nth(index).evaluate((p, n) => {
    const walker = document.createTreeWalker(p, NodeFilter.SHOW_TEXT);
    let part = walker.nextNode();
    while (part.length < n || (part.length === n && part.data.endsWith('\n'))) {
      n -= part.length;
      part = walker.nextNode();
    }
    const range = new Range();
    range.setStart(part, n);
    range.collapse(true);
    const rect = range.getBoundingClientRect();
    return [rect.x, rect.y + rect.height / 2];
  }, offset);
  async function drag(i, start, j, end) {
    await page.mouse.move(...await point(i, start));
    await page.mouse.down();
    await page.mouse.move(...await point(j, end), {steps: 15});
    await page.mouse.up();
  }
  const right = async (i, offset) => page.mouse.click(...await point(i, offset), {button: 'right'});
  await right(0, 1);
  assert.equal(await menu.isVisible(), false);
  await drag(0, 5, 1, 5);
  const highlighted = () => page.waitForFunction(() => CSS.highlights.get('manuscript')?.size === 2);
  await highlighted();
  await right(1, 2);
  await menu.waitFor();
  assert.equal(await item('cut').isDisabled(), true);
  await key('Escape');
  assert.equal(await menu.isVisible(), false);
  await highlighted();
  const copied = await page.evaluate(() => {
    const clipboardData = new DataTransfer();
    document.activeElement.dispatchEvent(new ClipboardEvent('copy', {clipboardData, bubbles:true, cancelable:true}));
    return clipboardData.getData('text/plain');
  });
  assert.equal(copied, '海岸露出一串足迹。\n灯塔亮起时');
  await key('Shift+F10');
  await menu.waitFor();
  await key('Enter');
  const bold = [[], [[5, 14, ['bold']]], [[0, 5, ['bold']]], []];
  assert.deepEqual(await read(), bold);
  await key('Control+z');
  assert.deepEqual(await read(), [[], [], [], []]);
  await key('Control+Shift+z');
  assert.deepEqual(await read(), bold);
  await drag(1, 8, 0, 3);
  await right(0, 7);
  assert.equal(await item('bold').getAttribute('aria-checked'), 'mixed');
  await click('center');
  assert.deepEqual(await rows.evaluateAll(nodes => nodes.map(p => p.dataset.align)), ['center', 'center', 'default']);
  await key('Control+i');
  await key('Control+u');
  await key('Control+Shift+x');
  assert.deepEqual((await read())[1][1], [5, 14, ['bold', 'italic', 'underline', 'strike']]);
  await right(1, 2);
  await click('clear');
  assert.deepEqual(await read(), [[], [], [], []]);
  await page.mouse.click(...await point(1, 3));
  assert.equal(await page.evaluate(() => getSelection().isCollapsed), true);
  await page.waitForFunction(() => !CSS.highlights.has('manuscript'));
  await drag(0, 1, 0, 4);
  await right(2, 2);
  assert.equal(await menu.isVisible(), false);
  await drag(0, 1, 0, 4);
  await rows.first().dispatchEvent('compositionstart', {data:'水'});
  await key('Control+b');
  assert.deepEqual(await read(), [[], [], [], []]);
  await rows.first().dispatchEvent('compositionend', {data:'水'});
  await drag(0, 1, 0, 4);
  await key('Control+b');
  assert.deepEqual((await read())[1], [[1, 4, ['bold']]]);
  await page.mouse.click(...await point(0, 2));
  await page.keyboard.insertText('清');
  await key('Control+s');
  assert.equal(await rows.first().textContent(), '潮水清退去，海岸露出一串足迹。');
  assert.deepEqual((await read())[1], [[1, 5, ['bold']]]);
  await page.mouse.click(...await point(0, 5));
  await key('Enter');
  await page.keyboard.insertText('回望');
  await drag(0, 6, 0, 8);
  await key('Control+u');
  assert.equal(await rows.first().textContent(), '潮水清退去');
  assert.equal(await rows.nth(1).textContent(), '回望，海岸露出一串足迹。');
  assert.equal(await rows.nth(1).locator('[data-marks~="underline"]').textContent(), '回望');
  await page.mouse.click(...await point(0, 5));
  await key('Enter');
  await key('Control+s');
  assert.equal(await rows.nth(1).textContent(), '');
  assert.deepEqual((await read())[1], [[1, 5, ['bold']]]);
  await page.setViewportSize({width:390, height:600});
  await page.waitForFunction(() => document.querySelector('#left').hidden);
  await drag(0, 1, 0, 4);
  await right(0, 2);
  await menu.waitFor();
  const box = await menu.boundingBox();
  assert.ok(box.x >= 0 && box.y >= 0 && box.x + box.width <= 390 && box.y + box.height <= 600);
  await click('chapterStyle');
  assert.equal(await page.locator('#styleScope').inputValue(), 'chapter');
}

async function main() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'studio-format-'));
  const server = spawn('python3', ['app.py', '--no-browser', '--listen', '127.0.0.1', '--port', '0', '--data-dir', root],
    {cwd:path.join(__dirname, '..'), stdio:'ignore'});
  let browser;
  try {
    browser = await playwright[process.argv[2] || 'chromium'].launch({headless:true});
    const runtime = path.join(root, 'runtime.json');
    for (let i = 0; i < 100 && !fs.existsSync(runtime); i++) await delay(100);
    const {url, key} = JSON.parse(fs.readFileSync(runtime));
    const page = await browser.newPage();
    page.setDefaultTimeout(5000);
    await page.goto(url + '/?key=' + key);
    await test(page);
    console.log('Selection, history, scope, text input, composition and narrow menu passed.');
  } finally {
    if (server.exitCode === null && server.kill()) await once(server, 'exit');
    if (browser) await browser.close();
    fs.rmSync(root, {recursive:true, force:true});
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
