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
  let o = await open(browser, 'owner', true, '#console/switches'); await sleep(600);
  await o.page.fill('#opDonate', 'http://bad'); await o.page.click('[data-donate]'); await sleep(300);
  check(/https/.test(await toastText(o.page)), 'rejects non-https link');
  await o.page.fill('#opDonate', 'https://buymeacoffee.com/ratemyschooladmin'); await o.page.click('[data-donate]'); await sleep(800);
  await done(o);
  o = await open(browser, 'v9', false, '#about'); await sleep(500);
  check(await o.page.$eval('#navDonate', (a) => !a.hidden && a.href.includes('buymeacoffee')), 'footer coffee button');
  check(await o.page.$eval('#donateBox', (b) => !b.hidden), 'About page coffee button');
  await o.page.screenshot({ path: SP + '/swarm/about_donate.png', fullPage: true }); await o.page.setViewportSize({width:390,height:844}); await o.page.evaluate(()=>window.scrollTo(0,99999)); await o.page.screenshot({ path: SP + '/swarm/foot_phone.png' });
  await done(o);
  await browser.close(); log(fails.length ? fails.join('; ') : 'all passed');
})();
