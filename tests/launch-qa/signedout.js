const { chromium, devices } = require('playwright'); const fs = require('fs');
const SITE='/home/claude/ratemyadmin/site', NM='/home/claude/qa/node_modules';
const MODES = {
  'signed out on Claude': `window.claude={use:async(k)=>null};`,
  'plain web host (no Claude)': ``,
};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{const b=await chromium.launch({executablePath:'/opt/pw-browsers/chromium-1243/chrome-linux64/chrome'});
 for(const [mode,init] of Object.entries(MODES)){
  const ctx=await b.newContext(devices['iPhone 13']);const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));
  await p.route(/d3@7/,r=>r.fulfill({path:NM+'/d3/dist/d3.min.js'}));await p.route(/topojson-client@/,r=>r.fulfill({path:NM+'/topojson-client/dist/topojson-client.min.js'}));await p.route(/fonts\./,r=>r.abort());
  await p.route(/^http:\/\/site\.test\//,r=>{const f=SITE+new URL(r.request().url()).pathname;if(f.endsWith('index.html'))return r.fulfill({contentType:'text/html',body:fs.readFileSync(f,'utf8').replace('<head>','<head><meta name=viewport content="width=device-width,initial-scale=1">')});r.fulfill({path:f})});
  if(init)await p.addInitScript(init);
  const R={mode};const toast=async()=>(await p.$$eval('.toast',t=>t.map(x=>x.textContent.trim()))).join(' | ');
  await p.goto('http://site.test/index.html#p/34/NJ~3400750~maria-engeleit');await sleep(4000);
  R.personPage=(await p.textContent('#personPage')).replace(/\s+/g,' ').slice(0,260);
  await p.screenshot({path:`/home/claude/qa/signedout-${mode.split(' ')[0]}-person.png`});
  await p.click('#personPage [data-rate]').catch(e=>R.rateClickErr=e.message.slice(0,80));await sleep(800);
  R.rateDialogOpened=await p.$eval('#rateDlg',d=>d.open).catch(()=>null);R.toastAfterRate=await toast();
  await p.screenshot({path:`/home/claude/qa/signedout-${mode.split(' ')[0]}-rate.png`});
  if(R.rateDialogOpened){await p.check('#rateDlg input[name=rel][value="0"]',{force:true});await p.check('#rateDlg input[name=o][value="4"]',{force:true});await p.click('#rateDlg button[type=submit]');await sleep(900);R.afterSubmit={open:await p.$eval('#rateDlg',d=>d.open),err:(await p.textContent('#rerr').catch(()=>'')).trim(),toast:await toast()};}
  await p.goto('http://site.test/index.html#d/34/3400750');await sleep(2500);
  await p.click('.dtop [data-add-d]').catch(e=>R.addErr=e.message.slice(0,80));await sleep(700);R.addDialogOpened=await p.$eval('#addDlg',d=>d.open).catch(()=>null);R.toastAfterAdd=await toast();
  await p.goto('http://site.test/index.html#contact');await sleep(1500);
  const f=await p.$('#pageBody form');if(f){await p.fill('#pageBody textarea','Test message').catch(()=>{});await p.click('#pageBody form button[type=submit]').catch(()=>{});await sleep(600);R.contact=(await p.textContent('#ctErr').catch(()=>'')).trim();}
  await p.goto('http://site.test/index.html#console');await sleep(1500);R.console=(await p.textContent('#vConsole').catch(()=>'')).replace(/\s+/g,' ').slice(0,160);
  await p.goto('http://site.test/index.html#me');await sleep(1500);R.me=(await p.textContent('#vMe').catch(()=>'')).replace(/\s+/g,' ').slice(0,160);
  R.pageErrors=errs;console.log(JSON.stringify(R,null,1));await ctx.close();}
 await b.close();})();
