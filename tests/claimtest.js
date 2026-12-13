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
  // find a person with a district website, and seed one rating with a comment from someone else
  let o = await open(browser, 'seed', false, '');
  await o.page.fill('#q', 'Dennis Montone'); await sleep(1500); await o.page.click('#sugg .sopt >> nth=0'); await sleep(2500);
  const hash = await o.page.evaluate(() => location.hash);
  const key = decodeURIComponent(hash.split('/').slice(2).join('/'));
  const P = { key, href: hash, name: 'Dennis Montone', dk: key.split('~').slice(0, 2).join('~'), where: 'Applied Technology High School' };
  log('person:', P);
  await done(o);
  store['ratings/' + P.key] = { dk: P.dk, name: P.name, title: 'Principal', st: 'NJ', where: P.where, r: { rseed1: { o: 2, d: [2, 0, 0, 0, 0], rel: 0, len: 1, tx: 'Discipline is inconsistent from one student to the next.', pend: false, yr: '2026-27', at: '2026-12-10' }, rseed2: { o: 5, d: [5, 0, 0, 0, 0], rel: 2, len: 1, tx: 'Knows every student by name.', pend: false, yr: '2026-27', at: '2026-12-11' } } };

  log('1. the administrator claims the profile');
  o = await open(browser, 'adm1', false, P.href);
  const claimBtn = await o.page.$('#personPage [data-claim]');
  check(!!claimBtn, 'claim link on the person page');
  await claimBtn.click(); await o.page.waitForSelector('#claimDlg[open]');
  const host = (await o.page.getAttribute('#ccEmail', 'placeholder')).split('@')[1];log('  district host:', host);
  await o.page.fill('#ccEmail', 'principal@' + host);
  check(host === 'yourdistrict.org' || /Matches the district website/.test(await o.page.textContent('#ccDm')), 'domain match hint');
  await o.page.click('#claimDlg [type=submit]'); await sleep(400);
  check(/Tick the box/.test(await o.page.textContent('#ccErr')), 'needs the confirm box');
  await o.page.check('#ccMe'); await o.page.click('#claimDlg [type=submit]'); await sleep(800);
  check(!!(await o.page.$('#ccCode')), 'moves to the code step');
  await done(o);
  check(store['claims/adm1']?.status === 'pending', 'claim saved, domain check: ' + store['claims/adm1']?.dm);

  log('2. the owner makes a code');
  o = await open(browser, 'owner', true, '#console/claims');
  await sleep(800);
  const ctext = await o.page.textContent('#cBody');
  check(ctext.includes(P.name) && /district website/.test(ctext), 'claim card with checks');
  await o.page.click('[data-ccode="0"]'); await sleep(900);
  const code = store['claimcodes/adm1']?.code || (await o.page.evaluate(() => window.__store['claimcodes/adm1']?.code));
  check(/^\d{6}$/.test(code || ''), 'code made: ' + code);
  check(!!(await o.page.$('#cBody a[href^="mailto:"]')), 'open-in-email link');
  await done(o);

  log('3. the administrator enters the code');
  o = await open(browser, 'adm1', false, P.href);
  await o.page.click('#personPage [data-claim]'); await o.page.waitForSelector('#ccCode');
  await o.page.fill('#ccCode', '000000'.slice(0, 5)); await o.page.click('#claimDlg [type=submit]'); await sleep(300);
  check(/6 digits/.test(await o.page.textContent('#ccErr')), 'short code rejected');
  await o.page.fill('#ccCode', code); await o.page.click('#claimDlg [type=submit]'); await sleep(600);
  check(/confirm it/.test(await toastText(o.page)), 'code accepted toast');
  await done(o);

  log('4. the owner approves');
  o = await open(browser, 'owner', true, '#console/claims');
  await sleep(800);
  check(/Entered the emailed code/.test(await o.page.textContent('#cBody')), 'code check turns green');
  await o.page.click('[data-cok="0"]'); await sleep(900);
  await done(o);
  check(store['verified/' + P.key]?.uid === 'adm1', 'verified record written');

  log('5. the administrator manages the profile');
  o = await open(browser, 'adm1', false, P.href);
  check(/This is you/.test(await o.page.textContent('#personPage')), 'person page says this is you');
  check(!(await o.page.$('#navMe[hidden]')), 'Your profile link in the header');
  await o.page.goto('http://site.test/index.html#me'); await sleep(2500);
  const me = await o.page.textContent('#mePage');
  check(/Waiting for your reply/.test(me) && /Discipline is inconsistent/.test(me), 'own page lists comments');
  await o.page.click('#mePage [data-rpopen]'); await o.page.fill('#rpTx', 'You idiot, read the handbook.'); await o.page.click('[data-rppost]'); await sleep(300);
  check(/can't include/.test(await o.page.textContent('#rpErr')), 'rude reply refused');
  await o.page.fill('#rpTx', 'Thank you. We are writing one discipline guide this spring so every case follows the same steps.'); await o.page.click('[data-rppost]'); await sleep(700);
  check(/reply is posted/.test(await toastText(o.page)), 'reply posted');
  await o.page.fill('#meSince', '2019'); await o.page.fill('#meIntro', 'My door is open Tuesdays and Thursdays after 3.'); await o.page.click('#meForm [type=submit]'); await sleep(700);
  check(/Saved/.test(await toastText(o.page)), 'details saved');
  await o.page.screenshot({ path: SP + '/swarm/me_page.png', fullPage: true });
  await done(o);

  log('6. a visitor sees the verified profile');
  o = await open(browser, 'visitor1', false, P.href);
  const pp = await o.page.textContent('#personPage');
  check(/Verified principal/i.test(pp), 'verified badge');
  check(/since 2019/.test(pp) && /door is open/.test(pp), 'since year and note');
  check(/Reply from/.test(pp) && /discipline guide/.test(pp), 'reply under the comment');
  check(!(await o.page.$('#personPage [data-claim]')), 'no claim link once verified');
  await o.page.screenshot({ path: SP + '/swarm/verified_page.png', fullPage: true });
  await done(o);

  log('7. switches');
  o = await open(browser, 'owner', true, '#console/switches');
  await sleep(600);
  await o.page.fill('#opBanner', 'Testing the banner.'); await o.page.click('[data-banner]'); await sleep(800);
  check(await o.page.$eval('#opsBanner', (b) => !b.hidden && b.textContent === 'Testing the banner.'), 'banner shows');
  await o.page.fill('#opStQ', 'new jersey'); await sleep(200);
  await o.page.click('[data-st="34"][data-m="p"]'); await sleep(800);
  check(store['ops/site'] === undefined && (await o.page.evaluate(() => window.__store['ops/site']?.states?.['34']?.m)) === 'p', 'New Jersey paused');
  await o.page.click('.tog:has([data-sw=holdAll])'); await sleep(800);
  check(await o.page.evaluate(() => window.__store['ops/site']?.holdAll === true), 'hold-all switched on');
  await o.page.screenshot({ path: SP + '/swarm/console_switches.png', fullPage: true });
  await done(o);

  o = await open(browser, 'visitor2', false, P.href);
  check(/Testing the banner/.test(await o.page.textContent('#opsBanner')), 'visitor sees banner');
  await o.page.click('#personPage .btn.pri[data-rate]'); await sleep(500);
  check(/paused/.test(await toastText(o.page)) && !(await o.page.$('#rateDlg[open]')), 'rating blocked while paused');
  await done(o);

  o = await open(browser, 'owner', true, '#console/switches');
  await o.page.fill('#opStQ', 'new jersey'); await sleep(200);
  await o.page.click('[data-st="34"][data-m="h"]'); await sleep(800);
  await done(o);
  o = await open(browser, 'visitor2', false, P.href);
  check(/isn't available/.test(await o.page.textContent('#personPage')), 'hidden state: person page offline');
  await o.page.goto('http://site.test/index.html'); await sleep(2500);
  await o.page.fill('#q', P.name); await sleep(1200);
  const opts = await o.page.$$eval('#sugg .sopt small', (x) => x.map((e) => e.textContent));
  check(!opts.some((t) => /NJ$/.test(t)), 'hidden state out of search');
  await done(o);

  o = await open(browser, 'owner', true, '#console/switches');
  await o.page.fill('#opStQ', 'new jersey'); await sleep(200);
  await o.page.click('[data-st="34"][data-m="on"]'); await sleep(800);
  await o.page.fill('#opPq', P.name); await sleep(1500);
  await o.page.click('#opPres [data-hidep="0"]'); await sleep(1500);
  check(await o.page.evaluate((k) => window.__store['ops/site']?.people?.[k]?.m === 'hide', P.key), 'person hidden');
  check(/hidden/i.test(await o.page.textContent('#opLog')), 'change log');
  await done(o);
  o = await open(browser, 'visitor3', false, P.href);
  check(/isn't available/.test(await o.page.textContent('#personPage')), 'hidden person: page offline');
  await done(o);

  o = await open(browser, 'owner', true, '#console/switches');
  await o.page.click('#opPeople [data-restore]'); await sleep(800);
  await done(o);
  o = await open(browser, 'visitor3', false, P.href);
  await o.page.click('#personPage .btn.pri[data-rate]'); await o.page.waitForSelector('#rateDlg[open]');
  await o.page.check('#rateDlg input[name=rel][value="0"]', { force: true }); await o.page.check('#rateDlg input[name=o][value="4"]', { force: true });
  await o.page.fill('#cm', 'Very fair with the schedule this year.'); await o.page.click('#rateDlg [type=submit]'); await sleep(900);
  check(/every comment gets a quick review/.test(await toastText(o.page)), 'hold-all holds a harmless comment');
  await done(o);

  log('8. other tabs');
  for (const t of ['', '/numbers']) {
    o = await open(browser, 'owner', true, '#console' + t); await sleep(1500);
    const b = await o.page.textContent('#cBody');
    check(t ? /Busiest states/.test(b) : /Comments held by the automatic check/.test(b), 'console tab ' + (t || '/review'));
    if (t) await o.page.screenshot({ path: SP + '/swarm/console_numbers.png', fullPage: true });
    await done(o);
  }
  o = await open(browser, 'visitor3', false, '#console'); await sleep(500);
  check(/only for the site owner/.test(await o.page.textContent('#conPage')), 'console closed to visitors');
  await done(o);
  o = await open(browser, 'adm1', false, '#me', true); await sleep(1500);
  await o.page.screenshot({ path: SP + '/swarm/me_phone.png', fullPage: false });
  await done(o);
  o = await open(browser, 'owner', true, '#console/switches', true); await sleep(1500);
  await o.page.screenshot({ path: SP + '/swarm/console_phone.png', fullPage: false });
  await done(o);
  await browser.close();
  log(fails.length ? `\n${fails.length} FAILED: ${fails.join('; ')}` : '\nall passed');
})();
