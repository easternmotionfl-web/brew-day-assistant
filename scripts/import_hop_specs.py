"""Build warehouse/seeds_reference/hop_specs.csv from two MIT-licensed open datasets.

- HopDatabase by Kasper Andreas Rømer Grøntved (MIT): country, purpose, alpha/beta/oil/cohumulone ranges,
  aroma descriptor tags and 9-axis aroma scores, compiled from growers' published specs (Yakima Chief Hops,
  BarthHaas, Hopsteiner, Crosby Hops), with a source link per hop.
  https://github.com/kasperg3/HopDatabase
- common-beer-data by Wall Brew Co (MIT): substitute lists (uneven quality; curated lists override).
  https://github.com/Wall-Brew-Co/common-beer-data

Pinned to specific commits so the output is reproducible; bump the SHAs to refresh. License texts are in
warehouse/seeds_reference/LICENSES/.

    python scripts/import_hop_specs.py
"""

from __future__ import annotations

import csv
import json
import re
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "warehouse" / "seeds_reference" / "hop_specs.csv"
HOPDB_SHA = "cf9aad4b59fe7c30441550ef703e095f8b1116ab"
WALLBREW_SHA = "f14242a5532e0d1728665d48227c4ae385e087c5"
HOPDB_URL = f"https://raw.githubusercontent.com/kasperg3/HopDatabase/{HOPDB_SHA}/website/public/data/hops.json"
WALLBREW_URL = f"https://raw.githubusercontent.com/Wall-Brew-Co/common-beer-data/{WALLBREW_SHA}/exports/json/hops.json"

AROMA_AXES = {  # HopDatabase axis -> our column suffix
    "Citrus": "citrus", "Tropical Fruit": "tropical", "Stone Fruit": "stone_fruit", "Berry": "berry",
    "Floral": "floral", "Grassy": "grassy", "Herbal": "herbal", "Spice": "spice", "Resin/Pine": "resin_pine",
}
FIELDS = (["hop", "country", "chem_purpose", "alpha_low_pct", "alpha_high_pct", "beta_low_pct", "beta_high_pct",
           "oil_low_ml", "oil_high_ml", "cohumulone_low_pct", "cohumulone_high_pct", "aroma_tags"]
          + [f"aroma_{v}" for v in AROMA_AXES.values()]
          + ["wallbrew_substitutes", "spec_sources", "source_url"])


COUNTRIES = {"USA": "United States", "US": "United States", "UK": "United Kingdom",
             "Great Britain": "United Kingdom", "England": "United Kingdom", "NZ": "New Zealand"}


def fetch_json(url: str):
    with urllib.request.urlopen(url, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def canonical(name: str) -> str:
    """'El dorado' -> 'El Dorado', 'Hallertauer mittelfrüh' -> 'Hallertauer Mittelfrüh'."""
    acronyms = {"ctz": "CTZ"}
    return " ".join(acronyms.get(w.lower(), w if w.isupper() or any(c.isdigit() for c in w) else w[:1].upper() + w[1:])
                    for w in name.strip().split())


def key(name: str) -> str:
    """Loose match key: lowercase letters/digits, drop a trailing ' US' marker and plural s."""
    k = re.sub(r"\s+us$", "", name.strip().lower())
    k = re.sub(r"[^a-z0-9]", "", k)
    return k[:-1] if k.endswith("s") else k


def num(v) -> str:
    return "" if v in (None, "", 0, 0.0) else f"{float(v):g}"


def main() -> None:
    hopdb = fetch_json(HOPDB_URL)
    wall = fetch_json(WALLBREW_URL)
    subs = {key(h["hop"]["name"]): h["hop"].get("substitutes", "") for group in wall.values() for h in group}

    rows, seen = [], set()
    for h in sorted(hopdb, key=lambda x: x["name"].lower()):
        name = canonical(h["name"])
        if name in seen:
            continue
        seen.add(name)
        aromas = h.get("aromas") or {}
        has_scores = any(aromas.values())
        row = {
            "hop": name,
            "country": COUNTRIES.get(h.get("country", "").strip(), h.get("country", "").strip()),
            # HopDatabase classifies purpose from chemistry (alpha level etc.), not brewing tradition.
            "chem_purpose": (h.get("brewing_stats") or {}).get("brewing_purpose", "").lower(),
            "alpha_low_pct": num(h.get("alpha_from")), "alpha_high_pct": num(h.get("alpha_to")),
            "beta_low_pct": num(h.get("beta_from")), "beta_high_pct": num(h.get("beta_to")),
            "oil_low_ml": num(h.get("oil_from")), "oil_high_ml": num(h.get("oil_to")),
            "cohumulone_low_pct": num(h.get("co_h_from")), "cohumulone_high_pct": num(h.get("co_h_to")),
            "aroma_tags": ";".join(t.strip() for t in h.get("notes") or [] if t.strip()),
            # Wall Brew substitute lists are uneven (e.g. Saaz -> Centennial); curated lists override them.
            "wallbrew_substitutes": "; ".join(s.strip() for s in subs.get(key(name), "").split(",") if s.strip()),
            "spec_sources": h.get("source", ""),
            "source_url": h.get("href", ""),
        }
        for axis, col in AROMA_AXES.items():
            row[f"aroma_{col}"] = f"{aromas.get(axis, 0):g}" if has_scores else ""
        rows.append(row)

    with open(OUT, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} hops -> {OUT.relative_to(ROOT)} "
          f"({sum(bool(r['wallbrew_substitutes']) for r in rows)} with substitutes, "
          f"{sum(bool(r['aroma_citrus']) for r in rows)} with aroma scores)")


if __name__ == "__main__":
    main()
