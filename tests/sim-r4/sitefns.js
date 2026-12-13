const normS=s=>String(s??"").normalize("NFD").replace(/[̀-ͯ]/g,"").toLowerCase().replace(/['’`.]/g,"").replace(/[^a-z0-9]+/g," ").trim();
const segOK=x=>String(x).replace(/[^A-Za-z0-9_\-.~:@+]/g,"");
function h53(str,seed){let h1=0xdeadbeef^seed,h2=0x41c6ce57^seed;for(let i=0;i<str.length;i++){const c=str.charCodeAt(i);h1=Math.imul(h1^c,2654435761);h2=Math.imul(h2^c,1597334677)}h1=Math.imul(h1^(h1>>>16),2246822507)^Math.imul(h2^(h2>>>13),3266489909);h2=Math.imul(h2^(h2>>>16),2246822507)^Math.imul(h1^(h1>>>13),3266489909);return(4294967296*(2097151&h2)+(h1>>>0)).toString(36)}
const HOLDALL="a check of every comment, switched on for now";
const MOD=[
  ["hold","an accusation of a crime or misconduct",/\b(arrest(ed)?|crim(e|inal)|illegal(ly)?|steal(s|ing)?|stole|theft|embezzl\w*|fraud\w*|brib\w*|kickbacks?|drunk|alcoholic|high on|li(e|ed|es|ar|ars)|lying|hung ?over|booze|drinks? (at|during|on|before)( the)? (work|school|lunch|job)|drinking (at|during|on)( the)? (work|school|lunch|job)|smell(s|ed|ing)? (of|like) (alcohol|booze|liquor|beer|weed|pot)|drugs?|dui|dwi|affair|cheat(s|ed|ing)? on|sexual(ly)?|harass\w*|assault\w*|abus(e|ed|ive|ing)|molest\w*|rap(e|ed|ist)|groom(ed|ing)|pedo\w*|inappropriate(ly)? (touch\w*|relationship|with (a )?students?)|fired for|lawsuit|su(e|ed|ing) (the|him|her|them)|police|investigat\w*|cover(ed)?[- ]up|racist|sexist|homophob\w*|discriminat\w*|retaliat\w*)\b/i],
  ["hold","details about health, family or private life",/\b(pregnan\w*|divorc\w*|cancer|rehab|mental(ly)? ill\w*|bipolar|depress(ed|ion)|anxiety|medicat\w*|diagnos\w*|disorder|his wife|her husband|their (wife|husband|spouse)|girlfriend|boyfriend|dating|religio\w*|church|mosque|synagogue|immigra\w*|fat|obese|ugly)\b/i],
  ["hold","threatening or violent language",/\b(kill(ed|ing)?|shoot\w*|guns?|bomb\w*|stab\w*|beat (him|her|them) up|hurt (him|her|them)|watch (your|his|her) back|should die|hope (he|she|they) dies?)\b/i],
  ["hold","slurs or hateful language",/\b(n[i1!]gg\w*|f[a@]gg?\w*|r[e3]tard\w*|tr[a@]nn(y|ies)|sp[i1]c|ch[i1]nk|k[i1]ke|wetback|dyke)\b/i],
  ["hold","profanity",/\b(f+u+c+k+\w*|f[- ]?(word|bomb)s?|swore|swear(s|ing)? at|cuss(ed|es|ing)?|sh[i1]t+\w*|bitch\w*|asshole\w*|bastard|cunt\w*|dick(head)?|piss(ed)? off|wtf|stfu|douche\w*|moron|idiot)\b/i],
  ["hold","something you didn't see yourself",/\b(i heard|heard that|rumou?rs?|people (say|said)|supposedly|allegedly|word is)\b/i],
];
function moderate(tx,a){
  const t=String(tx||"").trim(),out={act:"ok",why:[]};if(!t)return out;
  if(OPS.holdAll)out.why.push(["hold",HOLDALL]);
  if(/[\w.+-]+@[\w-]+\.[\w.]+/.test(t))out.why.push(["fix","an email address"]);
  if(/(\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}/.test(t))out.why.push(["fix","a phone number"]);
  if(/https?:\/\/|www\.|\b[\w-]+\.(com|org|net|edu|us|io|ly)\b/i.test(t))out.why.push(["fix","a link"]);
  if(/\b\d{2,6}\s+\w+(\s\w+)?\s(st|street|ave|avenue|rd|road|dr|drive|ln|lane|ct|court|blvd)\b/i.test(t))out.why.push(["fix","a street address"]);
  MOD.forEach(([k,label,rx])=>{if(rx.test(t))out.why.push([k,label])});
  // other people named: "Mr. Smith", or a First Last pair that isn't the person being rated
  const own=new Set(normS(a?.name||"").split(" "));
  const titled=[...t.matchAll(/\b(?:Mr|Mrs|Ms|Miss|Dr|Coach)\.?\s+([A-Z][a-z]+)/g)].map(m=>m[1].toLowerCase()).filter(n=>!own.has(n));
  const pairs=[...t.matchAll(/(?<![.!?]\s|^)\b([A-Z][a-z]{2,})\s([A-Z][a-z]{2,})\b/g)].filter(m=>!own.has(m[1].toLowerCase())&&!own.has(m[2].toLowerCase())&&!/^(High|Middle|Elementary|School|District|Board|Central|Office|Special|Education|Department|English|Math|Science|Social|Studies|Physical|Fine|Arts|New|North|South|East|West|Saint|Mount|Lake|Park|Valley|Spring|Fall|Winter|Summer|January|February|March|April|May|June|July|August|September|October|November|December|Monday|Tuesday|Wednesday|Thursday|Friday|The|This|That|Our|His|Her|Their)$/.test(m[1]));
  if(titled.length||pairs.length)out.why.push(["hold","another person's name"]);
  const letters=t.replace(/[^A-Za-z]/g,"");if(letters.length>40&&letters.replace(/[^A-Z]/g,"").length/letters.length>.6)out.why.push(["hold","all-caps shouting"]);
  if(/(.)\1{6,}/.test(t)||/(\b\w+\b)(\s+\1\b){3,}/i.test(t))out.why.push(["hold","repeated characters or words"]);
  out.act=out.why.some(w=>w[0]==="fix")?"fix":out.why.length?"hold":"ok";
  return out;
}

const OPS={holdAll:false};
const rkey=(abbr,did,name)=>segOK(`${abbr}~${did}~${normS(name).replace(/ /g,"-")}`).slice(0,180);
const ridFor=(uid,key)=>"r"+h53(uid+"|"+key,7)+h53(key+"|"+uid,11);
const inp=JSON.parse(require('fs').readFileSync(0,'utf8'));
const out=inp.map(q=>q.op==="mod"?moderate(q.tx,{name:q.name}):q.op==="rkey"?rkey(q.abbr,q.did,q.name):q.op==="rid"?ridFor(q.uid,q.key):q.op==="h53"?h53(q.s,q.seed):null);
process.stdout.write(JSON.stringify(out));
