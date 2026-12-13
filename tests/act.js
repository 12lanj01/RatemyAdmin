// Browser control for AI testers. Each call replays the session's earlier steps, does one new step,
// and prints what a person would now see.
//   node act.js <session> start
//   node act.js <session> click "<visible text of a button or link>" [nth]
//   node act.js <session> fill "<field label or placeholder>" "<text>"
//   node act.js <session> pick "<label of a choice or star, e.g. Teacher or staff | 4 stars>" [nth]
//   node act.js <session> select "<field label>" "<option text>"
//   node act.js <session> key Enter
//   node act.js <session> scroll down|up
//   node act.js <session> look
const { chromium } = require('playwright');
const fs = require('fs');
const SP = '/tmp/claude-0/s/841901147165/scratchpad';
const SITE = '/home/claude/ratemyadmin/site';
const [, , session, action, ...args] = process.argv;
const dir = `${SP}/swarm/ai/${session}`;
fs.mkdirSync(dir, { recursive: true });
const logF = dir + '/steps.json';
const steps = fs.existsSync(logF) ? JSON.parse(fs.readFileSync(logF, 'utf8')) : [];
const base = fs.existsSync(dir + '/base-store.json') ? fs.readFileSync(dir + '/base-store.json', 'utf8')
  : (fs.existsSync(`${SP}/swarm/store-snapshot.json`) ? fs.readFileSync(`${SP}/swarm/store-snapshot.json`, 'utf8') : '{}');
if (!fs.existsSync(dir + '/base-store.json')) fs.writeFileSync(dir + '/base-store.json', base);
const runtime = fs.readFileSync(`${SP}/swarm/runtime.js`, 'utf8');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function vis(loc) { const n = await loc.count(); for (let i = 0; i < n; i++) if (await loc.nth(i).isVisible()) return loc.nth(i); return null; }
async function nthVisible(loc, k) { const n = await loc.count(); let c = 0; for (let i = 0; i < n; i++) if (await loc.nth(i).isVisible()) { if (c === k) return loc.nth(i); c++; } return null; }
function scope(page) { return page.locator('dialog[open]').count().then((n) => n ? page.locator('dialog[open]').last() : page); }

async function doStep(page, [act, a1, a2]) {
  const root = await scope(page);
  if (act === 'start' || act === 'look') return;
  if (act === 'key') { await page.keyboard.press(a1); return; }
  if (act === 'scroll') { const dy = a1 === 'up' ? -600 : 600; await page.evaluate((dy) => { const d = [...document.querySelectorAll('dialog[open]')].pop(); (d || window).scrollBy(0, dy); }, dy); return; }
  if (act === 'click') {
    const k = +(a2 || 0);
    const cands = [root.getByRole('button', { name: a1 }), root.getByRole('link', { name: a1 }), root.getByRole('option', { name: a1 }), root.getByText(a1, { exact: false })];
    for (const c of cands) { const el = await nthVisible(c, k); if (el) { await el.click(); return; } }
    throw new Error(`Nothing visible to click matching "${a1}"`);
  }
  if (act === 'fill') {
    const cands = [root.getByLabel(a1), root.getByPlaceholder(a1), root.getByRole('combobox', { name: a1 }), root.getByRole('searchbox', { name: a1 })];
    for (const c of cands) { const el = await vis(c); if (el) { await el.fill(''); await el.type(a2, { delay: 10 }); return; } }
    throw new Error(`No visible field labelled "${a1}"`);
  }
  if (act === 'pick') {
    const k = +(a2 || 0);
    const cands = [root.getByLabel(a1, { exact: true }), root.getByRole('radio', { name: a1 }), root.getByLabel(a1)];
    for (const c of cands) { const n = await c.count(); let seen = 0; for (let i = 0; i < n; i++) { const el = c.nth(i); const box = await el.boundingBox(); if (box) { if (seen === k) { await el.check({ force: true }); return; } seen++; } } }
    throw new Error(`No choice labelled "${a1}"`);
  }
  if (act === 'select') { const el = await vis(root.getByLabel(a1)); if (!el) throw new Error(`No dropdown "${a1}"`); await el.selectOption({ label: a2 }); return; }
  throw new Error('Unknown action ' + act);
}

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext(session.includes('phone') ? { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } : { viewport: { width: 1280, height: 860 } });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.route(/d3@7/, (r) => r.fulfill({ path: SP + '/node_modules/d3/dist/d3.min.js' }));
  await page.route(/topojson-client@/, (r) => r.fulfill({ path: SP + '/node_modules/topojson-client/dist/topojson-client.min.js' }));
  await page.route(/fonts\.(googleapis|gstatic)/, (r) => r.abort());
  await page.route(/^http:\/\/site\.test\//, (r) => { const u = new URL(r.request().url()); const f = SITE + decodeURIComponent(u.pathname);
    if (f.endsWith('index.html')) return r.fulfill({ contentType: 'text/html', body: '<meta name=viewport content="width=device-width,initial-scale=1">' + fs.readFileSync(f, 'utf8') });
    r.fulfill({ path: f }); });
  await page.addInitScript(runtime + `\nwindow.__installRuntime(${JSON.stringify('ai-' + session)}, ${base});`);
  await page.goto('http://site.test/index.html'); await sleep(1800);
  for (const s of steps) { try { await doStep(page, s); } catch (e) {} await sleep(700); }
  let err = '';
  if (action && action !== 'look') {
    try { await doStep(page, [action, ...args]); steps.push([action, ...args]); fs.writeFileSync(logF, JSON.stringify(steps)); }
    catch (e) { err = String(e.message).split('\n')[0]; }
    await sleep(1100);
  }
  const shot = `${dir}/step-${String(steps.length).padStart(2, '0')}.png`;
  await page.screenshot({ path: shot });
  const view = await page.evaluate(() => {
    const dlg = [...document.querySelectorAll('dialog[open]')].pop();
    const root = dlg || document.body;
    const sels = [...root.querySelectorAll('select')]; const keep = sels.map((s) => s.style.display); sels.forEach((s) => s.style.display = 'none');
    const txt = (root.innerText || '').replace(/\n{2,}/g, '\n').slice(0, dlg ? 3500 : 2800);
    sels.forEach((s, i) => s.style.display = keep[i]);
    const ctl = [...root.querySelectorAll('button, a[href], input, select, textarea, [role=option]')].filter((e) => e.offsetParent !== null || e.type === 'radio')
      .map((e) => { const lab = e.labels?.[0]?.innerText || e.getAttribute('aria-label') || e.placeholder || e.innerText || e.value || ''; if (e.tagName === 'SELECT') return `select: ${(e.labels?.[0]?.innerText || e.getAttribute('aria-label') || '').trim()} (now: ${e.selectedOptions[0]?.text || ''})`; return `${e.tagName.toLowerCase()}${e.type && e.tagName === 'INPUT' ? '[' + e.type + ']' : ''}: ${lab.trim().replace(/\s+/g, ' ').slice(0, 70)}${e.checked ? ' (selected)' : ''}`; })
      .filter((x, i, a) => a.indexOf(x) === i).slice(0, 90);
    const toast = [...document.querySelectorAll('.toast')].map((t) => t.innerText).join(' | ');
    const ae = document.activeElement; const focus = ae && ae !== document.body ? `${ae.tagName.toLowerCase()}: ${(ae.getAttribute('aria-label') || ae.labels?.[0]?.innerText || ae.innerText || ae.value || ae.placeholder || '').trim().replace(/\s+/g, ' ').slice(0, 70)}` : 'nothing (page body)';
    return { dialog: !!dlg, txt, ctl, toast, focus, scrollY: window.scrollY, height: document.body.scrollHeight };
  });
  console.log(err ? `!! ${err}\n` : '', `[step ${steps.length}] screenshot: ${shot}`);
  if (view.toast) console.log('MESSAGE ON SCREEN:', view.toast);
  console.log('KEYBOARD FOCUS IS ON:', view.focus);
  console.log(view.dialog ? '--- A pop-up form is open ---' : '--- Page (top part) ---');
  console.log(view.txt);
  console.log('--- Things you can interact with ---\n' + view.ctl.join('\n'));
  if (errors.length) console.log('PAGE ERRORS:', errors.slice(0, 3).join(' | '));
  fs.writeFileSync(dir + '/store-after.json', JSON.stringify(await page.evaluate(() => window.__store)));
  await browser.close();
})();
