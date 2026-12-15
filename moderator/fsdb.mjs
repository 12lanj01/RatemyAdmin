#!/usr/bin/env node
// Firestore access for the Daily moderator on the Firebase site (no packages needed; Node 18+).
// Same shapes the page and the old artifact database used, so DAILY_MODERATOR.md's queues read the same.
//
//   node fsdb.mjs list  <collection>                       -> [{id, version, data}]   (collection may be nested: held/<uid>/items)
//   node fsdb.mjs get   <doc path>                          -> {exists, version, data}
//   node fsdb.mjs query <collection> <field> <json value>   -> documents where field == value
//   node fsdb.mjs set    <doc path> <json file|-> [--if-version V|new]   replace the whole document
//   node fsdb.mjs update <doc path> <json file|-> [--if-version V]       replace only the top-level fields given
//   node fsdb.mjs delete <doc path>                                       delete one document (used for daylog/ only)
//
// Credentials: FIREBASE_SA_JSON (the service account key's JSON text) or FIREBASE_SA_FILE (its path).
// The key should belong to a service account with only the "Cloud Datastore User" role.
// Local testing: set FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 and FIRESTORE_PROJECT=demo-rmsa.
import crypto from "node:crypto";
import fs from "node:fs";

const EMU = process.env.FIRESTORE_EMULATOR_HOST;
let sa = null;
if (!EMU) {
  const raw = process.env.FIREBASE_SA_JSON || (process.env.FIREBASE_SA_FILE && fs.readFileSync(process.env.FIREBASE_SA_FILE, "utf8"));
  if (!raw) die("No credentials: set FIREBASE_SA_JSON or FIREBASE_SA_FILE.");
  // tolerate the key pasted with surrounding quotes or with real line breaks inside it
  const t = raw.trim().replace(/^'([\s\S]*)'$/, "$1");
  try { sa = JSON.parse(t); } catch { try { sa = JSON.parse(t.replace(/\r?\n/g, "\\n")); } catch { die("FIREBASE_SA_JSON isn't valid JSON."); } }
  if (sa.private_key) sa.private_key = sa.private_key.replace(/\\n/g, "\n");
}
const PROJECT = process.env.FIRESTORE_PROJECT || sa?.project_id;
const BASE = `${EMU ? `http://${EMU}` : "https://firestore.googleapis.com"}/v1/projects/${PROJECT}/databases/(default)/documents`;
function die(m) { console.error(m); process.exit(1); }

let token = null;
async function auth() {
  if (EMU) return "Bearer owner";
  if (token) return token;
  const b64 = (o) => Buffer.from(typeof o === "string" ? o : JSON.stringify(o)).toString("base64url");
  const now = Math.floor(Date.now() / 1000);
  const body = `${b64({ alg: "RS256", typ: "JWT" })}.${b64({ iss: sa.client_email, scope: "https://www.googleapis.com/auth/datastore", aud: "https://oauth2.googleapis.com/token", iat: now, exp: now + 3600 })}`;
  const jwt = `${body}.${crypto.createSign("RSA-SHA256").update(body).sign(sa.private_key, "base64url")}`;
  const r = await fetch("https://oauth2.googleapis.com/token", { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ grant_type: "urn:ietf:params:oauth:grant-type:jwt-bearer", assertion: jwt }) });
  const j = await r.json();
  if (!j.access_token) die("Sign-in failed: " + JSON.stringify(j));
  return (token = "Bearer " + j.access_token);
}
async function call(url, opts = {}) {
  const r = await fetch(url, { ...opts, headers: { authorization: await auth(), "content-type": "application/json", ...(opts.headers || {}) } });
  const t = await r.text();
  if (!r.ok) { const e = new Error(`${r.status} ${t.slice(0, 500)}`); e.status = r.status; throw e; }
  return t ? JSON.parse(t) : {};
}

// ---- Firestore typed values <-> plain JSON
const enc = (v) => v === null || v === undefined ? { nullValue: null }
  : typeof v === "boolean" ? { booleanValue: v }
  : typeof v === "number" ? (Number.isInteger(v) ? { integerValue: String(v) } : { doubleValue: v })
  : typeof v === "string" ? { stringValue: v }
  : Array.isArray(v) ? { arrayValue: { values: v.map(enc) } }
  : { mapValue: { fields: Object.fromEntries(Object.entries(v).map(([k, x]) => [k, enc(x)])) } };
const dec = (v) => "nullValue" in v ? null : "booleanValue" in v ? v.booleanValue : "integerValue" in v ? Number(v.integerValue)
  : "doubleValue" in v ? v.doubleValue : "stringValue" in v ? v.stringValue : "timestampValue" in v ? v.timestampValue
  : "arrayValue" in v ? (v.arrayValue.values || []).map(dec) : "mapValue" in v ? decFields(v.mapValue.fields) : null;
const decFields = (f = {}) => Object.fromEntries(Object.entries(f).map(([k, x]) => [k, dec(x)]));

// reports are stored per reporter (rp.<reporter>.<comment>) for the access rules; show them per comment, as the page does
const isRatings = (p) => /^ratings\/[^/]+$/.test(p);
const flip = (rp) => { const o = {}; for (const [a, m] of Object.entries(rp || {})) if (m && typeof m === "object") for (const [b, v] of Object.entries(m)) (o[b] ||= {})[a] = v; return o; };
const view = (p, d) => (isRatings(p) && d.rp ? { ...d, rp: flip(d.rp) } : d);
const store = view;   // flipping is its own inverse

const rel = (name) => name.split("/documents/")[1];
const out = (doc) => { const p = rel(doc.name); return { id: p.split("/").pop(), path: p, version: doc.updateTime, data: view(p, decFields(doc.fields)) }; };
const seg = (p) => p.split("/").map(encodeURIComponent).join("/");

async function list(col) {
  const docs = []; let page = "";
  do {
    const j = await call(`${BASE}/${seg(col)}?pageSize=300${page ? "&pageToken=" + encodeURIComponent(page) : ""}`);
    (j.documents || []).forEach((d) => docs.push(out(d))); page = j.nextPageToken || "";
  } while (page);
  return docs;
}
async function get(p) {
  try { const d = await call(`${BASE}/${seg(p)}`); return { exists: true, ...out(d) }; }
  catch (e) { if (e.status === 404) return { exists: false, path: p, version: null, data: null }; throw e; }
}
async function query(col, field, value) {
  const parts = col.split("/"), id = parts.pop(), parent = parts.length ? `${BASE}/${seg(parts.join("/"))}` : BASE;
  const j = await call(`${parent}:runQuery`, { method: "POST", body: JSON.stringify({ structuredQuery: {
    from: [{ collectionId: id }], where: { fieldFilter: { field: { fieldPath: field }, op: "EQUAL", value: enc(value) } } } }) });
  return j.filter((x) => x.document).map((x) => out(x.document));
}
async function write(p, data, ifVersion, mask) {
  const pre = ifVersion === "new" ? { exists: false } : ifVersion ? { updateTime: ifVersion } : undefined;
  const w = { update: { name: `projects/${PROJECT}/databases/(default)/documents/${p}`, fields: enc(store(p, data)).mapValue.fields } };
  if (mask) w.updateMask = { fieldPaths: mask.map((k) => "`" + k.replace(/[`\\]/g, "\\$&") + "`") };
  if (pre) w.currentDocument = pre;
  const j = await call(`${BASE.replace(/\/documents$/, "")}/documents:commit`, { method: "POST", body: JSON.stringify({ writes: [w] }) });
  return { ok: true, path: p, version: j.writeResults?.[0]?.updateTime || null };
}

async function del(p) {
  if (!/^daylog\/[^/]+$/.test(p)) throw new Error("delete is only for daylog/<id> documents");
  await call(`${BASE}/${seg(p)}`, { method: "DELETE" });
  return { ok: true, path: p, deleted: true };
}

const [cmd, a, b, c, ...rest] = process.argv.slice(2);
const flag = (n) => { const all = [b, c, ...rest]; const i = all.indexOf(n); return i >= 0 ? all[i + 1] : undefined; };
const readJson = (src) => JSON.parse(src === "-" ? fs.readFileSync(0, "utf8") : fs.readFileSync(src, "utf8"));
try {
  let r;
  if (cmd === "list") r = await list(a);
  else if (cmd === "get") r = await get(a);
  else if (cmd === "query") r = await query(a, b, JSON.parse(c));
  else if (cmd === "set") r = await write(a, readJson(b), flag("--if-version"));
  else if (cmd === "update") { const d = readJson(b); r = await write(a, d, flag("--if-version"), Object.keys(d)); }
  else if (cmd === "delete") r = await del(a);
  else die("usage: list|get|query|set|update|delete (see the top of this file)");
  console.log(JSON.stringify(r, null, 1));
} catch (e) {
  die(e.status === 409 || /FAILED_PRECONDITION/.test(e.message) ? "VERSION_CONFLICT: the document changed since you read it. Read it again and redo this change." : String(e.message || e));
}
