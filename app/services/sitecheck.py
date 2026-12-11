"""A quick health check of a lead's homepage, and a one-page report to show them."""
import html as html_lib
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from app.services.research import _fetch_home

# id -> (points, good title, bad title, why it matters, how to fix it)
CHECKS = {
    "phone": (20, "Works on phones", "Not set up for phones", "Most visitors use a phone, and a page that needs pinching gets closed.", "Use a layout that adapts to the screen."),
    "secure": (15, "Secure connection", "Not secure", "Browsers warn visitors that the site is not secure.", "Add a free security certificate."),
    "speed": (15, "Answers quickly", "Slow to answer", "People leave when a page takes more than a few seconds.", "Use faster hosting and caching."),
    "contact": (15, "Easy to contact", "Hard to contact", "Visitors who are ready to buy cannot find a form, email or phone number.", "Put a form or phone number on the homepage."),
    "title": (10, "Clear page title", "Weak page title", "The title is the headline people see in Google.", "Write a title of 15 to 65 characters with what you do and where."),
    "description": (10, "Has a search description", "No search description", "Google has to guess what to show under your name.", "Write one inviting sentence for search results."),
    "images": (5, "Pictures are described", "Pictures have no descriptions", "Google and blind visitors cannot tell what the pictures show.", "Add a short description to each picture."),
    "sharing": (5, "Looks good when shared", "Plain when shared", "Links sent on WhatsApp or Facebook show no picture.", "Add a sharing picture."),
    "fresh": (5, "Looks up to date", "Looks out of date", "An old year in the footer makes people wonder if you are still open.", "Update the year and the latest news."),
}


def inspect(page: str, final_url: str, seconds: float, year: int | None = None) -> dict:
    soup = BeautifulSoup(page, "html.parser")
    year = year or datetime.now(timezone.utc).year

    def meta(**attrs):
        tag = soup.find("meta", attrs={k: re.compile(rf"^{v}$", re.I) for k, v in attrs.items()})
        return (tag.get("content") or "").strip() if tag else ""

    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    links = [a["href"].strip().lower() for a in soup.find_all("a", href=True)]
    images = soup.find_all("img")
    described = sum(1 for i in images if i.get("alt") is not None)
    years = [int(y) for m in re.findall(r"(?:©|&copy;|copyright)[^<\n]{0,40}", soup.get_text(" "), re.I) for y in re.findall(r"20\d\d", m)]
    ok = {
        "phone": bool(meta(name="viewport")),
        "secure": urlparse(final_url).scheme == "https",
        "speed": seconds < 3,
        "contact": bool(soup.find("form")) or any(x.startswith(("tel:", "mailto:")) or "wa.me/" in x or "contact" in x for x in links),
        "title": 15 <= len(title) <= 65,
        "description": len(meta(name="description")) >= 50,
        "images": not images or described / len(images) >= 0.8,
        "sharing": bool(meta(property="og:image")),
        "fresh": not years or max(years) >= year - 1,
    }
    checks = [{"id": k, "ok": ok[k], "title": good if ok[k] else bad, "why": why, "fix": fix}
              for k, (_, good, bad, why, fix) in CHECKS.items()]
    return {"url": final_url, "score": sum(CHECKS[k][0] for k in ok if ok[k]), "seconds": round(seconds, 1),
            "checks": checks, "checked_at": datetime.now(timezone.utc).isoformat()}


def check(url: str) -> dict:
    start = time.monotonic()
    final_url, page = _fetch_home(url)
    return inspect(page, final_url, time.monotonic() - start)


def report(company: str, result: dict, sender: dict) -> str:
    """A single printable page. Everything in it is escaped, because it comes from public sites."""
    e = lambda s: html_lib.escape(str(s or ""))  # noqa: E731
    bad, good = [c for c in result["checks"] if not c["ok"]], [c for c in result["checks"] if c["ok"]]
    by = " · ".join(e(sender.get(k)) for k in ("sender_name", "sender_business") if sender.get(k))
    problems = "".join(f"<li><h3>{e(c['title'])}</h3><p>{e(c['why'])}</p><p class=fix><b>Fix:</b> {e(c['fix'])}</p></li>" for c in bad)
    fine = "".join(f"<li>{e(c['title'])}</li>" for c in good)
    offer = f"<footer><b>{by}</b><p>{e(sender.get('sender_offer'))}</p></footer>" if by else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Website check: {e(company)}</title><style>
*{{box-sizing:border-box;margin:0}}body{{font:16px/1.5 system-ui,sans-serif;color:#10231c;max-width:760px;margin:auto;padding:48px 28px;-webkit-print-color-adjust:exact;print-color-adjust:exact}}
header{{display:flex;gap:24px;align-items:center;background:#10231c;color:#fff;border-radius:16px;padding:28px;margin-bottom:32px}}header>b{{font-size:44px;color:#f2b21b;white-space:nowrap}}header small{{font-size:18px}}
h1{{font-size:26px;line-height:1.2}}header p{{opacity:.8;overflow-wrap:anywhere}}h2{{margin:28px 0 12px;font-size:20px}}ul{{list-style:none;padding:0}}
.bad li{{border-left:4px solid #f2b21b;padding:4px 0 4px 16px;margin-bottom:18px;break-inside:avoid}}h3{{font-size:17px}}.fix{{margin-top:4px}}.good li::before{{content:"✓ ";color:#2f7a55;font-weight:700}}
footer{{margin-top:36px;border-top:1px solid #ccd6cf;padding-top:18px}}.tip{{font-size:13px;opacity:.65;margin-top:24px}}@media print{{.tip{{display:none}}body{{padding:0}}}}</style></head><body>
<header><b>{int(result['score'])}<small>/100</small></b><div><h1>Website check for {e(company)}</h1><p>{e(result['url'])} · {e(result['checked_at'][:10])}</p></div></header>
{f'<h2>Worth fixing</h2><ul class=bad>{problems}</ul>' if bad else '<h2>Nothing big to fix</h2>'}
{f'<h2>Already good</h2><ul class=good>{fine}</ul>' if good else ''}
{offer}<p class="tip">To save as a PDF, press Ctrl+P (Cmd+P on a Mac).</p></body></html>"""
