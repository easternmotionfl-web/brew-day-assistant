"""Load batch history from the warehouse seed CSVs (or your own exports with the same columns)."""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from statistics import mean

from . import calcs


@dataclass
class Batch:
    batch_id: int
    name: str
    style: str
    style_family: str
    brew_date: date
    mash_temp_f: float
    actual_og: float
    actual_fg: float
    target_efficiency_pct: float
    volume_into_fermenter_gal: float
    yeast: str
    volume_packaged_gal: float | None
    ingredient_cost_usd: float
    hops: list[str] = field(default_factory=list)
    fermentables: list[tuple[float, float, bool]] = field(default_factory=list)
    scores: list[dict] = field(default_factory=list)

    @property
    def actual_efficiency_pct(self) -> float:
        """Brewhouse efficiency recalculated from the grain bill and measured OG."""
        return 100 * calcs.brewhouse_efficiency(
            self.fermentables, self.actual_og, self.volume_into_fermenter_gal)

    @property
    def abv(self) -> float:
        return calcs.abv(self.actual_og, self.actual_fg)

    @property
    def overall(self) -> float | None:
        vals = [s["overall"] for s in self.scores]
        return mean(vals) if vals else None

    @property
    def tasting_notes(self) -> str:
        return " ".join(s["notes"] for s in self.scores).lower()

    @property
    def brew_again(self) -> bool:
        return any(s["would_brew_again"] for s in self.scores)


def _read(path: Path) -> list[dict]:
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


def load_history(seed_dir: str | Path) -> list[Batch]:
    seed_dir = Path(seed_dir)
    hops = defaultdict(list)
    for row in _read(seed_dir / "batch_hops.csv"):
        name = row["hop"]
        if name not in hops[int(row["batch_id"])]:
            hops[int(row["batch_id"])].append(name)

    ferms = defaultdict(list)
    for row in _read(seed_dir / "batch_fermentables.csv"):
        ferms[int(row["batch_id"])].append(
            (float(row["lbs"]), float(row["ppg"]), row["is_mashed"].strip().lower() == "true"))

    scores = defaultdict(list)
    for row in _read(seed_dir / "tastings.csv"):
        scores[int(row["batch_id"])].append({
            "overall": float(row["overall"]),
            "mouthfeel": float(row["mouthfeel"]),
            "would_brew_again": row["would_brew_again"].strip().lower() == "true",
            "notes": row["notes"],
        })

    batches = []
    for row in _read(seed_dir / "batches.csv"):
        bid = int(row["batch_id"])
        batches.append(Batch(
            batch_id=bid,
            name=row["batch_name"],
            style=row["style"],
            style_family=row["style_family"],
            brew_date=date.fromisoformat(row["brew_date"]),
            mash_temp_f=float(row["mash_temp_f"]),
            actual_og=float(row["actual_og"]),
            actual_fg=float(row["actual_fg"]),
            target_efficiency_pct=float(row["target_efficiency_pct"]),
            volume_into_fermenter_gal=float(row["volume_into_fermenter_gal"]),
            yeast=row["yeast"],
            volume_packaged_gal=float(row["volume_packaged_gal"]) if row["volume_packaged_gal"] else None,
            ingredient_cost_usd=float(row["ingredient_cost_usd"]),
            hops=hops[bid],
            fermentables=ferms[bid],
            scores=scores[bid],
        ))
    return sorted(batches, key=lambda b: b.brew_date)
