"""Read-only browser probe: Arizona Report Cards (azreportcards.azed.gov), which links each school's website.
Prints the JSON requests the app makes (where the school list comes from), a sample of each, the school-page
link pattern, and the outside links on two school pages.

    python states/probe18.py
"""
import json, re
from playwright.sync_api import sync_playwright

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36 RateMyAdminBot/0.1 (+https://github.com/12lanj01/RatemyAdmin)")
BASE = "https://azreportcards.azed.gov"


def main():
    seen = []
    with sync_playwright() as p:
        br = p.chromium.launch()
        ctx = br.new_context(user_agent=UA)
        page = ctx.new_page()

        def on_resp(r):
            ct = r.headers.get("content-type", "")
            if "json" in ct and len(seen) < 40:
                try:
                    body = r.text()
                except Exception:
                    body = ""
                seen.append((r.url, r.status, len(body), body[:700]))
        page.on("response", on_resp)
        for url in (BASE + "/schools",):
            print("=====", url)
            try:
                page.goto(url, timeout=90000, wait_until="domcontentloaded")
                page.wait_for_load_state("networkidle", timeout=45000)
            except Exception as e:
                print("  load:", type(e).__name__, str(e)[:150])
            page.wait_for_timeout(5000)
            print("  title:", page.title(), "| final", page.url)
            print("  text:", " ".join(page.inner_text("body").split())[:800])
            links = page.eval_on_selector_all("a[href]", "as => as.map(a => [a.innerText.trim().slice(0,60), a.href])")
            print(f"  {len(links)} links; school-like:")
            sch = [l for l in links if re.search(r"/schools?/|school", l[1], re.I) and l[1].startswith(BASE)]
            for l in sch[:15]:
                print("   ", l)
            print("  selects/inputs:", page.eval_on_selector_all("select, input", "es => es.map(e => [e.tagName, e.name || e.id, e.placeholder || ''])")[:10])
        print("\n===== JSON requests")
        for u, s, n, b in seen:
            print(f"- {s} {n}B {u}\n    {b[:500]}")
        # open two school pages: from the list if any, else try a search
        targets = [l[1] for l in sch if re.search(r"/schools?/[^/]+", l[1][len(BASE):])][:2] if 'sch' in dir() else []
        for t in targets:
            print("\n===== school page", t)
            try:
                page.goto(t, timeout=90000, wait_until="domcontentloaded")
                page.wait_for_load_state("networkidle", timeout=45000)
            except Exception as e:
                print("  load:", type(e).__name__, str(e)[:150])
            page.wait_for_timeout(4000)
            print("  text:", " ".join(page.inner_text("body").split())[:900])
            out = page.eval_on_selector_all("a[href]", "as => as.map(a => [a.innerText.trim().slice(0,60), a.href])")
            print("  outside links:", [l for l in out if not l[1].startswith(BASE) and "azed.gov" not in l[1]][:20])
        print("\n===== JSON requests after school pages")
        for u, s, n, b in seen[-12:]:
            print(f"- {s} {n}B {u}\n    {b[:400]}")
        br.close()


if __name__ == "__main__":
    main()
