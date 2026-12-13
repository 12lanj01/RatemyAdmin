# Rate My School Admin: handoff (December 12, 2026)

Start any new chat by pointing Claude at this repo and this file. It covers what exists, where it lives, how it works, how to move it to another Claude account, and what has to change before real hosting.

## What it is
A map-first public site where teachers, staff, parents, students and community members rate school administrators: principals, assistant principals, supervisors, superintendents and district office staff. The owner bought **ratemyschooladmin.com** (Porkbun). It isn't publicly hosted yet; it runs as a Claude artifact prototype.

## Where things live
- **This repo** (github.com/lancasterj1-ai/RatemyAdmin, private, owned by the owner's personal GitHub account). Everything durable is here:
  - `site/index.html`: the whole site in one page. `site/data/*.json` (per state, `index.json`, `search-people.json`, `search-places.json`), `site/geo/*.json` (district outlines), `site/us.json`.
  - `rma.py` crawler and exporter, `rma.sqlite` its database, `out/admins.json` the export. `roles.py` turns job titles into roles.
  - `build_site_data.py` builds `site/data`; `build_search.py` builds the search files.
  - `states/` loads state directories (`auto.py`, `manual.py`, `adapters.py`, probes).
  - `agent_extract.py` + `load_agent_people.py`: supervisors read off district websites by AI (see "Supervisors" below). `sources/agent/` holds those results.
  - `moderator/DAILY_MODERATOR.md`: the daily moderator's full instructions.
  - `design/pages-and-console/` and `design/logos-and-colors/`: copies of both design canvases (`.dc.html` files plus `canvas.json`).
  - `tests/`: the Playwright test tools (mock runtime, 100-tester runner, claim/console/backup tests). Paths at the top of each file point at the old scratchpad; change `SP` before using.
- **Live prototype (Claude artifact, work account):** https://claude.ai/artifact/GPJU1GKrdVrpf236f2jzCJ
- **Design canvases (work account):** pages and console https://claude.ai/artifact/2druj59X1WuT4QWSy1zM3i ; logos and colors https://claude.ai/artifact/L3yUVLHcC4VdSjAHim8s2o
- **Scheduled task (work account):** "Daily moderator", 6:40 AM Eastern.

## Moving everything to another Claude account
Artifacts, scheduled tasks and chats can't be shared outside the account's organization, so they are recreated, not moved. Nothing is lost because the source of truth is this repo.
1. **Back up the database first.** In the prototype: Console › Switches › Backup › "Download a backup". That JSON file holds every rating, comment, addition, claim, message, reply and setting, as a flat `{"collection/doc": data}` map. Commit it to the repo as `backup/db-YYYY-MM-DD.json` (or keep it somewhere private: it contains visitors' contact-form emails).
2. **In the new account:** start a Claude Code session with this GitHub repo connected (Claude Code on the web, or the desktop app). Ask Claude to read `HANDOFF.md`.
3. **Republish the site:** publish `site/index.html` as a new artifact with `root: site`, every file under `site/data`, `site/geo` and `site/us.json`, and the capabilities below. The new artifact gets a new link and an empty database.
4. **Restore the data:** have Claude write the backup's documents into the new artifact's database (ArtifactData batch writes, 50 at a time). Notes: ratings are tied to each rater's id in the old account, so old raters can't edit them in the new one; test data is tagged `test: true` and can be skipped.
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

## Will it work on real hosting? (what changes)
The **browsing half works anywhere today**: map, search, district/school/person pages are a static page plus JSON files, so any static host (Cloudflare Pages, Netlify, Vercel, Firebase Hosting) serves them as is.

The **saving half depends on the Claude artifact runtime** (`window.claude.use("db")` and `use("user")`). Off Claude those return nothing, so ratings, comments, additions, corrections, claims, the console, replies and the switches would be read-only. To host it for real:
1. **Database + sign-in:** Firebase (Firestore + Auth) is the closest fit. The page's database calls (`collection().doc().get/set/update/delete`, `where`, `onSnapshot`) are already Firestore-shaped, so a small adapter replaces `RT.db`. Visitors get anonymous sign-in (an id per browser, like today); administrators and the owner sign in by emailed link.
2. **Access rules:** port the 17 rules above to Firestore security rules (same paths: "each visitor writes only their own items", "only the owner reads held/claims/messages", "everyone reads ratings/verified/profiles/replies/ops").
3. **Server-side checks:** move the comment check (`moderate()` in index.html) into a Cloud Function so it can't be skipped, and add rate limits (one rating per person per administrator is already enforced by id).
4. **Email:** send claim codes automatically (a Function plus an email service such as Postmark or Resend) instead of the owner emailing them.
5. **Daily moderator:** run it as a scheduled Function calling the Claude API (same instructions), or keep it as a Claude scheduled task with database access.
6. **Real page addresses** for search engines (`/nj/paramus/dennis-montone` instead of `#p/...`), and split the ~10 MB search files by state.
7. **Legal before launch:** form the LLC; fill the yellow placeholders on Terms and Privacy (`[Company name, LLC]`, `[state]`, legal email, mailing address); register a DMCA agent; lawyer review (Section 230, defamation, state privacy law); domain, Stripe/Buy Me a Coffee, GitHub billing and the API key in the LLC's name.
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
About 99,000 people. Supervisors: 1,836 in about 900 of 18,558 districts (the weak spot). The December pilot read 102 district sites in NJ, TX and OH with AI agents: 254 people found, 17 of 17 spot checks exact; 204 loaded (`sources/agent/pilot_*.json`).

## Supervisors: next step (after the LLC and API key)
`.github/workflows/supervisors_ai.yml` (run by hand: states + how many districts) opens district leadership pages in a real browser and asks Claude Haiku to copy out supervisors. Needs the repo secret `ANTHROPIC_API_KEY`. Estimated cost about $0.002 per district (~$25–35 for every district); each run prints its token use. Confident people load automatically; unsure ones go to `out/agent_review.csv`. Plan: one 100-district Texas run, check cost and accuracy, then state by state, then a yearly August refresh.

## Daily moderator
Scheduled task, 6:40 AM Eastern. Publishes held comments the automatic check flagged by mistake, declines clear violations, keeps/removes reported comments, approves additions only when the source page confirms the person, never decides claims, leaves anything uncertain for the owner. Logs every decision with a reason to `opsnotes/site.modlog` (shown in Console › Review). Doesn't change test data; logs "dryrun" decisions for up to 10 test items per run.

## Test data on the prototype
All test documents and entries are tagged `test: true` (rounds 1–3). Keep them until the owner says "clear the test data"; then also remove anything the owner approved from them (for example `added/amxkb6lodyap9z`). Never touch `ratings/NJ~3401470~russell-davis` (a real rating).

## Owner's style preferences
- Simple, as little text as possible; no side boxes, stack vertically; one main action per screen; rating is prominent.
- No duplicated results; no source or "found on" details shown to visitors.
- Wording: "Suggest a correction".
- Mock up first (in the design canvas) before building anything visual.

## Working notes
- Local clone: `/home/claude/ratemyadmin` (in the old session). Publishing: Artifact publish `file_path site/index.html`, `root site`, `files` for changed data files; the tool refuses to overwrite files it hasn't read in the session, so read them first.
- Push with `git fetch && git rebase origin/main && git push`; `save_results.sh` merges `rma.sqlite` when a workflow pushed first. `rma.sqlite` is ~71 MB (GitHub warns over 50 MB; consider Git LFS).
- Workflows share the `crawl` concurrency group, except `geo`.
