"""Your brewery at a glance: its name and the headline numbers for the Home screen.

The name lives in brewery.toml next to your batch CSVs, so it stays private with your data
(warehouse/seeds_private/ is git-ignored); the sample data has no name and shows a default.

    [brewery]
    name = "The Brewdio"

Totals match mart_brewery_summary: every batch counts as brewed, a batch counts as rated once anyone
has rated it, and the average rating is the mean of the rated batches' scores (fct_batches.avg_overall,
the brewer/guest blend from brewday.ratings).
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from statistics import mean

DEFAULT_NAME = "Brew Day"


@dataclass
class BrewerySummary:
    name: str
    beers_brewed: int
    beers_rated: int
    average_rating: float | None


def brewery_name(seed_dir: str | Path) -> str:
    path = Path(seed_dir) / "brewery.toml"
    if not path.exists():
        return DEFAULT_NAME
    with open(path, "rb") as fh:
        return (tomllib.load(fh).get("brewery", {}).get("name") or "").strip() or DEFAULT_NAME


def brewery_summary(batches, seed_dir: str | Path) -> BrewerySummary:
    from .ratings import round2
    scores = [b.overall for b in batches if b.overall is not None]
    return BrewerySummary(brewery_name(seed_dir), len(batches), len(scores),
                          round2(mean(scores)) if scores else None)
