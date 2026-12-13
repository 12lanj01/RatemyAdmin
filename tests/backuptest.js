// End-to-end check of claiming, the administrator's page and the owner's console, against the real page with a mock runtime.
const { chromium } = require('playwright');
const fs = require('fs');
const SP = '/tmp/claude-0/s/841901147165/scratchpad', SITE = '/home/claude/ratemyadmin/site';
const runtime = fs.readFileSync(SP + '/swarm/runtime2.js', 'utf8');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let store = {};
const log = (...a) => console.log(...a);
const fails = [];
const check = (ok, what) => { log(ok ? '  ok  ' : '  FAIL', what); if (!ok) fails.push(what); };

async function open(browser, uid, owner, hash, phone) {
  const ctx = await browser.newContext(phone ? { ...require('playwright').devices['iPhone 13'] } : { viewport: { width: 1280, height: 900 } });
  const page = await ctx.newPage();
  page.__errors = [];
  page.on('pageerror', (e) => page.__errors.push(e.message));
  page.on('console', (m) => { if (m.type() === 'error') page.__errors.push('console: ' + m.text()); });
  await page.route(/d3@7/, (r) => r.fulfill({ path: SP + '/node_modules/d3/dist/d3.min.js' }));
  await page.route(/topojson-client@/, (r) => r.fulfill({ path: SP + '/node_modules/topojson-client/dist/topojson-client.min.js' }));
  await page.route(/fonts\.(googleapis|gstatic)/, (r) => r.abort());
  await page.route(/^http:\/\/site\.test\//, (r) => { const f = SITE + decodeURIComponent(new URL(r.request().url()).pathname);
    if (f.endsWith('index.html')) return r.fulfill({ contentType: 'text/html', body: '<meta name=viewport content="width=device-width,initial-scale=1">' + fs.readFileSync(f, 'utf8') }); r.fulfill({ path: f }); });
  await page.addInitScript(runtime + `\nwindow.__installRuntime(${JSON.stringify(uid)}, ${JSON.stringify(store)}, ${owner ? 'true' : 'false'});`);
  await page.goto('http://site.test/index.html' + (hash || ''));
  await page.waitForFunction(() => document.querySelector('#q'), null, { timeout: 30000 });
  await sleep(2500);
  return { ctx, page };
}
async function done(o) { store = await o.page.evaluate(() => window.__store); if (o.page.__errors.length) { log('  page errors:', o.page.__errors); fails.push('page errors'); } await o.ctx.close(); }
const toastText = (page) => page.$eval('.toast', (t) => t.textContent).catch(() => '');

(async () => {
  const browser = await chromium.launch();
  store = JSON.parse(require('fs').readFileSync(SP + '/swarm/store3_live.json', 'utf8'));
  store['contact/u1'] = {at: 'x'}; store['contact/u1/items/m1'] = {msg: 'hello'};
  let o = await open(browser, 'owner', true, '#console/switches'); await sleep(800);
  await o.page.click('[data-backup]'); await sleep(2500);
  log('  button message:', await o.page.textContent('#bkMsg'));
  const sv = await o.page.evaluate(() => window.__saved);
  const j = JSON.parse(sv.data), n = Object.keys(j.docs).length, want = Object.keys(store).filter(k => !k.startsWith('added/') || true).length;
  log('  file:', sv.filename, 'docs', n, 'store', Object.keys(store).length);
  check(n >= Object.keys(store).length, 'backup includes every document');
  await done(o); await browser.close(); log(fails.length ? fails.join('; ') : 'all passed');
})();
