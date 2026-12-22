// Optional browser regression test. Routes stay in memory, including the review API.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {chromium} = require('playwright-core');

const script = readFileSync(join(__dirname, 'review.js'), 'utf8');
const css = readFileSync(join(__dirname, 'review.css'), 'utf8');
const render = String.raw`
import json, review

def snapshot(body):
    source = '<div class="page">\n<h1>Review</h1>\n' + body + "\n</div>"
    page = '<head></head><body>' + source + '<div class="md-view"></div></body>'
    return review.annotate(page, source)

bodies = ["<p>Text</p>", "\n<p>Text</p>", "<p>Change</p>", "<p>Text</p>\n<p>Text</p>"]
print(json.dumps([snapshot(body) for body in bodies]))
`;
const documents = JSON.parse(execFileSync(process.env.PYTHON || 'python3', ['-B', '-c', render],
  {cwd: __dirname, encoding: 'utf8'}));

test('live reload preserves drafts and requires a unique source before saving', async t => {
  const browser = await chromium.launch({chromiumSandbox: true});
  t.after(() => browser.close());
  const context = await browser.newContext();
  context.setDefaultTimeout(6000);
  const posts = [], errors = [];
  let version = '0';
  await context.route('**/*', route => {
    const request = route.request();
    switch (new URL(request.url()).pathname) {
      case '/example.html':
        return route.fulfill({contentType: 'text/html', body: documents[version].replace('__REVIEW_REVISION__', version)});
      case '/__review.js': return route.fulfill({contentType: 'text/javascript', body: script});
      case '/__review.css': return route.fulfill({contentType: 'text/css', body: css});
      case '/__version': return route.fulfill({json: {version}});
      case '/__review':
        if (request.method() === 'POST') posts.push(request.postDataJSON());
        return route.fulfill({json: {connected: true, session: 'local', threads: [], queue: [], revision: '1'}});
      default: return route.abort();
    }
  });
  const open = async () => {
    const page = await context.newPage();
    page.on('pageerror', e => errors.push(e.message));
    await page.goto('http://127.0.0.1/example.html');
    return page;
  };
  let page = await open();
  const editor = () => page.locator('.rv-editor textarea');
  const change = async next => {
    version = next;
    await page.waitForFunction(v => document.querySelector('script[data-revision]')?.dataset.revision === v, next);
    assert.equal(await editor().inputValue(), 'A draft');
  };
  const select = async () => {
    await page.locator('.page p').first().evaluate(p => getSelection().selectAllChildren(p));
    await page.locator('.rv-bubble').click();
  };
  await select();
  await editor().fill('A draft');
  await editor().evaluate(input => input.setSelectionRange(2, 5));
  await change('1');
  assert.deepEqual(await editor().evaluate(input => [input === document.activeElement,
    input.selectionStart, input.selectionEnd]), [true, 2, 5]);
  assert.equal(await page.locator('.rv-editor .rv-changed').count(), 0);
  await page.close();
  page = await open();
  assert.equal(await editor().inputValue(), 'A draft');
  await change('3');
  await page.getByRole('button', {name: 'Reattach'}).waitFor();
  await change('2');
  await editor().press('Control+Enter');
  assert.deepEqual(posts, []);
  await page.getByRole('button', {name: 'Reattach'}).click();
  await select();
  await page.getByRole('button', {name: 'Save comment'}).click();
  await editor().waitFor({state: 'detached'});
  assert.deepEqual(posts.map(p => [p.action, p.line, p.quote, p.text]), [['comment', 3, 'Change', 'A draft']]);
  await page.reload();
  await page.locator('.rv-status').filter({hasText: 'Local review'}).waitFor({state: 'attached'});
  assert.equal(await editor().count(), 0);
  assert.deepEqual(errors, []);
});
