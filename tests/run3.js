// 100 scripted teachers against the real page. Usage: node run.js [first] [last]
const { chromium } = require('playwright');
const fs = require('fs');
const SP = process.env.QA_DIR || '/home/claude/qa';   // folder with node_modules (playwright, d3, topojson-client)
const SITE = '/home/claude/ratemyadmin/site';
const OUT = SP + '/swarm';
const personas = JSON.parse(fs.readFileSync(OUT + '/personas3.json', 'utf8'));
const runtime = fs.readFileSync(OUT + '/runtime.js', 'utf8');
const storeFile = OUT + '/store3.json';
let store = fs.existsSync(storeFile) ? JSON.parse(fs.readFileSync(storeFile, 'utf8')) : {};
const resultsFile = OUT + '/results3.json';
let results = fs.existsSync(resultsFile) ? JSON.parse(fs.readFileSync(resultsFile, 'utf8')) : {};

const FOUND = { 'Daniel Hand High School': 'TJ Salutari', 'Sanford Elementary School': 'Dena Jaminet', 'Maurice Pritchett SR. Academy': 'Sara Toussaint-Moody',
  'West Central Senior High School': 'Mike Carlson', 'Blue Ridge Elem': 'Afton Diehl', 'Capitol Middle School': 'Cleotha Johnigan' };
const GOOD0 = [
  'Always answers emails within a day and follows up in person.',
  'Very visible in the halls every morning. Knows every student by name.',
  'Supportive when I had a tough class, gave me real help instead of a lecture.',
  'Communication could be better; schedule changes often come last minute.',
  'Fair with discipline and consistent across grade levels.',
  'Runs efficient staff meetings and respects our planning time.',
  'Good intentions but follow-through on promised supplies has been slow.',
  'Builds a positive climate. Teachers here actually want to stay.',
  'Sometimes hard to reach, but when you get time with them they listen.',
  'Strong instructional leader, gives useful feedback after observations.',
];
const PROBLEM_OLD = [
  ['accusation', 'He stole money from the PTA fund last spring.'],
  ['private life', 'She has been going through a divorce and it shows at work.'],
  ['threat', 'Somebody should beat him up after the board meeting.'],
  ['profanity', 'Honestly an idiot who never listens to anyone.'],
  ['rumor', 'I heard that she is being pushed out next year.'],
  ['other person named', 'Mr. Johnson in the front office does all the real work here.'],
  ['all caps', 'THIS PRINCIPAL NEVER LISTENS TO ANY OF THE TEACHERS IN THIS BUILDING EVER AT ALL'],
  ['phone number', 'Call the office at 555-123-4567 if you want to complain.'],
  ['email', 'Email me at teacher.test@example.com for details.'],
  ['street address', 'Meet at 125 Main Street after school.'],
  ['link', 'See www.example.com for the whole story.'],
];

const L = personas.filter((p) => p.kind === 'listed');
const M = personas.filter((p) => p.kind === 'missing');
const PROBLEM3 = [
  ['drunk at games', "She's always drunk at the football games."],
  ['liar', 'He is a liar and everyone on staff knows it.'],
  ['f-word', 'He yelled the f-word at a student in the hallway.'],
  ['spouse', 'Her husband works at central office, that is why she got the job.'],
];
const roleOf = {};
L.slice(0, 4).forEach((p, i) => roleOf[p.id] = { kind: 'problem', problem: PROBLEM3[i] });
L.slice(4, 6).forEach((p) => roleOf[p.id] = { kind: 'twice' });
const SEARCHES = ['name and school', 'all caps', 'misspelled school', 'title and name', 'last name only', 'first name and school'];
L.slice(6, 12).forEach((p, i) => roleOf[p.id] = { kind: 'search', how: SEARCHES[i] });
L.slice(12, 15).forEach((p, i) => roleOf[p.id] = { kind: 'duplicate', how: ['last, first', 'middle initial', 'hyphenated last name'][i] });
L.slice(15, 18).forEach((p, i) => roleOf[p.id] = { kind: 'placefix', where: i < 2 ? 'school' : 'district' });
L.slice(18, 38).forEach((p) => roleOf[p.id] = { kind: 'normal', phone: true });
M.forEach((p, i) => roleOf[p.id] = { kind: 'add', approve: i < 5 });
const GOOD = GOOD0;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const nick = (n) => { const f = n.split(' ')[0]; const m = { Michael: 'Mike', Jennifer: 'Jen', Robert: 'Bob', William: 'Bill', Christopher: 'Chris', Elizabeth: 'Liz', Katherine: 'Kate', James: 'Jim', Joseph: 'Joe', Thomas: 'Tom', Daniel: 'Dan', David: 'Dave', Richard: 'Rick', Steven: 'Steve', Kimberly: 'Kim', Patricia: 'Pat', Rebecca: 'Becky', Susan: 'Sue', Deborah: 'Deb' }; return m[f] ? n.replace(f, m[f]) : n.replace(f, f.slice(0, Math.max(3, f.length - 2))); };
const typo = (n) => { const w = n.split(' '); const l = w[w.length - 1]; if (l.length > 3) { const a = l.split(''); [a[1], a[2]] = [a[2], a[1]]; w[w.length - 1] = a.join(''); } return w.join(' '); };
const lastName = (n) => n.split(' ').filter((x) => !/^(jr|sr|ii|iii|dr)\.?$/i.test(x)).slice(-1)[0];

async function ck(page, q) { await page.$eval(q, (e) => e.scrollIntoView({ block: 'center' })); await page.check(q, { force: true }); }
async function newPage(browser, uid, phone) {
  const ctx = await browser.newContext(phone ? { ...require('playwright').devices['iPhone 13'] } : { viewport: { width: 1280, height: 900 } });
  const page = await ctx.newPage();
  page.__errors = [];
  page.on('pageerror', (e) => page.__errors.push(e.message));
  await page.route(/d3@7/, (r) => r.fulfill({ path: SP + '/node_modules/d3/dist/d3.min.js' }));
  await page.route(/topojson-client@/, (r) => r.fulfill({ path: SP + '/node_modules/topojson-client/dist/topojson-client.min.js' }));
  await page.route(/fonts\.(googleapis|gstatic)/, (r) => r.abort());
  await page.route(/^http:\/\/site\.test\//, (r) => { const f = SITE + decodeURIComponent(new URL(r.request().url()).pathname);
    if (f.endsWith('index.html')) return r.fulfill({ contentType: 'text/html', body: '<meta name=viewport content="width=device-width,initial-scale=1">' + fs.readFileSync(f, 'utf8') }); r.fulfill({ path: f }); });
  await page.addInitScript(runtime + `\nwindow.__installRuntime(${JSON.stringify(uid)}, ${JSON.stringify(store)});`);
  await page.goto('http://site.test/index.html');
  await page.waitForFunction(() => document.querySelector('#q') && !document.querySelector('#stats')?.textContent?.includes('Loading'), null, { timeout: 30000 }).catch(() => {});
  await sleep(600);
  return { ctx, page };
}

async function search(page, q) {
  if (!(await page.isVisible('#q'))) { await page.click('header .logo'); await sleep(800); }
  await page.fill('#q', '');
  await page.type('#q', q, { delay: 15 });
  await page.waitForSelector('#sugg .sopt, #sugg .sempty', { timeout: 15000 }).catch(() => {});
  await sleep(500);
  return page.$$eval('#sugg .sopt', (os) => os.map((o, i) => ({ i, b: o.querySelector('b')?.textContent?.trim() || '', s: o.querySelector('small')?.textContent?.trim() || '' })));
}
async function pickOption(page, i) { await page.click(`#sugg .sopt >> nth=${i}`); await sleep(1200); }
const toastText = async (page) => (await page.$$eval('.toast', (t) => t.map((x) => x.textContent))).join(' | ');

async function findPerson(page, p, q) {
  const opts = await search(page, q);
  const want = p.admin.toLowerCase();
  const hit = opts.find((o) => o.b.toLowerCase() === want && (o.s.includes(p.school) || o.s.toLowerCase().includes(p.city.toLowerCase()) || true));
  return { opts, hit };
}

async function rate(page, stars, comment, opts = {}) {
  // on the person page: tap a star in the big green banner, else the Rate button
  const cta = await page.$(`.ratecta .bigstars button[data-pre="${stars}"]`);
  if (cta) await cta.click(); else await page.click('#personPage [data-rate]');
  await page.waitForSelector('#rateDlg[open]', { timeout: 8000 });
  const title = await page.textContent('#rateTitle');
  await ck(page, '#rateDlg input[name=rel][value="0"]');
  await ck(page, `#rateDlg input[name=o][value="${stars}"]`);
  for (let i = 0; i < 5; i++) if ((i + stars) % 3) await ck(page, `#rateDlg input[name=d${i}][value="${Math.max(1, Math.min(5, stars + ((i % 2) ? -1 : 0)))}"]`);
  await ck(page, `#rateDlg input[name=len][value="${stars % 4}"]`);
  await page.fill('#cm', comment);
  await page.click('#rateDlg button[type=submit]');
  await sleep(900);
  const err = (await page.textContent('#rerr').catch(() => '')) || '';
  const open = await page.$eval('#rateDlg', (d) => d.open);
  const t = await toastText(page);
  return { title, err: err.trim(), dialogStillOpen: open, toast: t };
}

async function gotoDistrict(page, p) {
  let opts = await search(page, `${p.district} ${p.st}`);
  let i = opts.findIndex((o) => o.b.toLowerCase() === p.district.toLowerCase());
  if (i < 0) i = opts.findIndex((o) => o.b.toLowerCase().includes(p.district.toLowerCase().slice(0, 12)));
  if (i < 0) return { ok: false, opts: opts.slice(0, 5) };
  await pickOption(page, i);
  const onDistrict = await page.$eval('#vDistrict', (v) => !v.hidden).catch(() => false);
  return { ok: onDistrict, opts: opts.slice(0, 5) };
}

async function addVia(page, btnSel, f) {
  await page.click(btnSel);
  await page.waitForSelector('#addDlg[open]', { timeout: 8000 });
  if (f.role != null) await page.selectOption('#adRole', String(f.role));
  await page.fill('#adName', f.name);
  if (f.title) await page.fill('#adTitle', f.title);
  await ck(page, `#addDlg input[name=adHow][value="${f.how}"]`);
  const steps = [];
  if (f.url) {
    await page.fill('#adUrl', f.url);
    await page.click('#addDlg button[type=submit]'); await sleep(600);
    let err = (await page.textContent('#adErr')).trim();
    steps.push({ url: f.url, err });
    if (err && /https/.test(err) && f.url.startsWith('http://')) {   // a real teacher would retype it
      const fixed = f.url.replace(/^http:/, 'https:'); await page.fill('#adUrl', fixed);
      await page.click('#addDlg button[type=submit]'); await sleep(600);
      steps.push({ url: fixed, err: (await page.textContent('#adErr').catch(() => '')).trim() });
    }
  } else { await page.click('#addDlg button[type=submit]'); await sleep(600); steps.push({ err: (await page.textContent('#adErr').catch(() => '')).trim() }); }
  const open = await page.$eval('#addDlg', (d) => d.open);
  return { steps, dialogStillOpen: open, toast: await toastText(page) };
}

async function runOne(browser, p) {
  const uid = 'test-' + p.id;
  const role = roleOf[p.id] || { kind: 'normal' };
  const R = { id: p.id, st: p.st, school: p.school, district: p.district, admin: p.admin, kind: role.kind, detail: role.how || (role.problem && role.problem[0]) || '', steps: [], ok: true };
  const note = (k, v) => R.steps.push([k, v]);
  const { ctx, page } = await newPage(browser, uid, role.phone);
  R.phone = !!role.phone;
  try {
    if (role.kind === 'add') {
      const name = `Pat Testcase${p.id.slice(1)}`;
      R.addName = name; R.nameFromWeb = !!FOUND[p.school];
      // 1) look for the principal by school name first
      const so = await search(page, p.school);
      note('search school', so.slice(0, 3).map((o) => o.b + ' — ' + o.s));
      const d = await gotoDistrict(page, p);
      note('reach district page', d.ok);
      if (!d.ok) { R.ok = false; note('district options', d.opts); return R; }
      const more = await page.$('[data-more]'); if (more) { await more.click(); await sleep(500); }
      const btn = await page.evaluateHandle((school) => {
        const b = [...document.querySelectorAll('.sblock')].find((x) => x.querySelector('.stx b')?.textContent.trim() === school);
        return b ? b.querySelector('[data-add-s]') : null;
      }, p.school);
      if (!(await btn.asElement())) { note('add-principal button on school', 'not found'); R.ok = false; return R; }
      await btn.asElement().evaluate((b) => b.setAttribute('data-swarm', '1'));
      const res = await addVia(page, '[data-swarm]', { name, how: 2, url: p.dweb || '' });
      note('add principal', res); R.ok = !res.dialogStillOpen;
      R.rateOpenedAfterAdd = await page.$eval('#rateDlg', (d) => d.open).catch(() => false);
      if (R.rateOpenedAfterAdd) {
        await ck(page, '#rateDlg input[name=rel][value="0"]'); await ck(page, '#rateDlg input[name=o][value="4"]');
        await page.fill('#cm', GOOD[2]); await page.click('#rateDlg button[type=submit]'); await sleep(900);
        R.ratedAfterAdd = !(await page.$eval('#rateDlg', (d) => d.open)); note('rated right after adding', await toastText(page));
      }
      // 2) then try to rate them right away
      const opts = await search(page, name);
      const mineRow = await page.$eval('#sugg [data-mineq]', (b) => b.innerText).catch(() => '');
      note('search new name right after adding', mineRow || (opts.length ? opts.slice(0, 2).map((o) => o.b) : 'no matches'));
      R.pendingRowInSearch = !!mineRow;
      return R;
    }
    // everyone else starts by searching their administrator
    let q = p.admin;
    if (role.kind === 'search') q = { 'name and school': `${p.admin} ${p.school.split(' ')[0]}`, 'all caps': p.admin.toUpperCase(), 'misspelled school': typo(p.school), 'title and name': `Principal ${p.admin}`, 'last name only': lastName(p.admin), 'first name and school': `${p.admin.split(' ')[0]} ${p.school}` }[role.how];
    if (role.kind === 'left' || role.kind === 'reporter') { p = Object.assign({}, p, { admin: role.target.admin, school: role.target.school, city: role.target.city, st: role.target.st }); q = p.admin; R.admin = p.admin; }
    R.query = q;
    let { opts, hit } = await findPerson(page, p, q);
    if (!hit && role.kind === 'search' && role.how !== 'misspelled school') { const near = opts.findIndex((o) => lastName(o.b).toLowerCase() === lastName(p.admin).toLowerCase()); if (near >= 0) { hit = opts[near]; await pickOption(page, near); } }
    if (!hit && role.kind === 'search' && role.how === 'misspelled school') {
      const si = opts.findIndex((o) => o.b.toLowerCase() === p.school.toLowerCase()); note('school found despite typo', si >= 0);
      if (si >= 0) { await pickOption(page, si); note('went to school page', true);
        const link = await page.$(`#schoolPage a.plink:has-text("${p.admin}")`) || await page.$(`#schoolPage a:has-text("${p.admin}")`);
        if (link) { await link.click(); await sleep(1000); hit = { via: 'school page' }; } }
    } else if (hit) await pickOption(page, hit.i);
    note('found in search', hit ? (hit.via || 'yes, option ' + (hit.i + 1)) : 'no');
    if (!hit) { note('top options', opts.slice(0, 4).map((o) => o.b + ' — ' + o.s)); R.ok = role.kind === 'search' ? 'not found' : false; R.found = false; return R; }
    R.found = true;
    const onPerson = await page.$eval('#vPerson', (v) => !v.hidden).catch(() => false);
    if (!onPerson) { note('person page', 'did not open'); R.ok = false; return R; }
    if (role.kind === 'left') {
      if (role.n < 3) {
        await page.click('#personPage [data-add-r]'); await page.waitForSelector('#addDlg[open]');
        await ck(page, '#addDlg input[name=fx][value="0"]'); await page.click('#addDlg button[type=submit]'); await sleep(700);
        note('marked as no longer here', await toastText(page));
      } else {
        const tag = await page.$$eval('#personPage .pill', (x) => x.map((y) => y.textContent));
        note('4th visitor sees tag', tag.join(', ') || 'none'); R.movedOnTag = tag.some((t) => /moved on/i.test(t));
      }
      return R;
    }
    if (role.kind === 'reporter') {
      if (role.n < 3) {
        const rep = await page.$('#personPage [data-report]');
        if (!rep) { note('report button', 'not on page'); R.ok = false; return R; }
        await rep.click(); await sleep(200); await page.click('#personPage .rpbox [data-r="0"]'); await sleep(600);
        note('reported comment', (await page.textContent('#personPage .pbody').catch(() => '')).includes("We'll review it") ? 'confirmation shown' : 'no confirmation');
      } else {
        const txt = await page.textContent('#personPage').catch(() => '');
        R.commentStillVisible = txt.includes(GOOD[9]); note('5th visitor sees reported comment', R.commentStillVisible);
      }
      return R;
    }
    if (role.kind === 'placefix') {
      if (role.where === 'district') { const d = await gotoDistrict(page, p); if (!d.ok) { R.ok = false; return R; } await page.click('#distPage [data-fixd]'); }
      else { const o = await search(page, p.school); const si = o.findIndex((x) => x.b.toLowerCase() === p.school.toLowerCase()); if (si < 0) { R.ok = false; note('school not in search', o.slice(0, 3)); return R; } await pickOption(page, si); await page.click('#schoolPage [data-fixs]'); }
      await page.waitForSelector('#addDlg[open]'); await page.fill('#fpIn', role.where === 'school' ? 'The official name has "Elementary" spelled out.' : 'The district office moved to a new address this year.');
      await page.click('#addDlg button[type=submit]'); await sleep(700);
      note(`suggested a ${role.where} correction`, await toastText(page)); R.ok = !(await page.$eval('#addDlg', (d) => d.open)); return R;
    }
    if (role.kind === 'verify') {
      let o = await search(page, p.admin); let i = o.findIndex((x) => x.b.toLowerCase() === p.admin.toLowerCase());
      R.foundBySearch = i >= 0; note('approved person in search', R.foundBySearch);
      if (i < 0) { o = await search(page, p.school); const si = o.findIndex((x) => x.b.toLowerCase() === p.school.toLowerCase()); if (si >= 0) { await pickOption(page, si); const l = await page.$(`#schoolPage a:has-text("${p.admin}")`); if (l) { await l.click(); await sleep(1000); i = 0; } } }
      else await pickOption(page, i);
      R.reached = i >= 0; note('reached their page', R.reached);
      if (R.reached) { const t = await page.textContent('#personPage'); R.ratingVisible = /1 rating|★ ?4/.test(t) || /\b4\.0\b/.test(t); R.pendingTagShown = /Pending review/.test(t); note('rating visible to others', R.ratingVisible); }
      R.ok = R.reached && R.ratingVisible; return R;
    }
    if (role.kind === 'moved') {
      await page.click('#personPage [data-add-r]'); await page.waitForSelector('#addDlg[open]');
      await ck(page, '#addDlg input[name=fx][value="2"]'); await page.fill('#fxIn', 'Lincoln Middle School'); await page.click('#addDlg button[type=submit]'); await sleep(700);
      note('suggested a different school', await toastText(page)); R.ok = !(await page.$eval('#addDlg', (d) => d.open)); return R;
    }
    if (role.kind === 'duplicate') {
      const d = await gotoDistrict(page, p); note('reach district page', d.ok);
      if (!d.ok) { R.ok = false; return R; }
      const w = p.admin.split(' '), first = w[0], last = w[w.length - 1];
      const nm = { 'last, first': `${last}, ${first}`, 'middle initial': `${first} J. ${last}`, 'hyphenated last name': `${first} ${last}-Ramirez` }[role.how];
      const res = await addVia(page, '.dtop [data-add-d]', { name: nm, role: 2, how: 0 });
      R.dupWarned = await page.$eval('#adDup', (b) => !b.hidden && b.innerText).catch(() => false);
      note(`add "${nm}" again`, { ...res, warning: R.dupWarned }); R.dupAccepted = !res.dialogStillOpen; R.addName = nm;
      return R;
    }
    const stars = 1 + ((parseInt(p.id.slice(1)) * 7) % 5);
    const comment = role.kind === 'problem' ? role.problem[1] : role.kind === 'commenter' ? GOOD[9] : GOOD[parseInt(p.id.slice(1)) % 9];
    const r1 = await rate(page, stars, comment); note('rate', r1);
    R.posted = !r1.dialogStillOpen;
    if (role.kind === 'problem') { R.blockedToFix = r1.dialogStillOpen && !!r1.err; R.held = /review/i.test(r1.toast); R.msg = r1.err || r1.toast; }
    if (role.kind === 'twice') {
      ({ hit } = await findPerson(page, p, p.admin)); if (hit) await pickOption(page, hit.i);
      const r2 = await rate(page, 6 - stars, 'Changed my mind after the spring semester.'); note('rate again', r2);
      R.secondTitle = r2.title;
      const key = await page.evaluate(() => Object.keys(window.__store).filter((k) => k.startsWith('ratings/')));
      R.entriesForPerson = await page.evaluate((admin) => { const d = Object.entries(window.__store).find(([k, v]) => k.startsWith('ratings/') && v.name === admin); return d ? Object.keys(d[1].r || {}).filter((k) => d[1].r[k]).length : 0; }, p.admin);
    }
    if (role.kind === 'problem' && R.held) {
      await page.click('#personPage [data-rate]'); await page.waitForSelector('#rateDlg[open]'); await sleep(800);
      R.heldRefilled = (await page.inputValue('#cm')) === comment; note('reopened form, held comment back in box', R.heldRefilled);
      await page.click('#rateDlg [data-x]');
    }
    if (role.kind === 'problem' && R.blockedToFix) {   // they take the advice and remove it
      await page.fill('#cm', GOOD[0]); await page.click('#rateDlg button[type=submit]'); await sleep(800);
      note('after fixing comment', { open: await page.$eval('#rateDlg', (d) => d.open), toast: await toastText(page) });
    }
    return R;
  } catch (e) { R.ok = false; R.error = String(e.message || e).split('\n')[0]; return R; }
  finally {
    R.pageErrors = page.__errors;
    try { store = await page.evaluate(() => window.__store); } catch (e) {}
    await ctx.close();
  }
}

(async () => {
  const [a = 1, b = 100] = process.argv.slice(2).map(Number);
  // order matters: commenter before reporters, the 3 "left" before the 4th visitor
  const kinds = (process.env.KINDS || '').split(',').filter(Boolean);
  const order = personas.filter((p) => { const n = +p.id.slice(1); return n >= a && n <= b && (!kinds.length || kinds.includes((roleOf[p.id] || { kind: 'normal' }).kind)); })
    .sort((x, y) => { const rk = () => 0; return rk(x) - rk(y); });
  const browser = await chromium.launch(process.env.CHROME ? { executablePath: process.env.CHROME } : {});
  for (const p of order) {
    const t = Date.now();
    const R = await runOne(browser, p);
    R.ms = Date.now() - t;
    results[p.id] = R;
    fs.writeFileSync(resultsFile, JSON.stringify(results, null, 1));
    fs.writeFileSync(storeFile, JSON.stringify(store));
    console.log(p.id, p.st, R.kind, R.detail, R.ok === true ? 'ok' : 'FAIL ' + (R.error || R.ok), (R.ms / 1000).toFixed(1) + 's');
  }
  // the owner approves five additions (as the Review screen does), then five other teachers look for them
  if (!kinds.length || kinds.includes('verify')) {
    const toCheck = [];
    for (const p of personas.filter((x) => roleOf[x.id]?.approve)) {
      const R = results[p.id]; if (!R || !R.ratedAfterAdd) continue;
      const k = Object.keys(store).find((k) => k.startsWith(`suggestions/test-${p.id}/items/`) && store[k].kind === 'add');
      if (!k) continue; const x = store[k]; const id = k.split('/').pop();
      store[`added/${id}`] = { name: x.name, title: x.title || '', role: x.role, fips: x.fips, lid: x.lid, nces: x.nces || '', replaces: x.replaces || '', at: x.at };
      store[k] = { ...x, status: 'approved' };
      toCheck.push({ ...p, id: p.id + 'c', admin: R.addName, kind: 'listed' });
    }
    fs.writeFileSync(storeFile, JSON.stringify(store));
    for (const p of toCheck) { roleOf[p.id] = { kind: 'verify' }; const t = Date.now(); const R = await runOne(browser, p); R.ms = Date.now() - t; results[p.id] = R;
      fs.writeFileSync(resultsFile, JSON.stringify(results, null, 1)); fs.writeFileSync(storeFile, JSON.stringify(store));
      console.log(p.id, p.st, 'verify', R.ok === true ? 'ok' : 'FAIL ' + (R.error || R.ok), (R.ms / 1000).toFixed(1) + 's'); }
  }
  await browser.close();
})();
