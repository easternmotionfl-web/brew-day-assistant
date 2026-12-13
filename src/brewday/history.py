"""Load batch history from the warehouse seed CSVs (or your own exports with the same columns)."""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from statistics import mean

from . import calcs
from .reference import REFERENCE_DIR, YeastSpec, load_hop_varieties, load_yeasts


@dataclass
class HopUse:
    hop: str
    oz: float
    alpha_pct: float | None
    use: str
    minutes: float
    alpha_is_estimated: bool = False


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
    hop_additions: list[HopUse] = field(default_factory=list)
    yeast_spec: YeastSpec | None = None
    batch_size_gal: float | None = None
    color_bill: list[tuple[float, float]] = field(default_factory=list)  # (lbs, lovibond)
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
    def attenuation_pct(self) -> float:
        """Apparent attenuation in %, rounded to 0.1 like fct_batches.apparent_attenuation_pct."""
        return round(100 * calcs.apparent_attenuation(self.actual_og, self.actual_fg), 1)

    @property
    def attenuation_status(self) -> str | None:
        """below / within / above the yeast's published range (None if the yeast isn't in the reference)."""
        spec = self.yeast_spec
        if spec is None:
            return None
        return calcs.attenuation_status(
            self.attenuation_pct, spec.attenuation_low_pct, spec.attenuation_high_pct)

    @property
    def srm(self) -> float | None:
        """Morey SRM from the grain bill over batch size, rounded like int_batch_grain_bill.srm."""
        if not self.color_bill or not self.batch_size_gal:
            return None
        return round(calcs.srm_morey(self.color_bill, self.batch_size_gal), 1)

    def style_values(self) -> dict:
        """Measured values compared with style guides (same as int_batch_style_checks)."""
        return {"OG": self.actual_og, "FG": self.actual_fg, "ABV": round(self.abv, 2),
                "IBU": self.estimated_ibu, "SRM": self.srm}

    @property
    def estimated_ibu(self) -> float | None:
        """Tinseth IBUs from the logged boil additions at measured OG (same as fct_batches.estimated_ibu)."""
        boil = [(h.alpha_pct, h.oz, h.minutes) for h in self.hop_additions
                if h.use == "boil" and h.alpha_pct is not None]
        if not self.hop_additions:
            return None
        return round(calcs.total_ibu(boil, self.volume_into_fermenter_gal, self.actual_og), 1)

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


def load_history(seed_dir: str | Path, reference_dir: str | Path = REFERENCE_DIR) -> list[Batch]:
    """Load batches from seed CSVs, enriched with the yeast and hop reference specs.

    A blank alpha_pct falls back to the variety's typical alpha (flagged alpha_is_estimated),
    matching int_batch_hop_additions in the warehouse.
    """
    seed_dir = Path(seed_dir)
    yeasts = load_yeasts(reference_dir)
    varieties = load_hop_varieties(reference_dir)

    hops = defaultdict(list)
    additions = defaultdict(list)
    for row in _read(seed_dir / "batch_hops.csv"):
        bid, name = int(row["batch_id"]), row["hop"].strip()
        if name not in hops[bid]:
            hops[bid].append(name)
        logged = row["alpha_pct"].strip()
        variety = varieties.get(name)
        alpha = float(logged) if logged else (variety.alpha_typical_pct if variety else None)
        additions[bid].append(HopUse(
            hop=name, oz=float(row["oz"]), alpha_pct=alpha, use=row["hop_use"].strip(),
            minutes=float(row["minutes"] or 0), alpha_is_estimated=not logged and alpha is not None))

    ferms = defaultdict(list)
    colors = defaultdict(list)
    for row in _read(seed_dir / "batch_fermentables.csv"):
        ferms[int(row["batch_id"])].append(
            (float(row["lbs"]), float(row["ppg"]), row["is_mashed"].strip().lower() == "true"))
        colors[int(row["batch_id"])].append((float(row["lbs"]), float(row["lovibond"])))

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
            hop_additions=additions[bid],
            yeast_spec=yeasts.get(row["yeast"].strip()),
            batch_size_gal=float(row["batch_size_gal"]) if row.get("batch_size_gal") else None,
            color_bill=colors[bid],
            fermentables=ferms[bid],
            scores=scores[bid],
        ))
    return sorted(batches, key=lambda b: b.brew_date)
