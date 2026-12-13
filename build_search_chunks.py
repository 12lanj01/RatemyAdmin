"""Split the national search files into small pieces that load as you type (for real hosting).

Reads site/data/search-places.json and search-people.json (from build_search.py) and writes, into OUT_DIR:
  base.json   {v: every distinctive word, sorted; nick; gen: generic words; m: {prefix: file number}; asOf}
  N.json      {o: places [name, kind, fips, idx, city], p: people [name, role, fips, si, di, ai, place name]}

The page matches what you type against the word list first (prefixes, nicknames, typos, sound-alikes, as before),
then fetches only the pieces holding those words. Generic words ("school", "elementary") don't pick pieces.

    python build_search_chunks.py [data_dir] [out_dir]      # default: site/data  site/data/search
"""
import json, os, re, sys, unicodedata
from collections import defaultdict

STOP = {"dr", "mr", "mrs", "ms", "miss", "jr", "sr", "ii", "iii", "iv", "phd", "edd", "the", "of", "and"}
# words in so many school names that they can't narrow a search on their own; must match GEN in site/index.html's base.json use
GEN = sorted(set("""school schools elementary elem high middle academy district center charter county junior senior
community public city early learning intermediate isd cisd usd cusd sd csd ufsd for primary preparatory prep education
college area union unified consolidated independent regional township twp borough hs es at in a""".split()))
SPLIT_OVER = 300_000   # a two-letter piece bigger than this is split by three letters
FILE_TARGET = 150_000  # small neighboring pieces are packed into files of about this size


def norm(s):
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"['’`.]", "", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def toks(s):
    return [t for t in norm(s).split() if t and t not in STOP]


def distinct(ts):
    g = set(GEN)
    return [t for t in ts if t not in g] or ts


def size(rows):
    return len(json.dumps(rows, separators=(",", ":"), ensure_ascii=False).encode())


def main(data_dir="site/data", out_dir=None):
    out_dir = out_dir or os.path.join(data_dir, "search")
    O = json.load(open(os.path.join(data_dir, "search-places.json")))
    P = json.load(open(os.path.join(data_dir, "search-people.json")))
    org = {}
    for o in O["o"]:
        org[(o[2], o[1], o[3])] = o[0]
    docs = []   # (row, kind, words that pick pieces)
    for o in O["o"]:
        docs.append((o, "o", distinct(toks(o[0]) + toks(o[4]))))
    for p in P["p"]:
        name = org.get((p[2], 0, p[3])) if p[3] >= 0 else org.get((p[2], 1, p[4]))
        docs.append((p + [name or ""], "p", distinct(toks(p[0]))))

    vocab = sorted({t for _, _, ws in docs for t in ws})
    by2 = defaultdict(list)
    for i, (row, kind, ws) in enumerate(docs):
        for k in {t[:2] for t in ws}:
            by2[k].append(i)
    split = {k for k, ids in by2.items() if size([docs[i][0] for i in ids]) > SPLIT_OVER}

    def key(t):
        return t[:3] if t[:2] in split and len(t) >= 3 else t[:2]

    pieces = defaultdict(set)
    for i, (row, kind, ws) in enumerate(docs):
        for t in ws:
            pieces[key(t)].add(i)

    os.makedirs(out_dir, exist_ok=True)
    for f in os.listdir(out_dir):
        if re.fullmatch(r"\d+\.json|base\.json", f):
            os.remove(os.path.join(out_dir, f))
    manifest, files, cur, cur_size = {}, [], set(), 0

    def flush():
        nonlocal cur, cur_size
        if not cur:
            return
        n = len(files)
        ids = sorted(cur)
        body = {"o": [docs[i][0] for i in ids if docs[i][1] == "o"], "p": [docs[i][0] for i in ids if docs[i][1] == "p"]}
        with open(os.path.join(out_dir, f"{n}.json"), "w") as fh:
            json.dump(body, fh, separators=(",", ":"), ensure_ascii=False)
        files.append(size(body))
        cur, cur_size = set(), 0

    for k in sorted(pieces):
        ids = pieces[k]
        s = size([docs[i][0] for i in ids])
        if cur and cur_size + s > FILE_TARGET:
            flush()
        cur |= ids
        cur_size += s
        manifest[k] = len(files)
    flush()
    base = {"v": vocab, "nick": O["nick"], "gen": GEN, "m": manifest, "asOf": O.get("asOf")}
    with open(os.path.join(out_dir, "base.json"), "w") as fh:
        json.dump(base, fh, separators=(",", ":"), ensure_ascii=False)
    print(f"search pieces: {len(files)} files (largest {max(files)//1024} KB, total {sum(files)//1024} KB), "
          f"{len(vocab):,} words, base {os.path.getsize(os.path.join(out_dir, 'base.json'))//1024} KB")


if __name__ == "__main__":
    main(*sys.argv[1:])
