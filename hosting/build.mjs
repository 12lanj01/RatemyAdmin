// Builds the Firebase Hosting copy of the site into public/ and the access rules into build/.
//   node build.mjs            (needs Python 3 for the search pieces)
// OWNER_UID: the owner's Firebase sign-in id, from the environment or a git-ignored .owner file next to this one.
// Without it the rules let nobody act as owner (safe default for a first deploy).
import { build } from "esbuild";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const repo = path.resolve(here, "..");
const site = path.join(repo, "site");
const pub = path.join(here, "public");

fs.rmSync(pub, { recursive: true, force: true });
fs.mkdirSync(pub, { recursive: true });
fs.cpSync(site, pub, { recursive: true, filter: (src) => !/search-(people|places)\.json$/.test(src) });

// search in small pieces instead of the two ~10 MB files
execFileSync("python3", [path.join(repo, "build_search_chunks.py"), path.join(site, "data"), path.join(pub, "data", "search")], { stdio: "inherit" });

// the Firebase stand-in for the Claude runtime, loaded before the page's own script
await build({ entryPoints: [path.join(here, "src", "adapter.js")], bundle: true, minify: true, format: "iife", target: "es2020", outfile: path.join(pub, "fb", "fb.js"), logLevel: "warning" });
const idx = path.join(pub, "index.html");
let html = fs.readFileSync(idx, "utf8");
const tag = '<script src="/fb/fb.js"></script>\n';
const at = html.indexOf("<script");
if (at < 0) throw new Error("no <script> in index.html");
html = html.slice(0, at) + tag + html.slice(at);
html = html.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n<meta name="robots" content="noindex, nofollow">');   // test address: keep it out of search engines
fs.writeFileSync(idx, html);
fs.writeFileSync(path.join(pub, "robots.txt"), "User-agent: *\nDisallow: /\n");

let owner = (process.env.OWNER_UID || "").trim();
const ownerFile = path.join(here, ".owner");
if (!owner && fs.existsSync(ownerFile)) owner = fs.readFileSync(ownerFile, "utf8").trim();
if (owner && !/^[A-Za-z0-9]{10,128}$/.test(owner)) throw new Error("OWNER_UID doesn't look like a Firebase user id");
fs.mkdirSync(path.join(here, "build"), { recursive: true });
const rules = fs.readFileSync(path.join(here, "firestore.rules"), "utf8").replaceAll("__OWNER_UID__", owner || "nobody-set-OWNER_UID");
fs.writeFileSync(path.join(here, "build", "firestore.rules"), rules);
console.log(`built public/ and build/firestore.rules (owner ${owner ? "set" : "NOT set: nobody can use the console yet"})`);
