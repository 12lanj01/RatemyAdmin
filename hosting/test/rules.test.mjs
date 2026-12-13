// Access-rule tests, run against the Firestore emulator:  npm test
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import crypto from "node:crypto";
import { initializeTestEnvironment, assertSucceeds, assertFails } from "@firebase/rules-unit-testing";
import { doc, getDoc, setDoc, updateDoc, deleteField, FieldPath } from "firebase/firestore";

const OWNER = "ownerUid12345";
let env;
const rid = (uid, key) => "r" + crypto.createHash("sha256").update(uid + "|" + key).digest("hex");
const KEY = "NJ~3401470~test-person";
const entry = { o: 4, d: [4, 0, 0, 0, 0], rel: 0, len: 1, tx: "Clear and fair.", pend: false, yr: "2025-26", at: "2026-12-13" };
const meta = { dk: "NJ~3401470", name: "Test Person", title: "Principal", st: "NJ", where: "Test School" };

before(async () => {
  const rules = fs.readFileSync(new URL("../firestore.rules", import.meta.url), "utf8").replaceAll("__OWNER_UID__", OWNER);
  env = await initializeTestEnvironment({ projectId: "demo-rmsa", firestore: { rules, host: "127.0.0.1", port: 8080 } });
});
after(async () => { await env?.cleanup(); });
const as = (uid) => (uid ? env.authenticatedContext(uid) : env.unauthenticatedContext()).firestore();

test("visitor creates and edits only their own rating", async () => {
  await env.clearFirestore();
  const a = as("alice"), b = as("bob");
  await assertFails(setDoc(doc(a, "ratings", KEY), { ...meta, r: { [rid("bob", KEY)]: entry } }));
  await assertSucceeds(setDoc(doc(a, "ratings", KEY), { ...meta, r: { [rid("alice", KEY)]: entry } }));
  await assertSucceeds(updateDoc(doc(b, "ratings", KEY), new FieldPath("r", rid("bob", KEY)), entry));
  await assertFails(updateDoc(doc(b, "ratings", KEY), new FieldPath("r", rid("alice", KEY)), deleteField()));
  await assertFails(updateDoc(doc(b, "ratings", KEY), new FieldPath("r", rid("alice", KEY), "o"), 1));
  await assertFails(updateDoc(doc(b, "ratings", KEY), "dk", "XX~1"));
  await assertFails(updateDoc(doc(b, "ratings", KEY), new FieldPath("r", rid("bob", KEY), "o"), 9));
  await assertFails(updateDoc(doc(b, "ratings", KEY), new FieldPath("r", rid("bob", KEY), "tx"), "x".repeat(501)));
  await assertFails(updateDoc(doc(b, "ratings", KEY), new FieldPath("r", rid("bob", KEY), "hid"), false));
  await assertSucceeds(updateDoc(doc(b, "ratings", KEY), new FieldPath("r", rid("bob", KEY)), deleteField()));
  await assertSucceeds(getDoc(doc(as(null), "ratings", KEY)));
  await assertFails(setDoc(doc(as(null), "ratings", "NJ~1~x"), { ...meta, r: {} }));
});

test("reports and 'has left' marks are per visitor", async () => {
  await env.clearFirestore();
  const a = as("alice"), b = as("bob");
  await assertSucceeds(setDoc(doc(a, "ratings", KEY), { ...meta, r: { [rid("alice", KEY)]: entry } }));
  await assertSucceeds(updateDoc(doc(b, "ratings", KEY), new FieldPath("rp", rid("bob", KEY), rid("alice", KEY)), 2));
  await assertFails(updateDoc(doc(a, "ratings", KEY), new FieldPath("rp", rid("bob", KEY)), deleteField()));
  await assertSucceeds(updateDoc(doc(b, "ratings", KEY), new FieldPath("gone", rid("bob", KEY)), true));
  await assertFails(updateDoc(doc(a, "ratings", KEY), new FieldPath("gone", rid("bob", KEY)), false));
});

test("owner moderates; held entries keep the owner's flags when a visitor edits", async () => {
  await env.clearFirestore();
  const a = as("alice"), o = as(OWNER), r = rid("alice", KEY);
  await assertSucceeds(setDoc(doc(a, "ratings", KEY), { ...meta, r: { [r]: { ...entry, tx: "", pend: true } } }));
  await assertSucceeds(updateDoc(doc(o, "ratings", KEY), new FieldPath("r", r, "hid"), true));
  await assertSucceeds(updateDoc(doc(a, "ratings", KEY), new FieldPath("r", r, "o"), 5));
  await assertFails(updateDoc(doc(a, "ratings", KEY), new FieldPath("r", r, "hid"), false));
  await assertSucceeds(updateDoc(doc(o, "ratings", KEY), new FieldPath("r", r, "tx"), "ok"));
});

test("private inboxes: only the sender and the owner", async () => {
  await env.clearFirestore();
  const a = as("alice"), b = as("bob"), o = as(OWNER);
  for (const c of ["held", "suggestions", "contact"]) {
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
