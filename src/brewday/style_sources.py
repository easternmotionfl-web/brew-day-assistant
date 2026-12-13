"""Parsers for published style guides: numbers, names and tags only (no descriptive text).

Used by scripts/fetch_style_guides.py to refresh:
- warehouse/seeds_reference/style_guide_ba.csv   Brewers Association guidelines (public; credit required)
- warehouse/seeds_bjcp/style_guide_bjcp.csv      BJCP guidelines (local, personal educational use only)

Pure stdlib so it runs anywhere; the network fetch lives in the script, not here, so tests use fixtures.
"""

from __future__ import annotations

import html
import re

BA_FIELDS = ["guide_style", "og_low", "og_high", "fg_low", "fg_high", "abv_low", "abv_high",
             "ibu_low", "ibu_high", "srm_low", "srm_high"]
BJCP_FIELDS = ["guide_style_id", "bjcp_code", "guide_style", "category", "og_low", "og_high", "fg_low",
               "fg_high", "abv_low", "abv_high", "ibu_low", "ibu_high", "srm_low", "srm_high", "tags", "url"]

_NUM = r"([\d.]+)\s*[-–]\s*([\d.]+)"
_BA = {
    "og": re.compile(r"Original Gravity \(°Plato\)\s*" + _NUM),
    "fg": re.compile(r"Final Gravity \(°Plato\)\s*" + _NUM),
    "abv": re.compile(r"Alcohol by Weight \(Volume\)\s*[\d.]+%\s*[-–]\s*[\d.]+%\s*\(([\d.]+)%\s*[-–]\s*([\d.]+)%\)"),
    "ibu": re.compile(r"Bitterness \(IBU\)\s*" + _NUM),
}
_BA_SRM = re.compile(r"Color SRM \(EBC\)\s*([\d.]+)\s*(?:[-–]\s*([\d.]+)|\+)")


def html_to_lines(page: str) -> list[str]:
    """Visible text of an HTML page, one block per line."""
    page = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", page)
    page = re.sub(r"\s+", " ", page)  # source line breaks aren't text breaks; blocks are
    page = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h[1-6]|tr|section|article)>", "\n", page)
    text = html.unescape(re.sub(r"<[^>]+>", " ", page))
    return [re.sub(r"\s+", " ", line).strip() for line in text.split("\n") if line.strip()]


def parse_ba(lines: list[str]) -> list[dict]:
    """Brewers Association guidelines page text -> one row per style with numeric ranges.

    Each style is its name, then 'Color: ...' and other attribute lines, then one stats line that starts
    with 'Original Gravity'. Ranges that 'vary with style' come out blank; 'SRM 40+' is low 40, no high.
    """
    rows, current, seen = [], None, set()
    for i, line in enumerate(lines):
        if line.startswith("Color:") and i and ":" not in lines[i - 1]:
            current = lines[i - 1]
        if not line.startswith("Original Gravity") or current is None or current in seen:
            continue
        seen.add(current)
        row = {"guide_style": current}
        for key, rx in _BA.items():
            m = rx.search(line)
            row[f"{key}_low"], row[f"{key}_high"] = (m.group(1), m.group(2)) if m else ("", "")
        m = _BA_SRM.search(line)
        row["srm_low"], row["srm_high"] = (m.group(1), m.group(2) or "") if m else ("", "")
        rows.append(row)
    return rows


_ARTICLE = re.compile(r"(?is)<article\b.*?</article>")
_H1 = re.compile(r"(?is)<h1[^>]*>(.*?)</h1>")
_HREF = re.compile(r'(?i)href="([^"]+)"')
_STAT = re.compile(r"(?is)<h3[^>]*>\s*(IBU|SRM|OG|FG|ABV)\s*</h3>.*?<p[^>]*>(.*?)</p>")
_TAG = re.compile(r'(?is)<a[^>]+href="[^"]*/style-tags/[^"]*"[^>]*>(.*?)</a>')
_RANGE = re.compile(r"^([\d.]+)%?\s*[-–]\s*([\d.]+)%?$")


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def parse_bjcp_listing(page: str) -> list[dict]:
    """One BJCP 2021 style-listing page (bjcp.org/style/2021/beer/?pg=N) -> rows of codes, ranges, tags."""
    rows = []
    for art in _ARTICLE.findall(page):
        h1 = _H1.search(art)
        if not h1:
            continue
        m = re.match(r"^(\d+[A-Z])\.\s*(.+)$", _text(h1.group(1)))
        if not m:
            continue  # category headers ("20. American Porter and Stout")
        href = _HREF.search(h1.group(1))
        url = href.group(1) if href else ""
        cat = re.search(r"/style/2021/(\d+)/", url)
        row = {"guide_style_id": m.group(1), "bjcp_code": m.group(1), "guide_style": m.group(2),
               "category": cat.group(1) if cat else "", "url": url}
        stats = {k: _text(v) for k, v in _STAT.findall(art)}
        for key in ("OG", "FG", "ABV", "IBU", "SRM"):
            r = _RANGE.match(stats.get(key, ""))
            row[f"{key.lower()}_low"], row[f"{key.lower()}_high"] = (r.group(1), r.group(2)) if r else ("", "")
        row["tags"] = ";".join(_text(t) for t in _TAG.findall(art))
        rows.append(row)
    return rows


def unique_bjcp_ids(rows: list[dict]) -> list[dict]:
    """21B and 27A cover several sub-styles: make their ids '21B:<url slug>' so every row is unique."""
    from collections import Counter
    counts = Counter(r["bjcp_code"] for r in rows)
    for r in rows:
        if counts[r["bjcp_code"]] > 1:
            r["guide_style_id"] = f"{r['bjcp_code']}:{r['url'].rstrip('/').split('/')[-1]}"
    return rows
