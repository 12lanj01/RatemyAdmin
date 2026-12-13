"""Turn the test store into live-database writes, every document and rating entry marked test:true.
Writes JSON files under live/ and a writes.json plan (collection, doc_id, file) plus a cleanup.json plan."""
import json, os, glob, sys
SW = os.path.dirname(os.path.abspath(__file__))
store = json.load(open(f"{SW}/store.json"))
for f in glob.glob(f"{SW}/ai/*/store-after.json"):          # AI testers' own additions on top of the base
    base = json.load(open(os.path.join(os.path.dirname(f), "base-store.json")))
    for k, v in json.load(open(f)).items():
        if k not in base or base[k] != v:
            if k.startswith("ratings/") and k in store:     # fold their rating entries into the shared doc
                store[k].setdefault("r", {}).update(v.get("r", {}))
                for fld in ("rp", "gone"):
                    if fld in v: store[k].setdefault(fld, {}).update(v[fld])
            else:
                store[k] = v
os.makedirs(f"{SW}/live", exist_ok=True)
writes = []
for path, data in sorted(store.items()):
    parts = path.split("/")
    col, doc = "/".join(parts[:-1]), parts[-1]
    d = json.loads(json.dumps(data))
    d["test"] = True
    if col == "ratings":
        for e in (d.get("r") or {}).values():
            if isinstance(e, dict): e["test"] = True
    fn = f"{SW}/live/{path.replace('/', '__')}.json"
    json.dump(d, open(fn, "w"))
    writes.append({"collection": col, "doc_id": doc, "file": fn})
json.dump(writes, open(f"{SW}/live/writes.json", "w"), indent=1)
by = {}
for w in writes: by[w["collection"].split("/")[0]] = by.get(w["collection"].split("/")[0], 0) + 1
print(len(writes), "documents:", by)
