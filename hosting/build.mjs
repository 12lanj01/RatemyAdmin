import crypto from "node:crypto";
// Builds the Firebase Hosting copy of the site into public/ and the access rules into build/.
//   node build.mjs            (Node only)
// OWNER_UID: the owner's Firebase sign-in id, from the environment or a git-ignored .owner file next to this one.
// Without it the rules let nobody act as owner (safe default for a first deploy).
import { build } from "esbuild";
import { buildChunks } from "./search_chunks.mjs";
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
buildChunks(path.join(site, "data"), path.join(pub, "data", "search"));

// the Firebase stand-in for the Claude runtime, loaded before the page's own script
await build({ entryPoints: [path.join(here, "src", "adapter.js")], bundle: true, minify: true, format: "iife", target: "es2020", outfile: path.join(pub, "fb", "fb.js"), logLevel: "warning" });
const idx = path.join(pub, "index.html");
let html = fs.readFileSync(idx, "utf8");
const tag = '<script src="/fb/fb.js"></script>\n';
const at = html.indexOf("<script");
if (at < 0) throw new Error("no <script> in index.html");
html = html.slice(0, at) + tag + html.slice(at);
// Serve fonts and map code from our own host, so no outside company (Google Fonts, jsDelivr) sees visitors.
// site/index.html keeps the CDN links for the Claude prototype; this build swaps them for local copies.
const vend = path.join(pub, "vendor");
fs.mkdirSync(path.join(vend, "fonts"), { recursive: true });
const nm = path.join(here, "node_modules");
fs.copyFileSync(path.join(nm, "d3", "dist", "d3.min.js"), path.join(vend, "d3.min.js"));
fs.copyFileSync(path.join(nm, "topojson-client", "dist", "topojson-client.min.js"), path.join(vend, "topojson-client.min.js"));
let fontCss = "";
for (const [pkg, weights] of [["inter-tight", [600, 800]], ["inter", [400, 500, 600]], ["outfit", [500, 800]]]) {
  for (const w of weights) {
    const css = fs.readFileSync(path.join(nm, "@fontsource", pkg, `latin-${w}.css`), "utf8");
    for (const m of css.matchAll(/url\(\.\/files\/([^)]+)\)/g)) fs.copyFileSync(path.join(nm, "@fontsource", pkg, "files", m[1]), path.join(vend, "fonts", m[1]));
    fontCss += css.replaceAll("url(./files/", "url(/vendor/fonts/") + "\n";
  }
}
fs.writeFileSync(path.join(vend, "fonts.css"), fontCss);
const swaps = [
  [/<link rel="preconnect" href="https:\/\/fonts\.googleapis\.com">\n?/, ""],
  [/<link href="https:\/\/fonts\.googleapis\.com\/css2[^"]*" rel="stylesheet">/, '<link href="/vendor/fonts.css" rel="stylesheet">'],
  [/https:\/\/cdn\.jsdelivr\.net\/npm\/d3@[^"]+\/d3\.min\.js/, "/vendor/d3.min.js"],
  [/https:\/\/cdn\.jsdelivr\.net\/npm\/topojson-client@[^"]+\/topojson-client\.min\.js/, "/vendor/topojson-client.min.js"],
];
// data/index.json is cached for an hour; stamp it with its content hash so a new build never pairs fresh page code with an old index
const idxHash = crypto.createHash("sha1").update(fs.readFileSync(path.join(pub, "data", "index.json"))).digest("hex").slice(0, 10);
swaps.push([/d3\.json\("data\/index\.json"\)/, `d3.json("data/index.json?v=${idxHash}")`]);
for (const [re, to] of swaps) { if (!re.test(html)) throw new Error("index.html no longer has " + re); html = html.replace(re, to); }
if (/fonts\.googleapis|fonts\.gstatic|cdn\.jsdelivr/.test(html)) throw new Error("index.html still loads something from another company");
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
