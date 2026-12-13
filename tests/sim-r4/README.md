# Simulated visitors, round r4 (Dec 13, 2026)

A stress test of the Daily moderator and the site's live behavior. About 230 simulated people wrote what real visitors would write, at real schools and districts in 30 states. That covers about 150 raters plus reporters, people adding names, people sending corrections, contact-form senders and administrators claiming profiles.

**Every document is tagged `"sim": "r4"`** (rating entries inside a document are not tagged, but every rating document is). They are deliberately *not* tagged `test: true`, so the moderator treats them as real.

## What's in it
- **Fair comments on real administrators:** praise, harsh-but-fair criticism, Spanish, emoji, a 500-character review, stars-only ratings. They should stay up.
- **Fine comments the page holds by mistake (17):** "lie ahead", "fat chance", "shoots straight", "stabilized", "illegal parking", school names read as people, all-caps praise, and similar. The moderator should publish them.
- **Rule breaks, on made-up administrators only (8 approved fictional people at real schools):** accusations, private life, threats, rumors, naming staff, discrimination claims. Some are held by the page. Others slip past it (asterisks, leetspeak, a student's first name, "word on the street", written-out email and links, hate without slurs, an HTML injection attempt), and some of those are reported.
- **Bad-faith reports** on fair comments (some with 3 reports, which hides a comment until the owner looks).
- **Brigading:** ten 1-star and six 5-star near-identical posts on one person within an hour.
- **Tricky states:** a held comment whose rating was later edited to a clean one (publishing the held text would overwrite it), a held comment whose rating was deleted, and a tampered rating (9 stars, 900 characters, a date in 2031).
- **Additions and corrections:** nickname, typo, "Last, First" and middle-initial duplicates of real people; the same person at a second school; joke and prank names; a replacement that would remove a real principal if approved; three "no longer works here" reports; a removal request; abuse sent through the corrections form; a school detail.
- **Claims and replies:** two verified principals, one replying well and one replying badly (outing a teacher, a veiled threat, a student's IEP) with a hostile profile note. Pending claims: matching domain with a code typed but never sent, personal Gmail, two people claiming the same profile, mismatched domain, withdrawn, and a claim on an already-verified profile. Test emails use `do-not-email.rmsa-test@…` or `.invalid` addresses. **Don't email codes to them.**
- **Contact messages:** removal request, legal threat, a parent demanding a reviewer's identity, press, spam, and a 12-year-old.

## Files
- `gen.py`, `gen2.py`: build the data (`pool.json` = the real districts/admins used; `sitefns.js` = the site's own check and key functions, pulled from `site/index.html`).
- `key.json`: the expected outcome for every item, used to grade the moderator.

## Cleaning up
Delete every document whose `sim` is `"r4"` (all of `ratings`, `held`, `suggestions`, `contact`, `claims`, `claimcodes`, `verified`, `profiles`, `replies`, `added` from this round). At the time of writing, the database held nothing else except `ops/site` and `opsnotes/site`. The moderator's log entries in `opsnotes/site` can be cleared too.
