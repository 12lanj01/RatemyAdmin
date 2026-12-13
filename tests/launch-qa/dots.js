const { chromium } = require('playwright'); const fs = require('fs');
const SITE='/home/claude/ratemyadmin/site', NM='/home/claude/qa/node_modules';
const runtime = fs.readFileSync('/home/claude/qa/swarm/runtime.js','utf8');
(async()=>{const b=await chromium.launch({executablePath:'/opt/pw-browsers/chromium-1243/chrome-linux64/chrome'});
const p=await (await b.newContext({viewport:{width:1280,height:900}})).newPage();
await p.route(/d3@7/,r=>r.fulfill({path:NM+'/d3/dist/d3.min.js'}));await p.route(/topojson-client@/,r=>r.fulfill({path:NM+'/topojson-client/dist/topojson-client.min.js'}));await p.route(/fonts\./,r=>r.abort());
await p.route(/^http:\/\/site\.test\//,r=>r.fulfill({path:SITE+new URL(r.request().url()).pathname}));
await p.addInitScript(runtime+'\nwindow.__installRuntime("x",{});');
await p.goto('http://site.test/index.html');await p.waitForTimeout(2500);
const vis=()=>p.evaluate(()=>[...document.querySelectorAll('#map circle.dot')].filter(c=>c.style.display!=='none').length);
for(const st of ['06','04','56']){await p.selectOption('#st',st);await p.waitForTimeout(3500);console.log('state',st,'visible dots',await vis());}
await p.selectOption('#st','');await p.waitForTimeout(1500);console.log('All states: visible dots',await vis(),'of',await p.$$eval('#map circle.dot',c=>c.length));
await p.screenshot({path:'/home/claude/qa/dots-after.png'});await b.close();})();
