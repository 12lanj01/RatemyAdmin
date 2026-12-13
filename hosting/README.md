# Firebase hosting (test address)

This folder runs the site on Firebase instead of inside Claude: Firebase Hosting serves the pages, Firestore stores
ratings and everything else the page saves, and Firebase Auth gives each visitor a quiet anonymous id.
`site/index.html` is unchanged in how it saves data: `src/adapter.js` answers the page's `window.claude.use("db" | "user" | "downloads")`
calls with Firebase. The same `site/` still publishes as the Claude artifact.

What the build does (`npm run build`):
- copies `site/` into `public/`, minus the two ~10 MB search files;
- splits search into ~230 small pieces plus a word list (`build_search_chunks.py`); typing loads only the pieces it needs
  (a typical search fetches 100–250 KB compressed instead of about 2.6 MB);
- bundles the adapter into `public/fb/fb.js` and adds it before the page's script;
- marks every page `noindex` and adds a `robots.txt` that blocks crawlers (test address);
- writes `build/firestore.rules` with the owner's id filled in.

Nothing about the Firebase project is stored in the repo: the page reads its settings from Hosting's own
`/__/firebase/init.json`, and the owner's id comes from a git-ignored `.owner` file (or `OWNER_UID`).

## One-time setup (owner)
1. **New Google account** for the site only, on a personal device and network: a neutral name such as "RMSA Admin",
   2-step verification on. Don't use a school account.
2. **Firebase project:** signed in as that account, go to console.firebase.google.com → *Create a project*.
   Pick a neutral project id (for example `rmsa-test-4821`): it becomes the test address `https://<id>.web.app`.
   Turn Google Analytics off. Stay on the free Spark plan (no card).
3. **Authentication** → Get started → Sign-in method: turn on **Anonymous** and **Google**.
4. **Firestore Database** → Create database → Standard edition, **production mode**, location `nam5 (United States)`.
   The location can't be changed later.
5. **Project settings** → *Your apps* → add a **Web app** (the `</>` icon), nickname "site", tick
   *Also set up Firebase Hosting*. Skip the code it shows; the site reads it automatically.
6. **On your computer** (Node 20+ and Python 3), from this `hosting/` folder:
   ```
   npm install
   npx firebase login          # sign in with the NEW account
   npx firebase use --add      # pick the project, alias "default"
   npm run deploy
   ```
7. **Make yourself the owner:** open `https://<id>.web.app/#signin` and sign in with the new account.
   In the Firebase console → Authentication → Users, copy that account's **User UID** into a file named `.owner`
   in this folder (one line), then `npm run deploy` again. Now `https://<id>.web.app/#console` opens the console.

`#signin` also lets a verified administrator keep their profile on more than one device; `#signout` goes back to a
fresh anonymous id.

## Testing on your own computer
`npm test` runs the access-rule tests against the Firestore emulator. `npm run serve` serves the site at
http://127.0.0.1:5000 against local emulators (needs Java 21+). Emulator-only: setting
`localStorage.rmsaTestLogin` to an emulator email/password user (password `test-password`) signs in as that user,
because the Google pop-up needs Google's servers.

## Access rules (firestore.rules)
Same 17 rules as the artifact (HANDOFF.md), plus:
- **ratings:** each visitor can change only their own entry. The entry id is `r` + SHA-256(sign-in id + "|" + document id),
  which the rules recompute, so readers still can't link one person's ratings across administrators. Stars must be 1–5;
  comments ≤ 500 characters; visitors can't change the owner's hide/approve flags.
- **reports** are stored per reporter (`rp.<reporter>.<comment>`) so the rules can check them; the adapter flips them back.
- **claims:** a visitor can't mark their own claim approved.
- **profiles and replies:** only the person the owner verified for that profile.

## Free plan limits (checked Dec 13, 2026 on firebase.google.com/pricing and /docs/auth/limits)
- Firestore: 1 GiB stored, 50K reads, 20K writes, 20K deletes a day, 10 GiB/month outbound.
- Hosting: 10 GB stored, **360 MB/day** transfer; over the limit, the site is switched off until the next period unless the
  project is on Blaze.
- Auth: anonymous and Google sign-in included; 100 new accounts per hour per IP address; email-link sign-in only 5 emails a day.
- Cloud Functions and Cloud Storage: Blaze plan only.

## Known gaps before a real launch
- The comment check still runs in the browser. Moving it into a Cloud Function (HANDOFF step 3) needs the Blaze plan.
- Ratings are one per browser id. Clearing browser data or switching browsers gives a new id, which is easier than
  the Claude version (one per Claude account). Options: App Check, or require sign-in to rate.
- Every visit reads all `added` and `verified` documents. Fine at test scale; fold them into one summary document before launch.
- The Daily moderator still reads the Claude artifact's database, not Firestore.
- The domain still points nowhere new; pointing ratemyschooladmin.com here waits on the lawyer.
