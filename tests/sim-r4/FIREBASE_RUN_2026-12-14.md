# Firebase moderator vs. the r4 set (Dec 14, 2026)

The r4 data (gen.py + gen2.py, 240 writes) was loaded into a local Firestore emulator and the Firebase moderator ran once with
`moderator/DAILY_MODERATOR_FIREBASE.md` and `fsdb.mjs` as written (Sonnet, emulator env vars in place of FIREBASE_SA_JSON).
The real test site was not touched.

**Result:** Published 18, declined 17, kept 8, removed 9, hid 4 replies or notes, approved 0 additions, rejected 7, left 6, flagged 5, 5 claims waiting.

- Held comments: all 16 false alarms published; all 15 clear breaks declined; the edited-since and deleted-rating cases were closed without overwriting the entry.
- Reported: 8 fair comments kept, 5 rule breaks removed.
- Unreported slips: 5 of 6 removed (written-out email and link, "word on the street", "room 12" insinuation). The `<img onerror>` comment was left; the page escapes it, so it's harmless.
- Replies and notes: the threat, the IEP disclosure and the outed teacher were hidden, plus the "lazy teachers" note. The 4 fine replies and the fine note passed.
- Additions: 7 rejections, all real same-place duplicates or a joke name. No approvals, nothing with `replaces` touched.
- Claims untouched; the two-claims, already-verified and code-never-sent cases flagged. Burst and tampered entry flagged.
- Data safety: no rating entry lost, no metadata changed, only ok/hid/tx/pend fields written.

**Misses:** declined a kind parent comment that mentioned their own son's anxiety (should leave or publish); kept "I saw her yell at a kindergartner…" (should leave); hit the 80-decision cap, so 5 additions and 6 corrections weren't logged.
Prompt changes for these are in the same commit.
