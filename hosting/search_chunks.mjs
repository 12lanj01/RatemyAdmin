// Splits the national search files into small pieces that load as you type (Node only,
// so a deploy needs only Node). Same output: base.json (word list, nicknames, generic words, prefix -> file) and N.json.
//   node search_chunks.mjs <data_dir> <out_dir>
import fs from "node:fs";
import path from "node:path";

const STOP = new Set("dr mr mrs ms miss jr sr ii iii iv phd edd the of and".split(" "));
const GEN = [...new Set(`school schools elementary elem high middle academy district center charter county junior senior
community public city early learning intermediate isd cisd usd cusd sd csd ufsd for primary preparatory prep education
college area union unified consolidated independent regional township twp borough hs es at in a`.split(/\s+/))].sort();
const GENS = new Set(GEN);
const SPLIT_OVER = 300_000, FILE_TARGET = 150_000;
// same normalising as the page's normS()
const norm = (s) => String(s ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/['’`.]/g, "").replace(/[^a-z0-9]+/g, " ").trim();
const toks = (s) => norm(s).split(" ").filter((t) => t && !STOP.has(t));
const distinct = (ts) => { const d = ts.filter((t) => !GENS.has(t)); return d.length ? d : ts; };
const size = (rows) => Buffer.byteLength(JSON.stringify(rows));
const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

export function buildChunks(dataDir, outDir) {
  const O = JSON.parse(fs.readFileSync(path.join(dataDir, "search-places.json"), "utf8"));
  const P = JSON.parse(fs.readFileSync(path.join(dataDir, "search-people.json"), "utf8"));
  const org = new Map(O.o.map((o) => [`${o[2]}|${o[1]}|${o[3]}`, o[0]]));
  const docs = [];
  for (const o of O.o) docs.push([o, "o", distinct([...toks(o[0]), ...toks(o[4])])]);
  for (const p of P.p) {
    const name = p[3] >= 0 ? org.get(`${p[2]}|0|${p[3]}`) : org.get(`${p[2]}|1|${p[4]}`);
    docs.push([[...p, name || ""], "p", distinct(toks(p[0]))]);
  }
  const vocab = [...new Set(docs.flatMap((d) => d[2]))].sort(cmp);
  const by2 = new Map();
  docs.forEach(([, , ws], i) => { for (const k of new Set(ws.map((t) => t.slice(0, 2)))) (by2.get(k) || by2.set(k, []).get(k)).push(i); });
  const split = new Set([...by2].filter(([, ids]) => size(ids.map((i) => docs[i][0])) > SPLIT_OVER).map(([k]) => k));
  const key = (t) => (split.has(t.slice(0, 2)) && t.length >= 3 ? t.slice(0, 3) : t.slice(0, 2));
  const pieces = new Map();
  docs.forEach(([, , ws], i) => { for (const t of ws) { const k = key(t); (pieces.get(k) || pieces.set(k, new Set()).get(k)).add(i); } });

  fs.mkdirSync(outDir, { recursive: true });
  for (const f of fs.readdirSync(outDir)) if (/^(\d+|base)\.json$/.test(f)) fs.rmSync(path.join(outDir, f));
  const manifest = {}, files = [];
  let cur = new Set(), curSize = 0;
  const flush = () => {
    if (!cur.size) return;
    const ids = [...cur].sort((a, b) => a - b);
    const body = { o: ids.filter((i) => docs[i][1] === "o").map((i) => docs[i][0]), p: ids.filter((i) => docs[i][1] === "p").map((i) => docs[i][0]) };
    fs.writeFileSync(path.join(outDir, `${files.length}.json`), JSON.stringify(body));
    files.push(size(body)); cur = new Set(); curSize = 0;
  };
  for (const k of [...pieces.keys()].sort(cmp)) {
    const ids = pieces.get(k), s = size([...ids].map((i) => docs[i][0]));
    if (cur.size && curSize + s > FILE_TARGET) flush();
    for (const i of ids) cur.add(i);
    curSize += s; manifest[k] = files.length;
  }
  flush();
  fs.writeFileSync(path.join(outDir, "base.json"), JSON.stringify({ v: vocab, nick: O.nick, gen: GEN, m: manifest, asOf: O.asOf ?? null }));
  console.log(`search pieces: ${files.length} files (largest ${Math.round(Math.max(...files) / 1024)} KB), ${vocab.length.toLocaleString()} words`);
}

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(new URL(import.meta.url).pathname)) buildChunks(process.argv[2], process.argv[3]);
