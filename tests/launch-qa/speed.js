// Load-speed test: serves site/ locally (optionally gzipped), throttles the network with Chrome's own
// emulation, and times what a visitor waits for. Usage: node speed.js
const { chromium } = require('playwright');
const http = require('http'), fs = require('fs'), zlib = require('zlib'), path = require('path');
const SITE = '/home/claude/ratemyadmin/site', NM = '/home/claude/qa/node_modules';
const runtime = fs.readFileSync('/home/claude/qa/swarm/runtime.js', 'utf8');
const TYPES = { '.html': 'text/html', '.json': 'application/json', '.js': 'text/javascript' };

function serve(gzip, port) {
  return new Promise((res) => {
    const s = http.createServer((q, r) => {
      const f = path.join(SITE, decodeURIComponent(new URL(q.url, 'http://x').pathname));
      if (!f.startsWith(SITE) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { r.writeHead(404); return r.end(); }
      let body = fs.readFileSync(f);
      if (f.endsWith('index.html')) body = Buffer.from('<meta name=viewport content="width=device-width,initial-scale=1">' + body);
      const h = { 'content-type': TYPES[path.extname(f)] || 'application/octet-stream', 'cache-control': 'no-store' };
      if (gzip) { body = zlib.gzipSync(body, { level: 6 }); h['content-encoding'] = 'gzip'; }
      h['content-length'] = body.length; r.writeHead(200, h); r.end(body);
    }).listen(port, () => res(s));
  });
}
// Chrome DevTools presets (download/upload in bytes per second, latency ms)
const NETS = {
  'Wi-Fi (40 Mbps)': { latency: 20, downloadThroughput: 5e6, uploadThroughput: 2.5e6 },
  'Fast 4G (9 Mbps)': { latency: 60, downloadThroughput: 9e6 / 8, uploadThroughput: 1.5e6 / 8 },
  'Slow 4G (1.6 Mbps)': { latency: 150, downloadThroughput: 1.6e6 / 8, uploadThroughput: 0.75e6 / 8 },
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function run(browser, base, netName, phone) {
  const ctx = await browser.newContext(phone ? { ...require('playwright').devices['iPhone 13'] } : { viewport: { width: 1280, height: 900 } });
  const page = await ctx.newPage();
  const cdp = await ctx.newCDPSession(page);
  await cdp.send('Network.enable');
  await cdp.send('Network.emulateNetworkConditions', { offline: false, ...NETS[netName] });
  if (phone) await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 });   // mid-range phone CPU
  let bytes = 0; cdp.on('Network.loadingFinished', (e) => bytes += e.encodedDataLength);
  await page.route(/d3@7/, (r) => r.fulfill({ path: NM + '/d3/dist/d3.min.js' }));
  await page.route(/topojson-client@/, (r) => r.fulfill({ path: NM + '/topojson-client/dist/topojson-client.min.js' }));
  await page.route(/fonts\.(googleapis|gstatic)/, (r) => r.abort());
  await page.addInitScript(runtime + `\nwindow.__installRuntime("speed-test", {});`);
  const T = {}, t0 = Date.now(), mark = (k) => T[k] = +((Date.now() - t0) / 1000).toFixed(1);
  await page.goto(base + '/index.html', { waitUntil: 'commit' });
  await page.waitForSelector('#q', { timeout: 120000 }); mark('page shows (search box)');
  await page.waitForFunction(() => document.querySelectorAll('#map path, svg path').length > 40, null, { timeout: 180000 }).catch(() => {}); mark('US map drawn');
  T['MB so far'] = +(bytes / 1e6).toFixed(2);
  await sleep(+(process.env.LOOK||0));   // a visitor looks at the page before tapping search
  const s0 = Date.now(), b0 = bytes;
  await page.click('#q'); await page.type('#q', 'Lincoln', { delay: 40 });
  await page.waitForSelector('#sugg .sopt', { timeout: 300000 }).catch(() => {});
  T['search: first results after tapping box'] = +((Date.now() - s0) / 1000).toFixed(1); T['search MB'] = +((bytes - b0) / 1e6).toFixed(2);
  // open a big state (California) from the search
  const s1 = Date.now(), b1 = bytes;
  await page.fill('#q', ''); await page.type('#q', 'California', { delay: 20 });
  await page.waitForSelector('#sugg .sopt', { timeout: 60000 }).catch(() => {});
  const i = await page.$$eval('#sugg .sopt', (os) => os.findIndex((o) => /^California$/i.test(o.querySelector('b')?.textContent.trim() || '')));
  if (i >= 0) {
    const done = page.waitForEvent('requestfinished', { predicate: (q) => /data\/CA\.json/.test(q.url()), timeout: 300000 }).catch(() => null);
    await page.click(`#sugg .sopt >> nth=${i}`);
    await done; await page.waitForLoadState('networkidle', { timeout: 120000 }).catch(() => {});
    T['open California'] = +((Date.now() - s1) / 1000).toFixed(1); T['California MB'] = +((bytes - b1) / 1e6).toFixed(2);
  } else T['open California'] = 'not in search';
  T['total MB'] = +(bytes / 1e6).toFixed(2);
  await ctx.close();
  return T;
}

(async () => {
  const browser = await chromium.launch({ executablePath: '/opt/pw-browsers/chromium-1243/chrome-linux64/chrome' });
  const out = {};
  for (const gzip of [true, false]) {
    const srv = await serve(gzip, gzip ? 8811 : 8812);
    for (const net of Object.keys(NETS)) for (const phone of [false, true]) {
      if (!phone && (net !== 'Wi-Fi (40 Mbps)' || process.env.PHONEONLY)) continue;   // desktops: Wi-Fi only
      const label = `${gzip ? 'compressed' : 'uncompressed'} | ${phone ? 'phone' : 'desktop'} | ${net}`;
      out[label] = await run(browser, `http://localhost:${gzip ? 8811 : 8812}`, net, phone);
      console.log(label, JSON.stringify(out[label]));
    }
    srv.close();
  }
  fs.writeFileSync('/home/claude/qa/speed.json', JSON.stringify(out, null, 1));
  await browser.close();
})();
