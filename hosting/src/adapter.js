// Firebase stand-in for the Claude artifact runtime. The page calls window.claude.use("db" | "user" | "downloads")
// exactly as it does inside Claude; this file answers those calls with Firestore and Firebase Auth instead.
// Built into public/fb/fb.js by build.mjs and loaded before the page's own script.
import { initializeApp } from "firebase/app";
import {
  getAuth, onAuthStateChanged, signInAnonymously, GoogleAuthProvider, linkWithPopup, signInWithPopup,
  signInWithCredential, signOut, connectAuthEmulator, signInWithEmailAndPassword,
} from "firebase/auth";
import {
  initializeFirestore, connectFirestoreEmulator, doc, collection, query, where, getDoc, getDocs, setDoc,
  updateDoc, deleteDoc, onSnapshot, deleteField, FieldPath,
} from "firebase/firestore";
import { sha256hex } from "./sha256.js";

const LOCAL = /^(localhost|127\.0\.0\.1)$/.test(location.hostname);

// ---- start-up: config comes from Firebase Hosting's own /__/firebase/init.json, so nothing about the project lives in the repo
const boot = (async () => {
  let cfg = window.RMSA_FB_CONFIG;
  if (!cfg) {
    try { cfg = await (await fetch("/__/firebase/init.json")).json(); } catch (e) { cfg = null; }
  }
  if (!cfg && LOCAL) cfg = { apiKey: "demo-key", projectId: "demo-rmsa", authDomain: "localhost" };
  if (!cfg) throw new Error("no Firebase config");
  const app = initializeApp(cfg);
  const auth = getAuth(app);
  const db = initializeFirestore(app, { ignoreUndefinedProperties: true });
  // A second connection that never signs in: ratings, reports and held comments go through it, so those writes
  // carry no account at all, even for a visitor who is signed in for something else.
  const rater = initializeApp(cfg, "rater");
  const adb = initializeFirestore(rater, { ignoreUndefinedProperties: true });
  if (LOCAL && cfg.projectId.startsWith("demo-")) {
    connectAuthEmulator(auth, "http://127.0.0.1:9099", { disableWarnings: true });
    connectFirestoreEmulator(db, "127.0.0.1", 8080);
    connectFirestoreEmulator(adb, "127.0.0.1", 8080);
  }
  // local emulator only: tests sign in as a non-anonymous user (the Google popup needs Google's servers)
  const testLogin = LOCAL && cfg.projectId.startsWith("demo-") && localStorage.getItem("rmsaTestLogin");
  if (testLogin) await signInWithEmailAndPassword(auth, testLogin, "test-password");
  // Visitors are not signed in. Someone who already has a sign-in on this browser (the owner, a verified
  // administrator, or a visitor who once sent a message) keeps it; everyone else gets an anonymous id only when
  // they send a message, a correction or a claim (userApi.ensure below). Rating never needs one.
  const user = await new Promise((res) => { const off = onAuthStateChanged(auth, (u) => { off(); res(u); }); });
  return { app, auth, db, adb, user };
})();
boot.catch((e) => console.error("Firebase start-up failed", e));

// ---- the artifact database API on top of Firestore
const code = (e) => {   // the page reads e.code the way the artifact runtime spelled it
  const c = String(e?.code || "").replace(/^firestore\//, "");
  const map = { "permission-denied": "permission_denied", "not-found": "not_found", "resource-exhausted": "quota_exceeded", "invalid-argument": "invalid_argument" };
  const err = new Error(e?.message || String(e)); err.code = map[c] || c || "unknown"; err.cause = e; return err;
};
const isObj = (x) => x && typeof x === "object" && !Array.isArray(x) && !(x instanceof Date);
const isRatings = (path) => /^ratings\/[^/]+$/.test(path);
// ratings and held comments travel on the connection with no account, except for the owner, who moderates them
const anonPath = (path) => /^(ratings|pending|daylog)(\/|$)/.test(path);
const dbFor = async (path) => { const b = await boot; return anonPath(path) && !(await isOwnerP()) ? b.adb : b.db; };

// Reports are stored per reporter (rp.{reporter}.{comment}) so the access rules can check that a visitor only touches
// their own entry; the page sees them the other way round (rp.{comment}.{reporter}), as before.
const flipRp = (rp) => {
  const out = {};
  if (!isObj(rp)) return out;
  for (const [a, inner] of Object.entries(rp)) if (isObj(inner)) for (const [b, v] of Object.entries(inner)) (out[b] ||= {})[a] = v;
  return out;
};
const readData = (path, data) => (data && isRatings(path) && data.rp ? { ...data, rp: flipRp(data.rp) } : data);
const writeData = (path, data) => (data && isRatings(path) && data.rp ? { ...data, rp: flipRp(data.rp) } : data);

// artifact update() merges nested objects and deletes on null; Firestore needs that spelled out as field paths
function flatten(obj, pre = [], out = []) {
  for (const [k, v] of Object.entries(obj)) {
    const p = [...pre, k];
    if (v === null) out.push(new FieldPath(...p), deleteField());
    else if (isObj(v)) { if (Object.keys(v).length) flatten(v, p, out); }
    else out.push(new FieldPath(...p), v);
  }
  return out;
}
// set() replaces the document; nulls inside it simply mean "not there"
const dropNulls = (o) => (isObj(o) ? Object.fromEntries(Object.entries(o).filter(([, v]) => v !== null).map(([k, v]) => [k, dropNulls(v)])) : o);

const snapDoc = (path, s) => ({ id: s.id, exists: s.exists(), data: () => (s.exists() ? readData(path, s.data()) : undefined) });
const snapQuery = (col, qs) => { const docs = qs.docs.map((d) => snapDoc(`${col}/${d.id}`, d)); return { docs, size: docs.length, empty: !docs.length }; };

function docApi(path) {
  const ref = async () => doc(await dbFor(path), path);
  return {
    id: path.split("/").pop(),
    get: async () => { try { return snapDoc(path, await getDoc(await ref())); } catch (e) { throw code(e); } },
    set: async (d) => { try { await setDoc(await ref(), dropNulls(writeData(path, d))); } catch (e) { throw code(e); } },
    update: async (d) => {
      try { const f = flatten(writeData(path, d)); if (f.length) await updateDoc(await ref(), ...f); } catch (e) { throw code(e); }
    },
    delete: async () => { try { await deleteDoc(await ref()); } catch (e) { throw code(e); } },
    onSnapshot: (cb, onErr) => {
      let un = null, stop = false;
      ref().then((r) => { if (!stop) un = onSnapshot(r, (s) => cb(snapDoc(path, s)), (e) => onErr?.(code(e))); }).catch((e) => onErr?.(code(e)));
      return () => { stop = true; un?.(); };
    },
  };
}
function queryApi(col, filters = []) {
  const q = async () => query(collection(await dbFor(col), col), ...filters.map(([f, op, v]) => where(f, op, v)));
  return {
    where: (f, op, v) => queryApi(col, [...filters, [f, op, v]]),
    get: async () => { try { return snapQuery(col, await getDocs(await q())); } catch (e) { throw code(e); } },
    onSnapshot: (cb, onErr) => {
      let un = null, stop = false;
      q().then((r) => { if (!stop) un = onSnapshot(r, (s) => cb(snapQuery(col, s)), (e) => onErr?.(code(e))); }).catch((e) => onErr?.(code(e)));
      return () => { stop = true; un?.(); };
    },
  };
}
const dbApi = {
  collection: (col) => Object.assign(queryApi(col), { doc: (id) => docApi(`${col}/${id}`) }),
  doc: (path) => docApi(path),
};

// ---- who is here. The owner is whoever the access rules let read opsnotes/ (rules carry the owner's id, set at deploy).
let ownerP = null, uidNow = null;
function isOwnerP() {
  return (ownerP ||= boot.then(async ({ db, user }) => {
    if (!user || user.isAnonymous) return false;
    try { await getDoc(doc(db, "opsnotes/site")); return true; } catch (e) { return false; }
  }));
}
const userApi = {
  id: async () => uidNow ?? (uidNow = (await boot).user?.uid ?? null),   // null until the visitor needs an id
  ensure: async () => {   // an anonymous id, made only when a visitor sends us something
    const { auth } = await boot;
    if (!auth.currentUser) await signInAnonymously(auth);
    return (uidNow = auth.currentUser.uid);
  },
  isOwner: isOwnerP,
  can: async () => true,
  signedIn: async () => { const u = (await boot).user; return !!u && !u.isAnonymous; },
};

// ---- the backup button: save a file in the browser
const downloadsApi = {
  save: async ({ filename, data }) => {
    const url = URL.createObjectURL(new Blob([data], { type: "application/json" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: filename || "download.json" });
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 5000);
  },
};

window.claude = {
  use: async (what) => {
    if (what === "db") { try { await boot; return dbApi; } catch (e) { return null; } }
    if (what === "user") { try { await boot; return userApi; } catch (e) { return null; } }
    if (what === "downloads") return downloadsApi;
    return null;
  },
};

// ---- sign-in for the owner and for verified administrators who want their profile on more than one device.
// Visit #signin: the browser's anonymous id is upgraded to a Google sign-in (same id, so nothing is lost).
// If that Google account is already linked, this browser switches to it. #signout returns to a fresh anonymous id.
async function onHash() {
  const h = location.hash;
  if (h !== "#signin" && h !== "#signout") return;
  history.replaceState(null, "", location.pathname + location.search);
  const { auth } = await boot;
  try {
    if (h === "#signout") { await signOut(auth); location.reload(); return; }
    const provider = new GoogleAuthProvider();
    provider.setCustomParameters({ prompt: "select_account" });
    if (auth.currentUser?.isAnonymous) {
      try { await linkWithPopup(auth.currentUser, provider); }
      catch (e) {
        if (e.code !== "auth/credential-already-in-use") throw e;
        await signInWithCredential(auth, GoogleAuthProvider.credentialFromError(e));
      }
    } else await signInWithPopup(auth, provider);
    location.reload();
  } catch (e) { console.error(e); alert("Sign-in didn't finish: " + (e.code || e.message)); }
}
addEventListener("hashchange", onHash);
onHash();

window.RMSA_FB = { sha: (s) => sha256hex(s) };
