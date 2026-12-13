"""Refresh style-guide data (numbers, names and tags only).

    python scripts/fetch_style_guides.py --bjcp   # -> warehouse/seeds_bjcp/style_guide_bjcp.csv (git-ignored)
    python scripts/fetch_style_guides.py --ba     # -> warehouse/seeds_reference/style_guide_ba.csv (committed)

BJCP: the guidelines are Copyright 2021, Beer Judge Certification Program, Inc. This project keeps them on
your machine for personal educational use; don't commit or publish them without BJCP's permission.
Brewers Association: free use with credit; the CLI prints the credit line (`brewday about`).

Runs on your own machine. It waits between requests and identifies itself in the User-Agent.
"""

from __future__ import annotations

import argparse
import csv
import time
import urllib.request
from pathlib import Path

from brewday.style_sources import (BA_FIELDS, BJCP_FIELDS, html_to_lines, parse_ba, parse_bjcp_listing,
                                   unique_bjcp_ids)

ROOT = Path(__file__).resolve().parents[1]
UA = "brew-day-assistant/0.1 (personal homebrew project; github.com/easternmotionfl-web/brew-day-assistant)"
BA_URL = "https://www.brewersassociation.org/edu/brewers-association-beer-style-guidelines/"
BJCP_URL = "https://www.bjcp.org/style/2021/beer/?pg={page}"


def get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", errors="replace")


def write(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} styles -> {path.relative_to(ROOT)}")


def fetch_bjcp(pages: int) -> None:
    rows = []
    for page in range(1, pages + 1):
        found = parse_bjcp_listing(get(BJCP_URL.format(page=page)))
        print(f"  page {page}: {len(found)} styles")
        if not found:
            break
        rows += found
        time.sleep(1.5)
    write(ROOT / "warehouse" / "seeds_bjcp" / "style_guide_bjcp.csv", BJCP_FIELDS, unique_bjcp_ids(rows))


def fetch_ba() -> None:
    write(ROOT / "warehouse" / "seeds_reference" / "style_guide_ba.csv", BA_FIELDS,
          parse_ba(html_to_lines(get(BA_URL))))
    print("Update ba_guide_year in warehouse/dbt_project.yml and BA_YEAR in src/brewday/reference.py "
          "if the edition changed.")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--bjcp", action="store_true", help="fetch BJCP 2021 beer styles (local only)")
    p.add_argument("--ba", action="store_true", help="fetch the current Brewers Association guidelines")
    p.add_argument("--bjcp-pages", type=int, default=10)
    args = p.parse_args()
    if not (args.bjcp or args.ba):
        p.error("choose --bjcp and/or --ba")
    if args.bjcp:
        fetch_bjcp(args.bjcp_pages)
    if args.ba:
        fetch_ba()


if __name__ == "__main__":
    main()
