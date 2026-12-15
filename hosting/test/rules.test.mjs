// Access-rule tests, run against the Firestore emulator:  npm test
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import crypto from "node:crypto";
import { initializeTestEnvironment, assertSucceeds, assertFails } from "@firebase/rules-unit-testing";
import { doc, getDoc, getDocs, setDoc, updateDoc, deleteDoc, deleteField, FieldPath, collection, Timestamp } from "firebase/firestore";

const OWNER = "ownerUid12345";
let env;
const rid = (uid, key) => "r" + crypto.createHash("sha256").update(uid + "|" + key).digest("hex");
const KEY = "NJ~3401470~test-person";
const entry = { o: 4, d: [4, 0, 0, 0, 0], rel: 0, tx: "Clear and fair.", pend: false, yr: "2025-26", at: "2026-12" };
const meta = { dk: "NJ~3401470", name: "Test Person", title: "Principal", st: "NJ", where: "Test School" };

before(async () => {
  const rules = fs.readFileSync(new URL("../firestore.rules", import.meta.url), "utf8").replaceAll("__OWNER_UID__", OWNER);
  env = await initializeTestEnvironment({ projectId: "demo-rmsa", firestore: { rules, host: "127.0.0.1", port: 8080 } });
});
after(async () => { await env?.cleanup(); });
const as = (uid) => (uid ? env.authenticatedContext(uid) : env.unauthenticatedContext()).firestore();

test("old sign-in-based ids are refused", async () => {
  await env.clearFirestore();
  const a = as("alice");
  await assertFails(setDoc(doc(a, "ratings", KEY), { ...meta, r: { [rid("alice", KEY)]: entry } }));
  await assertFails(setDoc(doc(as(null), "ratings", "NJ~1~x"), { ...meta, r: {} }));
  await assertSucceeds(getDoc(doc(as(null), "ratings", KEY)));
});

test("private inboxes: only the sender and the owner", async () => {
  await env.clearFirestore();
  const a = as("alice"), b = as("bob"), o = as(OWNER);
  await assertFails(setDoc(doc(a, "held/alice"), { at: "x" }));
  await assertFails(setDoc(doc(a, "held/alice/items/i1"), { status: "pending", at: "x" }));
  await assertSucceeds(getDocs(collection(o, "held")));
  for (const c of ["suggestions", "contact"]) {
    await assertSucceeds(setDoc(doc(a, `${c}/alice`), { at: "x" }));
    await assertSucceeds(setDoc(doc(a, `${c}/alice/items/i1`), { status: "pending", at: "x" }));
    await assertFails(getDoc(doc(b, `${c}/alice/items/i1`)));
    await assertFails(setDoc(doc(b, `${c}/alice/items/i2`), { status: "pending" }));
    await assertSucceeds(getDoc(doc(o, `${c}/alice/items/i1`)));
    await assertSucceeds(updateDoc(doc(o, `${c}/alice/items/i1`), { status: "done" }));
  }
  await assertSucceeds(setDoc(doc(a, "claims/alice"), { kind: "claim", key: KEY, email: "a@b.org", status: "pending", entered: "" }));
  await assertFails(updateDoc(doc(a, "claims/alice"), { status: "approved" }));
  await assertSucceeds(updateDoc(doc(a, "claims/alice"), { entered: "123456" }));
  await assertFails(getDoc(doc(b, "claims/alice")));
  await assertFails(getDoc(doc(a, "opsnotes/site")));
  await assertSucceeds(getDoc(doc(o, "opsnotes/site")));
  await assertFails(setDoc(doc(a, "ops/site"), { x: 1 }));
  await assertSucceeds(getDoc(doc(a, "ops/site")));
  await assertFails(setDoc(doc(a, "verified", KEY), { uid: "alice", fips: "34" }));
});

test("profiles and replies only for the verified person", async () => {
  await env.clearFirestore();
  const a = as("alice"), b = as("bob"), o = as(OWNER);
  await assertFails(setDoc(doc(a, "profiles/alice"), { key: KEY, intro: "hi" }));
  await assertSucceeds(setDoc(doc(o, "verified", KEY), { uid: "alice", fips: "34" }));
  await assertSucceeds(setDoc(doc(a, "profiles/alice"), { key: KEY, title: "Principal", since: "2019", intro: "hi", left: false, at: "x" }));
  await assertFails(setDoc(doc(b, "profiles/bob"), { key: KEY, intro: "hi" }));
  await assertSucceeds(setDoc(doc(a, "replies/alice/items/x1"), { key: KEY, rid: "r1", tx: "Thanks", at: "x" }));
  await assertSucceeds(getDoc(doc(as(null), "replies/alice/items/x1")));
  await assertFails(setDoc(doc(b, "replies/alice/items/x2"), { key: KEY, rid: "r1", tx: "x" }));
  await assertSucceeds(env.withSecurityRulesDisabled(async () => {}));
});

test("rid hash matches the page's", async () => {
  const { sha256hex } = await import("../src/sha256.js");
  assert.equal("r" + sha256hex("alice|" + KEY), rid("alice", KEY));
});

// ---- v2 ratings: filed under a secret only the rater's browser holds; changes need the commitment's preimage
const H = (s) => crypto.createHash("sha256").update(s).digest("hex");
const vid = (sec, key) => "v" + H(sec + "|" + key);
const pOf = (sec, key, n) => H(sec + "|" + key + "|" + n);
const vEntry = (sec, key, n, extra = {}) => ({ ...entry, n, c: H(pOf(sec, key, n)), ...extra });

test("ratings need no sign-in; only the secret's holder can change or withdraw one", async () => {
  await env.clearFirestore();
  const a = as(null), b = as(null), S = "s".repeat(64), k = vid(S, KEY);
  // create with w naming the entry; no proof on create
  await assertSucceeds(setDoc(doc(a, "ratings", KEY), { ...meta, w: k, r: { [k]: vEntry(S, KEY, "n1") } }));
  // a proof on create is refused (another key)
  const k2 = vid("t".repeat(64), KEY);
  await assertFails(updateDoc(doc(b, "ratings", KEY), "w", k2, new FieldPath("r", k2), { ...vEntry("t".repeat(64), KEY, "n1"), p: "0".repeat(64) }));
  // bob (no secret) can't change alice's entry: wrong or missing preimage
  await assertFails(updateDoc(doc(b, "ratings", KEY), "w", k, new FieldPath("r", k, "o"), 1));
  await assertFails(updateDoc(doc(b, "ratings", KEY), "w", k, new FieldPath("r", k), { ...vEntry("x", KEY, "n9"), p: "0".repeat(64) }));
  // naming one entry and touching another is refused
  await assertFails(updateDoc(doc(b, "ratings", KEY), "w", k2, new FieldPath("r", k, "o"), 1));
  // the holder edits with the preimage and a new commitment
  await assertSucceeds(updateDoc(doc(a, "ratings", KEY), "w", k, new FieldPath("r", k), { ...vEntry(S, KEY, "n2", { o: 2 }), p: pOf(S, KEY, "n1") }));
  // replaying the now-public old preimage fails
  await assertFails(updateDoc(doc(b, "ratings", KEY), "w", k, new FieldPath("r", k), { ...vEntry("x", KEY, "n3", { o: 1 }), p: pOf(S, KEY, "n1") }));
  // keeping the same commitment is refused
  await assertFails(updateDoc(doc(a, "ratings", KEY), "w", k, new FieldPath("r", k, "p"), pOf(S, KEY, "n2")));
  // owner's flags can't be touched; bad stars refused
  await assertFails(updateDoc(doc(a, "ratings", KEY), "w", k, new FieldPath("r", k), { ...vEntry(S, KEY, "n3", { hid: false }), p: pOf(S, KEY, "n2") }));
  await assertFails(updateDoc(doc(a, "ratings", KEY), "w", k, new FieldPath("r", k), { ...vEntry(S, KEY, "n3", { o: 9 }), p: pOf(S, KEY, "n2") }));
  // withdraw: a tombstone with the preimage
  await assertSucceeds(updateDoc(doc(a, "ratings", KEY), "w", k, new FieldPath("r", k), { ...vEntry(S, KEY, "n3", { del: true, tx: "" }), p: pOf(S, KEY, "n2") }));
  // nobody but the owner removes the entry outright
  await assertFails(updateDoc(doc(a, "ratings", KEY), "w", k, new FieldPath("r", k), deleteField()));
  await assertSucceeds(updateDoc(doc(as(OWNER), "ratings", KEY), new FieldPath("r", k, "hid"), true));
});

test("dates are months only; 'how long' is no longer stored", async () => {
  await env.clearFirestore();
  const a = as(null), S = "s".repeat(64), k = vid(S, KEY);
  await assertFails(setDoc(doc(a, "ratings", KEY), { ...meta, w: k, r: { [k]: vEntry(S, KEY, "n1", { at: "2026-12-13" }) } }));
  await assertFails(setDoc(doc(a, "ratings", KEY), { ...meta, w: k, r: { [k]: vEntry(S, KEY, "n1", { len: 2 }) } }));
  await assertSucceeds(setDoc(doc(a, "ratings", KEY), { ...meta, w: k, r: { [k]: vEntry(S, KEY, "n1") } }));
});

test("reports and 'has left' marks: add only, no sign-in", async () => {
  await env.clearFirestore();
  const a = as(null), b = as(null), S = "s".repeat(64), T = "t".repeat(64), k = vid(S, KEY), kb = vid(T, KEY);
  await assertSucceeds(setDoc(doc(a, "ratings", KEY), { ...meta, w: k, r: { [k]: vEntry(S, KEY, "n1") } }));
  await assertSucceeds(updateDoc(doc(b, "ratings", KEY), "w", kb, new FieldPath("rp", kb, k), 2));
  await assertFails(updateDoc(doc(a, "ratings", KEY), "w", kb, new FieldPath("rp", kb, k), 1));
  await assertFails(updateDoc(doc(a, "ratings", KEY), "w", kb, new FieldPath("rp", kb), deleteField()));
  await assertSucceeds(updateDoc(doc(b, "ratings", KEY), "w", kb, new FieldPath("gone", kb), true));
  await assertFails(updateDoc(doc(a, "ratings", KEY), "w", kb, new FieldPath("gone", kb), false));
  // the old per-account report ids are refused
  await assertFails(updateDoc(doc(as("bob"), "ratings", KEY), new FieldPath("rp", rid("bob", KEY), k), 2));
});

test("held comments: random ids, not filed under the visitor; only the owner lists or decides", async () => {
  await env.clearFirestore();
  const a = as(null), b = as(null), o = as(OWNER), id = "p".repeat(24);
  const item = { key: KEY, rid: vid("s".repeat(64), KEY), tx: "held text", why: ["x"], name: "N", where: "W", st: "NJ", o: 3, status: "pending", at: "2026-12" };
  await assertFails(setDoc(doc(a, "pending", "d".repeat(24)), { ...item, at: "2026-12-14" }));
  await assertSucceeds(setDoc(doc(a, "pending", id), item));
  await assertFails(setDoc(doc(a, "pending", "short"), item));
  await assertFails(setDoc(doc(a, "pending", "q".repeat(24)), { ...item, status: "published" }));
  await assertFails(setDoc(doc(a, "pending", "r".repeat(24)), { ...item, uid: "alice" }));
  await assertSucceeds(getDoc(doc(b, "pending", id)));
  await assertFails(getDocs(collection(b, "pending")));
  await assertFails(updateDoc(doc(a, "pending", id), { status: "published" }));
  await assertSucceeds(getDocs(collection(o, "pending")));
  await assertSucceeds(updateDoc(doc(o, "pending", id), { status: "published" }));
});

test("day log: only administrator + today's date, 7-day expiry, only the owner reads or deletes", async () => {
  await env.clearFirestore();
  const a = as(null), b = as("bob"), o = as(OWNER), now = new Date();
  const today = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()));
  const day = (d) => Timestamp.fromDate(d), plus7 = (d) => Timestamp.fromDate(new Date(d.getTime() + 7 * 864e5));
  const ok = { key: KEY, day: day(today), exp: plus7(today) };
  await assertSucceeds(setDoc(doc(a, "daylog", "a".repeat(24)), ok));
  await assertFails(setDoc(doc(a, "daylog", "short"), ok));
  await assertFails(setDoc(doc(a, "daylog", "b".repeat(24)), { ...ok, rid: "v" + "0".repeat(64) }));
  await assertFails(setDoc(doc(a, "daylog", "c".repeat(24)), { ...ok, day: Timestamp.fromDate(now) }));   // exact time refused
  const old = new Date(today.getTime() - 3 * 864e5);
  await assertFails(setDoc(doc(a, "daylog", "d".repeat(24)), { key: KEY, day: day(old), exp: plus7(old) }));
  await assertFails(setDoc(doc(a, "daylog", "e".repeat(24)), { ...ok, exp: Timestamp.fromDate(new Date(today.getTime() + 30 * 864e5)) }));
  await assertFails(getDoc(doc(b, "daylog", "a".repeat(24))));
  await assertFails(getDocs(collection(a, "daylog")));
  await assertFails(deleteDoc(doc(b, "daylog", "a".repeat(24))));
  await assertSucceeds(getDocs(collection(o, "daylog")));
  await assertSucceeds(deleteDoc(doc(o, "daylog", "a".repeat(24))));
});
