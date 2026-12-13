# Launch QA (Dec 13, 2026)

Four checks run against `site/` in a local headless Chrome. The page's database is replaced by the in-page stand-in from `tests/runtime.js`, so nothing touches the live database. Results are in the JSON files here.

## Setup
```
mkdir qa && cd qa && npm init -y && npm i playwright d3@7 topojson-client axe-core
mkdir swarm && cp ../tests/{run3.js,runtime.js,personas3.json} swarm/
```
If Playwright can't download its browser, point `CHROME` (run3.js) or `executablePath` (these scripts) at an installed Chrome.

## Scripts
- `../run3.js`: 100 scripted visitors (rate, problem comments, searches, duplicates, corrections, additions), 20 of them on an iPhone 13. Run with `QA_DIR=<qa folder> node run3.js 1 100`, after deleting `swarm/store3.json` (a rerun on an old store makes the "add" testers hit their own duplicates).
- `a11y.js`: 12 screens × desktop, iPhone 13 and a 360px Android, light and dark (60 runs). Records sideways overflow, tap targets under 24px, axe-core WCAG 2.2 A/AA violations, and screenshots. `ONLY="home,search suggestions"` limits the screens.
- `speed.js`: serves the site gzipped and uncompressed, then times page, map and first search results on throttled networks with a 4× slower phone CPU. `LOOK=3000` waits 3 s before tapping search; `PHONEONLY=1` skips desktop.
- `signedout.js`: the page with `claude.use()` returning nothing (signed out on Claude) and with no Claude runtime at all (a plain web host).
- `dots.js`: visits three states, goes back to All states, and counts visible school dots.

## Results
- **100 testers:** 103 of 105 passed, with no page errors. Both misses are test-side: a persona built from an old scraping error ("Graduation Requirements") and a misspelled school name ("University Perparatory") that fuzzy search didn't match.
- **Phone + accessibility:** all 60 runs clean after the fixes below. No sideways scrolling, no axe violations, no contrast failures.
- **Speed (phone, 4× CPU), first search results** (before → after background preload): compressed Wi-Fi 4.7 → 2.7 s, Fast 4G 6.4 → 4.2 s, Slow 4G 17.4 → 14.8 s. Uncompressed Slow 4G: about 51 s (9.8 MB). Page and map show in under 2.5 s everywhere except uncompressed Slow 4G (6 s). The search files (9.8 MB raw, 2.5 MB gzipped) are the bottleneck: even after download, a phone spends about 2.5 s parsing them. Splitting them by state is the real fix.
- **Signed out / plain host:** fixed (see below).

## Fixed in site/index.html
- The map kept school dots for every state visited after returning to All states; now it shows only the chosen state's dots.
- Signed-out visitors (and the page off Claude) got "Ratings are still connecting" forever, "Be the first to rate" on profiles whose ratings they couldn't see, and "Loading…" on My ratings and the console. There's now a bar under the header and plain "Sign in to Claude…" messages.
- Added `<html lang="en">` and a `width=device-width` viewport tag. Without the viewport tag, phones show a shrunken desktop page once the site is hosted on its own domain.
- The "US" map button's spoken name now includes "US"; search suggestion headings and buttons have list roles screen readers expect.
- The rate form's Close button no longer squeezes on phones; footer links have taller tap areas on phones.
- Search files start loading in the background 1.2 s after the map draws (skipped on data saver and 2G).
