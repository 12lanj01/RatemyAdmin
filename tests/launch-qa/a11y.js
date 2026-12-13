// Phone + accessibility pass: each main screen at desktop and two phone sizes, light and dark.
// Records sideways overflow, small tap targets, and axe-core (WCAG 2.2 A/AA) violations, with screenshots.
const { chromium, devices } = require('playwright');
const fs = require('fs');
const SITE = '/home/claude/ratemyadmin/site', NM = '/home/claude/qa/node_modules', OUT = '/home/claude/qa/a11y';
fs.mkdirSync(OUT, { recursive: true });
const runtime = fs.readFileSync('/home/claude/qa/swarm/runtime.js', 'utf8');
const store = Object.fromEntries(JSON.parse(fs.readFileSync('/home/claude/sim/ops.json', 'utf8')).map((o) => [o.path, o.data]));
const axeSrc = fs.readFileSync(NM + '/axe-core/axe.min.js', 'utf8');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const VIEWS = [
  ['home', ''],
  ['state NJ', '#NJ'],
  ['district (Allendale NJ)', '#d/34/3400750'],
  ['school (Brookside, Allendale)', '#s/34/340075000224'],
  ['person with ratings', '#p/29/MO~2925410~marjorie-thistlewood'],
  ['person, no ratings', '#p/34/NJ~3400750~maria-engeleit'],
  ['guidelines page', '#guidelines'],
  ['for administrators', '#for-administrators'],
  ['my ratings', '#me'],
  ['rate form (dialog)', '#p/34/NJ~3400750~maria-engeleit', async (p) => { await p.click('#personPage [data-rate]'); await p.waitForSelector('#rateDlg[open]', { timeout: 8000 }); }],
  ['add someone (dialog)', '#d/34/3400750', async (p) => { await p.click('#distPage [data-add-d], .dtop [data-add-d]'); await p.waitForSelector('#addDlg[open]', { timeout: 8000 }); }],
  ['search suggestions', '', async (p) => { await p.click('#q'); await p.type('#q', 'Allendale', { delay: 20 }); await p.waitForSelector('#sugg .sopt', { timeout: 30000 }); }],
];
const SIZES = [['desktop', { viewport: { width: 1280, height: 900 } }], ['iPhone 13', devices['iPhone 13']], ['small Android 360', { ...devices['Galaxy S9+'], viewport: { width: 360, height: 740 } }]];

(async () => {
  const browser = await chromium.launch({ executablePath: '/opt/pw-browsers/chromium-1243/chrome-linux64/chrome' });
  const results = [];
  for (const [sz, dev] of SIZES) for (const scheme of ['light', 'dark']) {
    if (scheme === 'dark' && sz === 'small Android 360') continue;
    for (const [name, hash, act] of VIEWS.filter((v) => !process.env.ONLY || process.env.ONLY.split(',').includes(v[0]))) {
      const ctx = await browser.newContext({ ...dev, colorScheme: scheme });
      const page = await ctx.newPage();
      const errs = []; page.on('pageerror', (e) => errs.push(e.message.slice(0, 160)));
      await page.route(/d3@7/, (r) => r.fulfill({ path: NM + '/d3/dist/d3.min.js' }));
      await page.route(/topojson-client@/, (r) => r.fulfill({ path: NM + '/topojson-client/dist/topojson-client.min.js' }));
      await page.route(/fonts\.(googleapis|gstatic)/, (r) => r.abort());
      await page.route(/^http:\/\/site\.test\//, (r) => { const f = SITE + decodeURIComponent(new URL(r.request().url()).pathname);
        if (f.endsWith('index.html')) return r.fulfill({ contentType: 'text/html', body: fs.readFileSync(f, 'utf8').replace('<head>', '<head><meta name=viewport content="width=device-width,initial-scale=1">') }); r.fulfill({ path: f }); });
      await page.addInitScript(runtime + `\nwindow.__installRuntime("a11y-visitor", ${JSON.stringify(store)});`);
      const R = { size: sz, scheme, view: name };
      try {
        await page.goto('http://site.test/index.html' + hash);
        await page.waitForSelector('#q', { state: 'attached', timeout: 30000 });
        await sleep(2500);
        if (act) await act(page);
        await sleep(600);
        Object.assign(R, await page.evaluate(() => {
          const vw = innerWidth, over = document.documentElement.scrollWidth - vw;
          const wide = [...document.querySelectorAll('body *')].filter((e) => { const r = e.getBoundingClientRect(); return r.width && r.right > vw + 2 && getComputedStyle(e).position !== 'fixed'; })
            .slice(0, 4).map((e) => (e.id ? '#' + e.id : e.tagName.toLowerCase() + (e.className && typeof e.className === 'string' ? '.' + e.className.split(' ')[0] : '')) + ` (${Math.round(e.getBoundingClientRect().right)}px)`);
          const tiny = [...document.querySelectorAll('a[href], button, input, select, textarea, [role=button], summary, label:has(input)')]
            .filter((e) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e); return r.width && r.height && s.visibility !== 'hidden' && r.bottom > 0 && r.top < innerHeight * 3 && (r.width < 24 || r.height < 24) && !(e.closest('p, li') && e.tagName === 'A'); })
            .map((e) => (e.textContent.trim() || e.getAttribute('aria-label') || e.name || e.tagName).slice(0, 28) + ` ${Math.round(e.getBoundingClientRect().width)}x${Math.round(e.getBoundingClientRect().height)}`);
          return { overflowPx: over > 1 ? over : 0, wide, tinyTargets: tiny.length, tinyExamples: [...new Set(tiny)].slice(0, 6) };
        }));
        await page.addScriptTag({ content: axeSrc });
        const ax = await page.evaluate(async () => {
          const r = await axe.run(document, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'] }, resultTypes: ['violations'] });
          return r.violations.map((v) => ({ id: v.id, impact: v.impact, n: v.nodes.length, help: v.help, ex: v.nodes.slice(0, 3).map((n) => n.target.join(' ').slice(0, 80) + (n.any[0]?.data?.contrastRatio ? ` (${n.any[0].data.contrastRatio}:1 ${n.any[0].data.fgColor} on ${n.any[0].data.bgColor})` : '')) }));
        });
        R.axe = ax;
        const fn = `${OUT}/${sz.replace(/\W+/g, '_')}-${scheme}-${name.replace(/\W+/g, '_')}.png`;
        await page.screenshot({ path: fn }); R.shot = fn;
      } catch (e) { R.error = e.message.split('\n')[0]; }
      R.pageErrors = errs;
      results.push(R);
      console.log(sz, scheme, name, R.error ? 'ERROR ' + R.error : `overflow ${R.overflowPx} tiny ${R.tinyTargets} axe ${R.axe.map((a) => a.id + 'x' + a.n).join(',') || 'clean'}`);
      await ctx.close();
    }
  }
  fs.writeFileSync(OUT + '/results.json', JSON.stringify(results, null, 1));
  await browser.close();
})();
