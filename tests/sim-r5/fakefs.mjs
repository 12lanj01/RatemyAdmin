// A tiny stand-in for the Firestore REST API, enough for moderator/fsdb.mjs (list, get, runQuery, commit, delete).
// Used to stress-test the Daily moderator without touching the real site.
//
//   node fakefs.mjs <seed.json> <state.json> [port]
//   seed.json:  {"<doc path>": {plain JSON data}, ...}
//   state.json: written after every change, same shape plus "__versions"
// Then run fsdb.mjs with FIRESTORE_EMULATOR_HOST=127.0.0.1:<port> FIRESTORE_PROJECT=demo-rmsa.
import http from "node:http";
import fs from "node:fs";

const [seedFile, stateFile, port = "8089"] = process.argv.slice(2);
const docs = new Map();   // path -> {data, t}
let clock = Date.parse("2026-12-16T12:00:00Z");
const tick = () => new Date((clock += 1000)).toISOString().replace("Z", "000Z");
for (const [p, d] of Object.entries(JSON.parse(fs.readFileSync(seedFile, "utf8")))) docs.set(p, { data: d, t: tick() });
const save = () => fs.writeFileSync(stateFile, JSON.stringify({ ...Object.fromEntries([...docs].map(([p, x]) => [p, x.data])),
  __versions: Object.fromEntries([...docs].map(([p, x]) => [p, x.t])) }, null, 1));
save();

const enc = (v) => v === null || v === undefined ? { nullValue: null }
  : typeof v === "boolean" ? { booleanValue: v }
  : typeof v === "number" ? (Number.isInteger(v) ? { integerValue: String(v) } : { doubleValue: v })
  : typeof v === "string" ? { stringValue: v }
  : Array.isArray(v) ? { arrayValue: { values: v.map(enc) } }
  : { mapValue: { fields: Object.fromEntries(Object.entries(v).map(([k, x]) => [k, enc(x)])) } };
const dec = (v) => "nullValue" in v ? null : "booleanValue" in v ? v.booleanValue : "integerValue" in v ? Number(v.integerValue)
  : "doubleValue" in v ? v.doubleValue : "stringValue" in v ? v.stringValue : "timestampValue" in v ? v.timestampValue
  : "arrayValue" in v ? (v.arrayValue.values || []).map(dec) : "mapValue" in v ? decF(v.mapValue.fields) : null;
const decF = (f = {}) => Object.fromEntries(Object.entries(f).map(([k, x]) => [k, dec(x)]));
const PFX = "projects/demo-rmsa/databases/(default)/documents/";
const asDoc = (p, x) => ({ name: PFX + p, fields: enc(x.data).mapValue.fields, updateTime: x.t, createTime: x.t });
const children = (parent) => [...docs].filter(([p]) => { const i = p.lastIndexOf("/"); return p.slice(0, i) === parent; });

function send(res, code, body) { res.writeHead(code, { "content-type": "application/json" }); res.end(JSON.stringify(body)); }

http.createServer((req, res) => {
  let body = "";
  req.on("data", (c) => (body += c));
  req.on("end", () => {
    try {
      const url = new URL(req.url, "http://x");
      const m = url.pathname.match(/^\/v1\/projects\/[^/]+\/databases\/\(default\)\/documents(?:\/(.*)|(:\w+))?$/);
      if (!m) return send(res, 404, { error: "bad path " + url.pathname });
      let rest = m[1] ? m[1].split("/").map(decodeURIComponent).join("/") : (m[2] || "");
      if (req.method === "POST" && /:commit$/.test(url.pathname) || (req.method === "POST" && rest === "" && /documents:commit$/.test(url.pathname))) {
        const { writes } = JSON.parse(body);
        const out = [];
        for (const w of writes) {
          const p = w.update.name.split("/documents/")[1];
          const cur = docs.get(p);
          const pre = w.currentDocument;
          if (pre && "exists" in pre && pre.exists === false && cur) return send(res, 409, { error: { status: "FAILED_PRECONDITION", message: "exists" } });
          if (pre && pre.updateTime && (!cur || cur.t !== pre.updateTime)) return send(res, 409, { error: { status: "FAILED_PRECONDITION", message: "version" } });
          const fields = decF(w.update.fields);
          let data;
          if (w.updateMask) {
            data = { ...(cur ? cur.data : {}) };
            for (const fp of w.updateMask.fieldPaths) { const k = fp.replace(/^`|`$/g, "").replace(/\\(.)/g, "$1"); if (k in fields) data[k] = fields[k]; else delete data[k]; }
          } else data = fields;
          const t = tick();
          docs.set(p, { data, t });
          out.push({ updateTime: t });
        }
        save();
        return send(res, 200, { writeResults: out, commitTime: out[0]?.updateTime });
      }
      if (req.method === "POST" && /:runQuery$/.test(url.pathname)) {
        const parent = rest.replace(/:runQuery$/, "").replace(/^:$/, "");
        const q = JSON.parse(body).structuredQuery;
        const col = (parent ? parent + "/" : "") + q.from[0].collectionId;
        const f = q.where?.fieldFilter;
        const want = f ? JSON.stringify(dec(f.value)) : null;
        const hits = children(col).filter(([, x]) => !f || JSON.stringify(x.data[f.field.fieldPath]) === want);
        return send(res, 200, hits.length ? hits.map(([p, x]) => ({ document: asDoc(p, x), readTime: x.t })) : [{ readTime: tick() }]);
      }
      const parts = rest.split("/").filter(Boolean);
      if (req.method === "GET" && parts.length % 2 === 1) return send(res, 200, { documents: children(rest).map(([p, x]) => asDoc(p, x)) });
      if (req.method === "GET") { const x = docs.get(rest); return x ? send(res, 200, asDoc(rest, x)) : send(res, 404, { error: { status: "NOT_FOUND" } }); }
      if (req.method === "DELETE") { docs.delete(rest); save(); return send(res, 200, {}); }
      send(res, 400, { error: "unsupported " + req.method + " " + url.pathname });
    } catch (e) { send(res, 500, { error: String(e) }); }
  });
}).listen(+port, "127.0.0.1", () => console.log("fake firestore on", port));
