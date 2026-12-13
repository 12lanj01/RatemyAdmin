"""Read-only: download the state files the audit found problems in and show their real layout,
so each loader can read every person's own position instead of the file's default title.

    python states/probe13.py SD,TN,KS,PA,OK,CO,NE,TX,LA,NM,MN,MI,VT
"""
import collections, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import adapters  # noqa: E402
import auto  # noqa: E402

LOOK = re.compile(r"title|position|pos\b|role|job|type|assign|contact|desc|categ|level|class", re.I)
WATCH = re.compile(r"eagle butte|avon|prague|anderson county|rock creek|glendale|grassland|wray|albuquerque", re.I)


def show(st, i, rows, kind, default):
    print(f"\n==== {st} source {i}: kind={kind} default={default!r} rows={len(rows)}")
    if not rows:
        return
    cols = list(rows[0])
    print("columns:", cols)
    for c in cols:
        vals = collections.Counter((r.get(c) or "").strip() for r in rows)
        if LOOK.search(c) or len(vals) <= 40:
            print(f"  [{c}] {len(vals)} distinct:", vals.most_common(25))
    print("first rows:")
    for r in rows[:4]:
        print("  ", {k: v for k, v in r.items() if v})
    hits = [r for r in rows if WATCH.search(" ".join(str(v) for v in r.values()))]
    print(f"rows mentioning watched orgs ({len(hits)}):")
    for r in hits[:14]:
        print("  ", {k: v for k, v in r.items() if v})


def main():
    want = (sys.argv[1] if len(sys.argv) > 1 else "SD").upper().split(",")
    for st in want:
        for i, (fetch, kind, default, opts) in enumerate(auto.STATES.get(st, [])):
            try:
                got, url = fetch()
                rows = got if isinstance(got, list) else auto.smart_table(got, **opts)
                print(f"\n{st} source {i} url: {url}")
                show(st, i, rows, kind, default)
            except Exception as e:
                print(f"\n{st} source {i}: failed {type(e).__name__}: {str(e)[:300]}")
        if st in adapters.ADAPTERS and st not in auto.STATES:
            print(f"\n{st}: has its own loader in adapters.py (not auto); look at its code instead")


if __name__ == "__main__":
    main()
