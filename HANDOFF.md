# Rate My School Admin: handoff (updated December 13, 2026)

Start any new chat by pointing Claude at this repo and this file. It covers what exists, where it lives, how it works, how to move it to another Claude account, and what has to change before real hosting.

## What it is
A map-first public site where teachers, staff, parents, students and community members rate school administrators: principals, assistant principals, supervisors, superintendents and district office staff. The owner bought **ratemyschooladmin.com** (Porkbun). It isn't publicly hosted yet; it runs as a Claude artifact prototype.

## Where things live
- **This repo** (github.com/12lanj01/RatemyAdmin, owned by the owner's personal GitHub account; moved from github.com/lancasterj1-ai/RatemyAdmin in Dec 2026). Everything durable is here:
  - `site/index.html`: the whole site in one page. `site/data/*.json` (per state, `index.json`, `search-people.json`, `search-places.json`), `site/geo/*.json` (district outlines), `site/us.json`.
  - `rma.py` crawler and exporter, `rma.sqlite` its database, `out/admins.json` the export. `roles.py` turns job titles into roles.
  - `build_site_data.py` builds `site/data`; `build_search.py` builds the search files.
  - `states/` loads state directories (`auto.py`, `manual.py`, `adapters.py`, probes).
  - `agent_extract.py` + `load_agent_people.py`: supervisors read off district websites by AI (see "Supervisors" below). `sources/agent/` holds those results.
  - `moderator/DAILY_MODERATOR.md`: the daily moderator's full instructions.
  - `design/pages-and-console/` and `design/logos-and-colors/`: copies of both design canvases (`.dc.html` files plus `canvas.json`).
  - `tests/`: the Playwright test tools (mock runtime, 100-tester runner, claim/console/backup tests). Paths at the top of each file point at the old scratchpad; change `SP` before using.
- **Live prototype (Claude artifact, personal account, since Dec 13, 2026):** https://claude.ai/artifact/FVVt5nAkpnYmqmxFnUoZ2x (slug `755a90af-cf6e-4adc-b084-db8ed5b702f1`). Started with an empty database; capabilities below are declared.
- **Design canvases (personal account):** pages and console https://claude.ai/artifact/XiELPHLiqk2Y423nWgLRWB ; logos and colors https://claude.ai/artifact/A31386KaNwJtqrXGXTp7Hk
- **Scheduled task (personal account):** "Daily moderator", every day at 6:40 AM Eastern (id `trig_01GRyard3qdiJhGgxzw1ee9E`, Sonnet), pointed at the new artifact. Its prompt is `moderator/DAILY_MODERATOR.md`.
- **Old copies (work account, retired):** prototype https://claude.ai/artifact/GPJU1GKrdVrpf236f2jzCJ ; canvases https://claude.ai/artifact/2druj59X1WuT4QWSy1zM3i and https://claude.ai/artifact/L3yUVLHcC4VdSjAHim8s2o ; its "Daily moderator" task should be turned off in the work account.

## Moving everything to another Claude account
Done once on Dec 13, 2026 (work account → personal account): steps 3, 5 and 6 below were carried out, with an empty database. Step 7 (turn off the work account's old task) is still the owner's to do. The steps stay here for any future move.

Artifacts, scheduled tasks and chats can't be shared outside the account's organization, so they are recreated, not moved. Nothing is lost because the source of truth is this repo.
1. **Optional safety copy.** In the prototype: Console › Switches › Backup › "Download a backup". As of Dec 12, 2026 the prototype's database holds only test data (three rounds of fake testers, all tagged `test: true`) plus one test rating on Russell Davis. The one real approved addition (Dena Jaminet, Sanford Elementary, CO) is now in the repo's data files. So the new account can **start with an empty database**; no restore is needed.
2. **In the new account:** start a Claude Code session with this GitHub repo connected (Claude Code on the web, or the desktop app). Ask Claude to read `HANDOFF.md`.
3. **Republish the site:** publish `site/index.html` as a new artifact with `root: site`, every file under `site/data`, `site/geo` and `site/us.json`, and the capabilities below. The new artifact gets a new link and an empty database.
4. **Only if real data exists by then:** restore it from a backup file by writing its documents into the new artifact's database (ArtifactData batch writes, 50 at a time), skipping anything tagged `test: true`.
5. **Recreate the daily moderator** as a scheduled task from `moderator/DAILY_MODERATOR.md`, with the new artifact's URL.
6. **Design canvases:** create a new Design artifact and publish the files from `design/…/` to it (keep `canvas.json`).
7. Turn off the old scheduled task in the work account once the new one runs.

Capabilities for the artifact (pass on the first publish):
```json
{"db":{"rules":[
 {"path":"claims","read":"admin","write":"owner"},{"path":"claims/{self}","read":"interact","write":"interact"},
 {"path":"suggestions","read":"admin","write":"owner"},{"path":"suggestions/{self}","read":"interact","write":"interact"},
 {"path":"added","read":"view","write":"admin"},
 {"path":"held","read":"admin","write":"owner"},{"path":"held/{self}","read":"interact","write":"interact"},
 {"path":"contact","read":"admin","write":"owner"},{"path":"contact/{self}","read":"interact","write":"interact"},
 {"path":"ops","read":"view","write":"admin"},{"path":"opsnotes","read":"admin","write":"admin"},
 {"path":"claimcodes","read":"admin","write":"admin"},{"path":"verified","read":"view","write":"admin"},
 {"path":"profiles","read":"view","write":"owner"},{"path":"profiles/{self}","read":"view","write":"interact"},
 {"path":"replies","read":"view","write":"owner"},{"path":"replies/{self}","read":"view","write":"interact"}]},
 "user":{},"downloads":true}
```

## Firebase test build (Dec 13, 2026)
`hosting/` holds the Firebase version: a stand-in for the Claude runtime (`hosting/src/adapter.js`), Firestore access rules,
search split into small pieces (`hosting/search_chunks.mjs`), and the Hosting config. It deploys to a hidden test address
(`<project-id>.web.app`, noindex). Setup steps and known gaps: `hosting/README.md`. Items 1, 2 and the search split in 6 below
are done there; 3–5 and real page addresses are still open. The domain is not pointed at it.

Status on Dec 13, 2026:
- **Live test site:** https://rmsa-test-4821.web.app (Firebase project `rmsa-test-4821`, owned by the site's own Google account; Spark plan; noindex). The owner signs in at `#signin` with that account; `#console` then works.
- **Deploys** run from the dashboard PC: `Documents\Claude\Rate My Admin\rmsa\…\hosting`, `npm run deploy` (the Firebase CLI is already signed in there, and the git-ignored `.owner` file holds the owner's id). Any computer works with `npx firebase login` as the site account.
- **Daily moderator (Firebase):** scheduled task "Daily moderator (Firebase test site)", 6:07 AM Eastern, in the first personal Claude account's "Rate My Admin" project. It follows `moderator/DAILY_MODERATOR_FIREBASE.md` and reaches Firestore with `moderator/fsdb.mjs`, using a key for a `moderator` service account (role Cloud Datastore User) stored as `FIREBASE_SA_JSON` in that project's cloud environment. The old "Daily moderator" (Claude artifact) task is switched off. Scheduled tasks don't move between Claude accounts: in another account, recreate it from that file and add the key to that account's environment.
- **Before real launch:** server-side comment check (needs Blaze), stronger one-rating-per-person, fold `added`/`verified` reads into one document, launch on a fresh Firebase project so pilot data stays behind, and a tighter home for the moderator's key.

## Will it work on real hosting? (what changes)
The **browsing half works anywhere today**: map, search, district/school/person pages are a static page plus JSON files, so any static host (Cloudflare Pages, Netlify, Vercel, Firebase Hosting) serves them as is.

The **saving half depends on the Claude artifact runtime** (`window.claude.use("db")` and `use("user")`). Off Claude those return nothing, so ratings, comments, additions, corrections, claims, the console, replies and the switches would be read-only. To host it for real:
1. **Database + sign-in:** Firebase (Firestore + Auth) is the closest fit. The page's database calls (`collection().doc().get/set/update/delete`, `where`, `onSnapshot`) are already Firestore-shaped, so a small adapter replaces `RT.db`. Visitors get anonymous sign-in (an id per browser, like today); administrators and the owner sign in by emailed link.
2. **Access rules:** port the 17 rules above to Firestore security rules (same paths: "each visitor writes only their own items", "only the owner reads held/claims/messages", "everyone reads ratings/verified/profiles/replies/ops").
3. **Server-side checks:** move the comment check (`moderate()` in index.html) into a Cloud Function so it can't be skipped, and add rate limits (one rating per person per administrator is already enforced by id).
4. **Email:** send claim codes automatically (a Function plus an email service such as Postmark or Resend) instead of the owner emailing them.
5. **Daily moderator:** run it as a scheduled Function calling the Claude API (same instructions), or keep it as a Claude scheduled task with database access.
6. **Real page addresses** for search engines (`/nj/paramus/dennis-montone` instead of `#p/...`), and split the ~10 MB search files by state. Launch QA (`tests/launch-qa/`) measured first search at 15 s on slow 4G with compression and about 51 s without, mostly from these files; the page now preloads them after the map draws, but splitting is the real fix. Also confirm the host compresses JSON (gzip/brotli).
7. **Wipe all test content before launch (Dec 17 decision):** from Dec 17 the owner is having outside AI bots post reviews, reports, additions and claims on the live test site to exercise the site and the moderator. Every rating, comment, held item, report, suggestion, claim, daylog entry and moderator log written before launch is test data. Before going public, clear the Firestore collections ratings, held, pending, suggestions, added, claims, daylog and the modlog/modsummary in opsnotes/site (and the sim-r4 documents below), then check the console shows zero.
8. **Legal before launch:** form the LLC; fill the yellow placeholders on Terms and Privacy (`[Company name, LLC]`, `[state]`, legal email, mailing address); register a DMCA agent; lawyer review (Section 230, defamation, state privacy law); domain, Stripe/Buy Me a Coffee, GitHub billing and the API key in the LLC's name.
The GitHub data jobs (crawl, states, supervisors) don't change: they already run outside Claude.

## How the site works now
- **Home:** search (names, schools, districts, towns; nicknames, typos, sound-alikes, "name + town", a state at the end, "Principal X") and State/County/District menus with the map.
- **District page:** superintendent and district office, then each school as a heading with its leaders as tiles (design G4), school averages as pills (R1), gold "Rate now" buttons, initials showing people not shown on the tile.
- **School and person pages:** gold Rate buttons; person page has the big green rate banner, ratings and comments with verified replies, "Suggest a correction", and "Are you X? Claim this profile".
- **Rating form:** relationship, overall stars, five areas, how long, comment (500), school year. Comment check sends back contact details/links and holds accusations, private matters, other people's names, threats, slurs, profanity, rumors. Stars always post.
- **Additions:** anyone can add a missing administrator; they see and can rate them right away ("Pending review"); duplicate check catches nicknames, misspellings, "Last, First", middle initials, hyphenated surnames.
- **Claiming:** work email (domain checked against the district website) → owner emails a 6-digit code from the console → they enter it → owner approves. Verified administrators get a badge, "since" year, a short note, one public reply per comment, and "Your profile" (#me) with their numbers, replies, details and "I've left this role".
- **Owner console (#console, owner only):** Review (held, reported, messages, additions, the daily moderator's decisions), Claims, Switches (new ratings, comments, additions, hold-all; top-of-page message; donation link; each state On/Paused/Hidden with a private note; lock or hide one person; change log; backup download), Numbers (14 days, busiest states, health).
- **Footer:** About, Content Guidelines, For administrators, Contact, Terms, Privacy; a gold "Buy us a coffee" button bottom right once a donation link is set in the console.

## Data today
About 101,000 people on the site after merging duplicates (export wrote 101,071 on Dec 13). Supervisors: 1,836 in about 900 of 18,558 districts (the weak spot). The December pilot read 102 district sites in NJ, TX and OH with AI agents: 254 people found, 17 of 17 spot checks exact; 204 loaded (`sources/agent/pilot_*.json`).

## Filling empty states (Dec 13, 2026, done from the second account)
**Pull before changing anything.** `rma.sqlite`, `site/data/SC.json`, `site/data/ID.json`, the search files and `index.json` all changed. `rma.sqlite` is binary, so git can't merge two edited copies; whoever didn't pull loses their changes. Then republish the live prototype so it shows the new data.

- **South Carolina: 0 → 1,231 of 1,283 schools have a principal; 72 superintendents; districts 20 → 76 of 94.** New loader `sc` in `states/adapters.py` reads the state's ArcGIS school directory (`SC_SchoolDirectory_view`, layer 18 schools / `PrinFullName`, layer 20 districts / `Name`). It runs monthly with the other states (`states.yml`). 76 directory rows had no NCES match (94% matched). Spot checks against news and school pages were correct (Dreher, Hilton Head Island High, Cario Middle).
- **Idaho: 0 → 324 of 812 schools have an admin (40%); districts 86 of 200.** Idaho publishes no list of principal names. Instead `idaho_sites.py` (workflow `sites.yml`, dry run by default) took each school's website from the Idaho Report Card, which filled websites for 742 schools and districts; the normal crawler then read those sites (one `new` pass, one browser `retry` pass). Left: 133 schools still waiting for their first crawl (the scheduled crawls will take them), 190 sites with no names found, 165 unreachable. One possible mismatch noticed: Wakapa Academy / Katie Horner (taken from a high school staff page). Next for Idaho: the AI reader once `ANTHROPIC_API_KEY` exists, or a public records request to the State Department of Education for its principal list.
- **New probes** (run with `probe.yml`, read only): `p10` opens directory pages in a real browser and records the data requests behind them; `p11` samples those feeds; `p12 <STATE>` dry-runs a loader into a copy of the database and prints coverage before/after. Use p10 → p11 → write a loader → p12 → `states.yml` for the next state.
- **Next states with no loader** (share of schools with an admin): WV 4%, WI 8%, DE 9%, ND 12%, GA 13%, MN 14%, AL 16%, MT 16%, AZ 17%, MO 19%; also low: OR, WY, UT, NH, ME, MS, AK, CT, MA. Territories and BIE are empty.

## Accuracy safeguards (Dec 13, 2026)
A spot check found Jennifer Bowman listed as Eagle Butte (SD) superintendent; the state file lists her as special education director. Cause: state files with one column per job (superintendent, special ed director, curriculum director, McKinney-Vento liaison...) and the loader gave unknown jobs the file's default title. Similar faults: Nebraska school names stored as people, principals of closed schools or programs parked on whole districts (TN, KS, PA), Vermont's position column ignored.
- **`audit.py`** checks every listing and `rma.py export` holds back what it flags (`not_a_person`, `principal_at_district`, `ambiguous_head` = 2+ people with the same plain head title from one state file and nothing to say which is real, `duplicate_spelling`). A person in an ambiguous group is kept when the organization's own website also names them. Report: `python audit.py` → `out/audit.csv`. This runs in every crawl and state run, so the same mistakes can't reach the site.
- **Name changes and double listings** (Dec 16): `rma.py export` merges the same person listed twice at one place. `same_person()` catches nicknames, one-letter typos, spacing ("Lo Franco"), accents, suffixes and credentials stuck on ("-CPA"), and a married or maiden name added to the other ("Stacy Garvey" / "Stacy Garvey Pennetta"). A full surname change (Olga Yarmolina → Olga Sico, Alpine NJ) is merged when both listings have the same first name and the same one-person job (superintendent, principal, business administrator, special ed, HR or technology director) from different sources; the newer listing wins. Each such merge is written to `out/name_changes.csv` for a look. Anything the rules miss: add a row to `sources/same_person.csv` (district id, current name, old name) and the audit hides the old name (`same_person`). Ratings are keyed by name, so a rating left on a hidden name won't follow the person yet.
- **Loaders fixed** (`states/auto.py`, PA in `states/adapters.py`): each person gets their own column's title; unknown named jobs are skipped; retired/closed rows skipped; a school leader whose school can't be found is skipped (unless the district has one school); "Director" is district office, not superintendent. SD, TN, KS, VT, NE, OK, NM, IA, NV, MI, AR, WA, KY reloaded Dec 13; Eagle Butte now shows Kevin Mutchelknaus as superintendent.
- Still held back on purpose: ~630 TN and ~120 OK schools where the state lists several principals; Albuquerque's untitled superintendent list. **PA's state export page changed and returns nothing** (its old rows stay, the audit hides the bad ones); needs a fix.
- Rule for every new state: probe → loader → `p12:<ST>` dry run (shows audit before/after) → spot-check ~10 names on the web → `states.yml`.
- Probes added: `p13` (dumps a state file's real columns), `p12:<STATES>` (dry run for any states), `p14` (browser probe for WI, GA, MO, AZ, AL).
- Wisconsin loaded from DPI's statewide contacts download (3,024 people). Georgia's state file is out of date (3 of 8 checked had moved on), so its loader exists but Georgia names show only when the school's own website agrees (`CONFIRM_ONLY` in audit.py).

## Keeping the data current (Dec 13, 2026)
- **Last checked:** `admins.seen_at` is set whenever a crawl or spot check sees the person again. Export publishes the later of found/seen as each person's date, and every profile now says where the listing came from and when it was last checked ("Listed from the Wisconsin education department's directory (source) · last checked Dec 2026 · Suggest a correction").
- **Re-checks:** `rma.py crawl --refresh` revisits sites already read, oldest first (not visited in 75 days; empty/unreachable ones after ~6 months). Runs daily at 06 UTC from crawl.yml. People still on a page are confirmed; a person is marked gone (`admins.gone_at`) only when their own page loads and still lists people but not them, or their page is 404 while the site still lists others. A blank page (JavaScript) removes nobody. In July and August it re-checks every site not visited since July 1 (turnover season). State files already reload monthly (states.yml, the 3rd).
- **Audit additions:** `gone`; `stale` (no source has confirmed them in 365 days); `supt_one_source` (a superintendent with only one source and no check in 270 days). With the monthly and 75-day cycles these should rarely fire; they hide listings if the refreshes ever stop.
- **Change guard (`guard.py`, inside every export):** compares with the previous out/admins.json; a state that loses >15% of its people (min 50) or has >20% of superintendents change (min 10) keeps its previous listings and is reported instead of published. Report: `out/changes.md` (also on each Actions run's summary page). Accept a real big change with `RMA_ACCEPT_DROP=TX` (or `all`) on the export.
- **Spot check (`spotcheck.py`, spotcheck.yml, Mondays):** ~200 random published people; looks for each name on their school or district website; keeps a 120-day found-rate per state and source in `out/spotcheck.md`, flags a source under 60% (15+ checks) and lists recent misses to check by hand. A confirmed name counts as a fresh check. A missing name isn't proof (many sites don't list staff), so compare rates, then decide on confirm-only.
- **Visitor corrections** were already in place: "Suggest a correction" → owner's review queue → approved fixes overlay the listing immediately (Firestore `added`, including "has left"); three "has left" reports show "May have moved on". Not yet fed back into rma.sqlite (needs a Firestore read key in Actions).
- **Corrections, Dec 13 (late):** "Works at a different school" now picks the school from a type-ahead and sends kind `move` (toFips/toLid/toNces/toWhere); approving writes two `added` docs (removal at the old place, `<id>x`, and the person at the new school), so moves work across districts. "Can't find it?" (in that picker and in Add an administrator's place search) opens **Suggest a school** (kind `school`); approving only marks it, since schools come from the data files: add them in a data update. The moderator leaves both kinds for the owner (moderator/*.md updated; **the scheduled task's own prompt in the other account needs the same one-line change**).
- **Console › Data:** schools with a principal and districts with a superintendent, by state, lowest first (from index.json `withPrin`/`withSupt`/`bySrc`, written by build_site_data.py). Shows that MN/MO crawled principals mostly land at district level (site didn't say which school): worth fixing.
- **Website finders:** `find_sites.py --states GA,AZ` (guess and verify district sites, then school links on district sites; dry run p17) and `az_sites.py` (Arizona Report Cards "Visit Website", matched by NCES id). Both via sites.yml (states = GA,AZ or AZRC).
- `merge_db.py` carries seen/gone dates and spot-check results when two runs save at once. `RMA_DB=<path>` points rma.py and audit.py at a copy for testing.

## Supervisors: next step (after the LLC and API key)
`.github/workflows/supervisors_ai.yml` (run by hand: states + how many districts) opens district leadership pages in a real browser and asks Claude Haiku to copy out supervisors. Needs the repo secret `ANTHROPIC_API_KEY`. Estimated cost about $0.002 per district (~$25–35 for every district); each run prints its token use. Confident people load automatically; unsure ones go to `out/agent_review.csv`. Plan: one 100-district Texas run, check cost and accuracy, then state by state, then a yearly August refresh.

## Daily moderator
Scheduled task, 6:40 AM Eastern. Publishes held comments the automatic check flagged by mistake, declines clear violations, keeps/removes reported comments, approves additions only when the source page confirms the person, never decides claims, leaves anything uncertain for the owner. Logs every decision with a reason to `opsnotes/site.modlog` (shown in Console › Review). Doesn't change test data; logs "dryrun" decisions for up to 10 test items per run.

## Test data on the prototype
**Simulation round r4 (Dec 13, 2026) is in the live database:** about 230 simulated visitors, every document tagged `sim: "r4"` (not `test: true`, so the Daily moderator acts on it). Rule-breaking content is attached only to 8 made-up administrators at real schools. See `tests/sim-r4/README.md` for what's in it, the answer key and how to clean it up. Wipe it before launch.

The new prototype (Dec 13, 2026) otherwise started empty. The old work-account prototype held three rounds of test data tagged `test: true` and one test rating on Russell Davis; none of it was carried over. If new test runs are done, keep tagging them `test: true` so the moderator skips them.

## Owner's style preferences
- Simple, as little text as possible; no side boxes, stack vertically; one main action per screen; rating is prominent.
- No duplicated results; no source or "found on" details shown to visitors.
- Wording: "Suggest a correction".
- Mock up first (in the design canvas) before building anything visual.

## Working notes
- Local clone: `/home/claude/ratemyadmin`. Publishing: with the built-in Artifact tool, publish `file_path site/index.html`, `root site`, `files` for changed data files (the tool refuses to overwrite files it hasn't read in the session, so read them first). With the claude-artifacts tools, use `publish_files` with slug `755a90af-cf6e-4adc-b084-db8ed5b702f1`, the live `base_version`, and each file's `as` path relative to `site/` (`index.html`, `data/NJ.json`, …). The database is read and written with `db_list`/`db_get`/`db_query`/`db_write` on the same slug.
- `site/index.html` now starts with `<!DOCTYPE html>` and has a `claude:search` description tag after `<title>` (added Dec 13, 2026 for the new publish).
- The canvases' copies in `design/` carry the original titles in `canvas.json`; the new artifacts are titled "Rate My School Admin: pages and console" and "Rate My School Admin: logos and colors".
- Push with `git fetch && git rebase origin/main && git push`; `save_results.sh` merges `rma.sqlite` when a workflow pushed first. `rma.sqlite` is ~71 MB (GitHub warns over 50 MB; consider Git LFS).
- Workflows share the `crawl` concurrency group, except `geo`.

## Blocked sites and remembered pages (Dec 14, 2026)
- Some district sites show automated visitors a "checking your browser" screen (Cloudflare and similar). We respect it and don't try to get around it.
  - The crawler records those pages with status 499 and marks the org `blocked`. `--retry` skips blocked orgs; `--refresh` tries them again after about 6 months.
  - The AI supervisor pass marks them `thin_page` and doesn't call Claude for them, so they cost nothing.
- `rma.py export` writes out/todo.json: districts blocked for the crawler or the AI pass, biggest first. build_site_data.py copies it to site/data/todo.json.
  - The console's Data tab shows it as "Sites to check by hand", with Add a person and a Done box. Done marks are stored in opsnotes/manual.
- Remembered pages: on a revisit, the crawler and the AI pass open the pages where they found people last time before searching the menus. These come from admins.source_url for people not marked gone.
- Fixed: console actions used to rewrite opsnotes/site with only states/people/log, which erased the moderator's modlog, modsummary and liveReviewedThrough. opsLog now keeps every field.
- Missouri (Dec 14): `states/adapters.py` `mo` reads DESE's District List (superintendent, SD* columns) and Building List (principal, PRIN* columns). Both are Reporting Services reports, exported with Playwright: filter by State Supervisor Area and Select All. Picking County, the default, never loads. Buildings match NCES by building number + county-district code.
- AI supervisors: `agent_verify.py` runs after every AI pass, and on its own with the `verify_only` input. It re-opens the page for each unsure ("medium") person and loads them if the name is followed by every distinctive word of the title before the next person starts. Anyone else stays in out/agent_review.csv.

## Rater anonymity (Dec 15, 2026)
Goal (lawyer, Dec 14): the site holds nothing that identifies a rater, even under a court order. Plan and limits: https://claude.ai/artifact/94z9mXMJdfuyGsrwaobTdo
- **Ratings use "v" ids only.** An entry is filed under `'v' + sha256(<secret kept only in the rater's browser, localStorage rma-rs> | <ratings doc id>)`. The old sign-in-based "r" ids and `held/<uid>` are retired: the rules refuse them (the owner can still read and clear old ones).
  - To change or withdraw an entry the page sends `p`, the preimage of the entry's commitment `c` (sha256(p) must equal the stored c), plus a new `c` and nonce `n`. The top-level field `w` names the entry being written. Withdrawing leaves a tombstone (`del: true`). Only the owner removes entries outright.
  - "Has left" marks use a separate id (`sha256(secret|gone|key)`), because they're sent together with a signed-in correction.
- **Raters never sign in.** hosting/src/adapter.js no longer signs every visitor in. Ratings, reports and held comments (`ratings/*`, `pending/*`) go through a second Firebase app ("rater") that has no Auth at all, so those requests carry no account even for a signed-in visitor. Only the owner uses the signed-in connection for them. An anonymous id is made only when someone sends a message, a correction or a claim (`userApi.ensure()`, page `needUid()`).
- **Dates are months.** Entries and held comments store `at: "2026-12"`; the rules refuse a day. The public card shows relationship, school year and "posted December 2026". The "how long have you known them" question is gone and the rules refuse `len`. The console's Numbers show months, and the moderator picks ratings docs by their last-write time (`version`) instead of `at`.
- **Day log for bursts.** Each new rating also writes `daylog/<random id>` = {key, day (UTC midnight), exp (day + 7 days)} through the no-account connection: no rating id, no time of day. Rules allow only today's or yesterday's UTC date and exactly 7-day `exp`; only the owner reads or deletes. The Daily moderator counts per person per day, flags 5+, then deletes what it read (`fsdb.mjs delete daylog/<id>`). **Owner: add a Firestore TTL policy on collection `daylog`, field `exp`** (Firebase console › Firestore › TTL) so nothing survives past 7 days even if the moderator doesn't run. Firestore's own document create time is exact, which is why these must not live long.
- **No third parties.** hosting/build.mjs swaps Google Fonts and jsDelivr for local copies in `public/vendor/` (from npm: @fontsource/*, d3, topojson-client). site/index.html keeps the CDN links for the Claude prototype.
- **Forget me.** The rating form has "Forget this rating on this device after I post it", and the privacy page has a "Forget me on this device" button. Both delete `rma-rs`, `rma-pend` and `rma-rel`.
- **Policies:** privacy policy has "What we can't control" (school networks/devices, Google's own systems, the words, messages sent to us); the Legal requests page links to it.
- Rules are in hosting/firestore.rules; tests in hosting/test/rules.test.mjs (`npm test`, also `.github/workflows/rules-test.yml`).
- **Rules must be deployed by hand** (`npm run deploy` from the laptop). Until they are, ratings on the test site fail to save, because the old live rules require a sign-in and day dates.
- **Still for the owner:** in Google Cloud, confirm Data Access audit logs are off for Cloud Firestore and Identity Toolkit, Firebase Hosting's Cloud Logging integration is off, Google Analytics isn't linked, and Auth stays on plain Firebase Auth (not Identity Platform).

## New Jersey staff records (Dec 16, 2026)
NJ DOE's Certificated / Non-Certificated Staff file for 2025-26 (October 2025 snapshot), received through an OPRA request. The full spreadsheet is **not** in the repo (salaries, degrees, every teacher and aide). `nj_opra.py extract <xlsx>` keeps only administrator job codes (superintendent 0102/0104, business administrators and assistant superintendents 011x/012x, principals and assistant principals 02xx, supervisors 03xx, directors 05xx; coordinators 04xx left out) with name, job code and county/district/school codes → `sources/nj_opra_admins_2025-26.csv`.
- `python nj_opra.py compare` writes out/nj_opra_compare.md/.csv (new / confirmed / changed / skipped / not in the file).
- `python nj_opra.py load` runs before every export (crawl.yml, states.yml), source `opra`, dated 2025-10-15. It adds only people no other source lists in that district. Superintendents and principals are never added where the NJ directory (newer) names someone. A school leader whose school isn't on the site is skipped. Rows a newer source later covers are removed on the next run. Nobody is removed from the site for being absent from the file.
- audit.py keeps these rows from going `stale` until July 1, 2027 (`STALE_UNTIL`); after that they need a crawler or spot-check confirmation, or the 2026-27 file.
- Profiles say "Listed from the New Jersey education department's staff records for 2025-26 · last checked Oct 2025" (src 5).
- Bergen County Technical Schools (3401470): automatic rules only; the owner is recused from listings there.

## Free state lists: new loaders (Dec 16, 2026)
Ranking of all states (free file vs records request) is in the project files: `data-review/state-records-ranking.md`; request drafts in `data-review/records-requests/`.
- **WI-staff** (`wi_staff`): DPI Public Staff Reports, All Staff Report, one export per administrator position (Playwright). Salary columns are never read or saved. Adds APs, directors, central office; principals/superintendents only where no other source has one; skips a person whose last name another source already lists for the same org and role. Dry run +1,708.
- **MT** (`mt`): OPI Central Directory, Principal Database + Central Office Staff by System ("Create Excel Spreadsheet" postback). A system's superintendent is listed on each of its districts. Supervising teachers skipped. Principals 73 → 736 schools, supts 70 → 385.
- **ME** (`me`): NEO Contact Search, Non Teaching Position export (principal, teaching principal, AP, asst supt, business manager, SpEd director/asst, supervisor of instruction) + SAU primary contact "Superintendent of Schools" (the staff position also tags office staff, so it isn't used). Matched by name and town. Principals 111 → 519, supts 58 → 273.
- **MA** (`ma`): DESE Profiles People Search by function, matched by DESE org code. Principals 251 → 1,787, supts 120 → 329, other admins 1,688 → 3,825. (The diradmin list is directory data managers, not leaders: don't use it.)
- **UT** (`ut`): JSON feed behind the USBE Schools Directory (`cactus.schools.utah.gov/api/legacy/schools`). Principals 194 → 1,038.
- Still to do: OR (monthly Combined Directory PDF, two-column layout), CT (EdSight Find Contacts is a SAS VA report on edsight-v.ct.gov), WV (directory moved to wveis.k12.wv.us/school-directory), NH (my.doe.nh.gov/profiles blocks non-browser requests), AK, DC, AL (yearly PDF), supt fixes for NE, NV, VT, KY, VA, LA, NC.

## Idaho staff file (Dec 16, 2026)
- `id_staff.py` loads the Idaho SDE "FY2026 All Employee Info Report" (2025-26, run 2026-07-07). Same pattern as `nj_opra.py`: `extract` keeps only CertStaff rows with Admin = Y assignment codes (41010, 41020, 41050, 42100, 42110, 42300, 43040, 46020, 460600), only district/school codes and names, last name, first given name and code. No salaries, degrees or non-admin staff. The full xlsx is never committed.
- `load` runs after `nj_opra.py load` in crawl.yml and states.yml. Source 'opra' (site text: "the Idaho education department's staff records for 2025-26"), source_url `records:id-sde-staff-2025-26`. Each records loader only touches its own source_url.
- Superintendents and principals are added only where no other source lists one; others unless already listed in the district. Principals whose base school is the district office (3xxx) are skipped.
- Dry run Dec 16: ID 574 -> 1,546 listings (+972), audit flagged 1, change guard passed.
- Shared district pages (Dec 16): a crawled page that gave people to 3+ schools of one district counts as a district page, so its people are filed at the district office. So does a page on the district's own host shared by 2 schools whose own sites are elsewhere, for supervisors and office staff. The exception is a title that names the school. Principals unfiled this way still go through `place_principal`. Also, `school_mentioned` now ignores the host part of page URLs: "edison.k12.nj.us" no longer "mentions" Edison Early Learning Center.

## Accuracy and coverage pass (Dec 16, 2026, evening)
- **Superintendent lists:** KY (Open House Superintendents page), VA (VDOE division superintendents page; VDOE says "Alexandria", federal data "Alexandria City Public Schools", so a plain city name gets " City" when only that matches), VT (AOE superintendents-by-SU xlsx), NV (`sources/manual/nv_superintendents.csv`, 17 county districts from NDE's administrators list rev. 08/27/2025, by NCES id). Still none: NE, NC, UT, DE, DC, AK.
- **NJ records titles:** a person with several supervisor job codes gets one title ("Supervisor of Art, English and Music"); the 144 such people were shown with only their lowest code. `nj_opra.py load` also retitles rows it added earlier.
- **Junk names:** audit.py `JUNK_NAME` hides crawled/AI "names" that are page text ("Who We Are", "Enroll Now", "Eighth Grade", "Bannockburn ES", "Head Coach"); about 140 distinct. State files are exempt (real surnames like Page, Read, Board).
- **name_review.py:** Claude (Haiku) takes a second look at crawled names that don't start with a known first name, or whose title reads like an award, quote or message (about 4,500 now). Verdicts are kept in `sources/name_review.csv`; audit.py hides `not_person` and `not_role`. Runs inside supervisors-ai after the reader, only on names not asked about before.
- **Placement by school section:** on a shared district site (MCPS: montgomeryschoolsmd.org/schools/sevenlockses/...), a page inside one school's own section counts for that school. Maryland schools with a principal 318 -> 582 in a test export; unplaced principals/APs nationally 3,811 -> 3,196.
- Accuracy audit (400 people, Dec 16): of the people hand-checked, every one that could be verified was at the right place; titles were the weak spot (NJ records, fixed above).
- **Applied Dec 16 night:** KY, VA, VT, NV, MD superintendent lists are live (KY 31->175 districts, VA 30->126, VT 19->68, NV 4->19, MD 6->24). MD from `sources/manual/md_superintendents.csv` (MSDE "Local Education Agency Superintendents", updated July 1, 2026); re-copy it each July. Generic loader: `manual.supts_csv(file, url)`.
- **KY principals** had silently stopped loading (the Open House page dropped DataTables): `datatable()` now reads the plain table when DataTables isn't there. Lesson: a source that fails keeps its old rows, so check each states run's log for "could not fetch".
- **Official superintendent lists** hide only other *head* superintendents a district's site lists (usually former ones); assistant, deputy, area, regional and community superintendents stay (745 had been hidden).
- **Change guard** holds a state whose superintendents change a lot; when the change is expected (junk names removed, spelling now from the state), rerun states with `accept: <ST>`.

## How we keep getting better (read this before each data session)
1. Measure: Console > Data or `site/data/index.json` (`withPrin`, `withSupt` by state); `spotcheck.yml` with `audit: true` checks 400 random people (out/accuracy_audit.csv).
2. Every error found becomes a rule, not a one-off fix: junk names -> `audit.JUNK_NAME`; wrong school -> rma.py export placement rules; hand-checked non-admins -> `sources/not_admins.csv`; same person two names -> `sources/same_person.csv`; AI verdicts -> `sources/name_review.csv`.
3. New state source: add it in states/auto.py (or manual.py for hand-saved files), dry run with probe `p12:<ST>`, check the match rate and the sample, then run states for that state.
4. Write what changed and why here, with before/after numbers.
- **More superintendent lists (Dec 16 late):** NE (NDE `QuickDisplay.aspx?code=alld`, ESU heads titled "ESU Administrator"; it had been retired with no note, the list is right), UT (USBE district directory table, browser), MS (MDE District Directory page text, "Name, Superintendent" under each district heading; 116 of 138 matched, the rest are renamed/consolidated districts). NE 0 -> 248, MS 45 -> 127, UT 13 -> 43 (UT "districts" are mostly charters).
- **merge_db.py bug fixed:** when a states run saved after another job, the merge kept only upstream's state rows, so the lists just loaded vanished. Now each state list keeps the copy loaded more recently.
- **Blocked to our runner (need a person's download):** MN MDE-ORG (Radware captcha), DE directory (Cloudflare), AZ EDD (Cloudflare), AK Public Schools Database (captcha), NC EDDIE reports, NH profiles reports (error to bots), CT EdSight Find Contacts (app), AL EdDir (blank to bots). Drop the files in `sources/manual/` and add a reader in states/manual.py.
- **Minnesota (Dec 16):** MDE-ORG "MDE Active" contacts extract (`sources/manual/mn_mde_active_contacts.csv`, downloaded by the owner from https://pub.edu.../MdeOrgView/tag/extractContacts/MDE_ACTIVE; phone/email/address columns dropped). Matched by NCES id; private schools skipped. Charter and education-district/co-op "Director" = the head. Same person listed twice (Stef/Stefanie) kept once. Replaces the old superintendents text file. Test: schools with a principal 112 -> 1,484, districts with a superintendent 508 -> 530. Re-download each fall.
- **Alabama (Dec 16):** ALSDE EdDir "School Information - Public" 2026-27 export (`sources/manual/al_school_information_2026_27.csv`, owner download). No ids: schools matched by name inside their system (`manual.school_in_district`, exact then distinctive words). The export repeats rows and lists career-tech centers once per feeder principal: deduped, and a school with 3+ "administrators" is skipped. Schools with a principal 75 -> ~1,354. Superintendents still needed.
- **North Carolina (Dec 16):** EDDIE "Active Schools Report - All LEAs" (`sources/manual/nc_eddie_active_schools.csv`, contact columns dropped): principals/directors and each LEA's superintendent (34 -> ~131 districts). Federal school ids still come from the older EDDIE custom report.
- Owner downloads that weren't usable: Delaware "export.csv" was the state DOE's own staff, not schools; "dd2425.xlsx" was empty.
- **North Dakota (Dec 17):** DPI staff list for 2026-27 from a records request (file dated 12/9/2026). `nd_staff.py extract <xlsx>` keeps only administrators from the "Licensed Staff" sheet -> `sources/manual/nd_dpi_admins_2026-27.csv`; the xlsx (every teacher and non-licensed employee) is never committed. Loaded as ND's state list (states/manual.py `nd`). ND calls a K-12 building "Alexander Public School"; federal data splits it into Elementary and High, so the principal's level (Elementary / Secondary / Junior High) picks the school. Schools with a principal 18 -> ~355 of 514, districts with a superintendent 20 -> ~148 of 175. Private and tribal schools in the file aren't on the site.
- `person()` now writes all-caps "MCDONALD" as McDonald; the change guard compares superintendent names ignoring case.
- **Coverage numbers (Dec 17):** the console's Data tab now counts real schools only (`build_site_data.PROGRAM` leaves out pre-K centers, programs, juvenile, adult and hospital sites, BOCES/ESUs: about 2,950 of 99,400) and districts that run at least one school, counted as led when they have a superintendent or, for a one-school district (most charters), the school's principal. That alone took California from 51% to 97%: its 1,000 "missing superintendents" were charter schools whose principal was already listed. Index fields: schoolsCore, withPrinCore, districtsCore, withHead (the old fields stay).
- **Monthly accuracy audit:** spotcheck.yml runs the 400-person audit on the 8th of each month; each run appends to `out/accuracy_history.csv` (confirmed + last-name-only as a share of checkable). The Dec 16 hand check found "not_listed" people were nearly all real, so that share understates accuracy; watch the trend.
- **Database rules:** deploy.yml publishes firestore.rules on pushes to hosting/ and manual runs when the repository secret OWNER_UID is set and the deploy key's service account has the Firebase Rules Admin role; otherwise it says so in the run summary and the laptop deploy still works.

## Yearly refresh calendar
- **September:** re-download the hand-saved state files: MN (MDE-ORG MDE Active contacts extract), AL (EdDir School Information - Public), NC (EDDIE Active Schools Report), and re-copy MD (MSDE superintendents list) and NV (NDE administrators list). A scheduled task reminds the owner on Sept 2.
- **October:** send the records requests again for the new school year: NJ (OPRA), ID (SDE staff report), ND (DPI staff list), plus any state answered the year before (AZ, GA, CT, AK, WY).
- **Every month:** the state lists reload on the 3rd; the accuracy audit runs on the 8th.
- **Supervisor reader and the API (Dec 18):** when the Anthropic credit ran out, every call returned 400 and the reader marked about 1,960 districts "unreachable" and read, so they dropped out of the queue. agent_extract.py now treats an API refusal as `api_error`: the district stays queued, the run stops after 3 in a row with a plain message, and every run re-queues districts whose last read failed on the API. Real yield so far: of ~10,200 districts read, 3,281 had supervisors (32%), 4,251 listed none (mostly small districts with no supervisors), 2,655 had near-empty pages.
