"""Reference data: published yeast and hop specs (warehouse/seeds_reference/).

These files are public and shared by the sample and private datasets. They feed:
- yeast attenuation checks (actual vs. the strain's published range)
- alpha-acid fallbacks when a logged hop addition has a blank alpha
- hop suggestions based on shared flavor families
- style pairings: which yeasts and hops are recommended for each style (styles.csv is the
  shared style vocabulary for batches, the recommender, and recommended_styles)
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

REFERENCE_DIR = Path(__file__).resolve().parents[2] / "warehouse" / "seeds_reference"

# Same values as the dbt vars proven_min_score / skip_below_score (warehouse/dbt_project.yml).
PROVEN_MIN_SCORE = 4.0
SKIP_BELOW_SCORE = 3.5
TIER_NAMES = {1: "proven", 2: "traditional", 3: "explore", 4: "skip"}


@dataclass(frozen=True)
class YeastSpec:
    name: str
    lab: str
    form: str
    family: str
    attenuation_low_pct: float
    attenuation_high_pct: float
    temp_low_f: float
    temp_high_f: float
    flocculation: str
    alcohol_tolerance_pct: float
    recommended_styles: tuple[str, ...] = ()
    also_try_styles: tuple[str, ...] = ()


@dataclass(frozen=True)
class HopVariety:
    name: str
    origin: str
    purpose: str
    alpha_low_pct: float
    alpha_high_pct: float
    flavor_families: tuple[str, ...]
    aroma_notes: str
    recommended_styles: tuple[str, ...] = ()
    also_try_styles: tuple[str, ...] = ()

    @property
    def alpha_typical_pct(self) -> float:
        """Midpoint of the published range (same as stg_hop_varieties.alpha_typical_pct)."""
        return round((self.alpha_low_pct + self.alpha_high_pct) / 2, 2)


def _rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


def _split(value: str | None) -> tuple[str, ...]:
    return tuple(v.strip() for v in (value or "").split(";") if v.strip())


def load_styles(reference_dir: str | Path = REFERENCE_DIR) -> dict[str, list[str]]:
    """Style family -> styles, in file order (the recommender suggests earlier styles first)."""
    catalog: dict[str, list[str]] = {}
    for r in _rows(Path(reference_dir) / "styles.csv"):
        catalog.setdefault(r["style_family"], []).append(r["style"].strip())
    return catalog


def load_yeasts(reference_dir: str | Path = REFERENCE_DIR) -> dict[str, YeastSpec]:
    return {
        r["yeast"].strip(): YeastSpec(
            name=r["yeast"].strip(),
            lab=r["lab"],
            form=r["form"].lower(),
            family=r["yeast_family"],
            attenuation_low_pct=float(r["attenuation_low_pct"]),
            attenuation_high_pct=float(r["attenuation_high_pct"]),
            temp_low_f=float(r["temp_low_f"]),
            temp_high_f=float(r["temp_high_f"]),
            flocculation=r["flocculation"].lower(),
            alcohol_tolerance_pct=float(r["alcohol_tolerance_pct"]),
            recommended_styles=_split(r.get("recommended_styles")),
            also_try_styles=_split(r.get("also_try_styles")),
        )
        for r in _rows(Path(reference_dir) / "yeasts.csv")
    }


def load_hop_varieties(reference_dir: str | Path = REFERENCE_DIR) -> dict[str, HopVariety]:
    return {
        r["hop"].strip(): HopVariety(
            name=r["hop"].strip(),
            origin=r["origin"],
            purpose=r["purpose"].lower(),
            alpha_low_pct=float(r["alpha_low_pct"]),
            alpha_high_pct=float(r["alpha_high_pct"]),
            flavor_families=_split(r["flavor_families"]),
            aroma_notes=r["aroma_notes"],
            recommended_styles=_split(r.get("recommended_styles")),
            also_try_styles=_split(r.get("also_try_styles")),
        )
        for r in _rows(Path(reference_dir) / "hop_varieties.csv")
    }


def similar_hops(
    hop: str, varieties: dict[str, HopVariety], exclude: set[str] | frozenset[str] = frozenset()
) -> list[tuple[HopVariety, tuple[str, ...]]]:
    """Varieties that share flavor families with `hop`, most overlap first.

    Returns (variety, shared_families) pairs; skips `hop` itself and anything in `exclude`.
    """
    base = varieties.get(hop)
    if base is None:
        return []
    ranked = []
    for v in varieties.values():
        if v.name == hop or v.name in exclude:
            continue
        shared = tuple(f for f in base.flavor_families if f in v.flavor_families)
        if shared:
            union = set(base.flavor_families) | set(v.flavor_families)
            ranked.append((len(shared), len(shared) / len(union), v, shared))
    ranked.sort(key=lambda x: (-x[0], -x[1], x[2].name))
    return [(v, shared) for _, _, v, shared in ranked]


def suggestion_tier(is_traditional: bool, brewed_in_style: bool, avg_in_style: float | None) -> int:
    """1 proven, 2 traditional, 3 explore, 4 skip. Mirrors the dbt macro suggestion_tier."""
    if brewed_in_style and avg_in_style is not None and avg_in_style >= PROVEN_MIN_SCORE:
        return 1
    if is_traditional:
        return 2
    if brewed_in_style and avg_in_style is not None and avg_in_style < SKIP_BELOW_SCORE:
        return 4
    return 3


@dataclass(frozen=True)
class Pairing:
    style: str
    ingredient_type: str  # "yeast" | "hop"
    ingredient: str
    fit_source: str  # traditional | traditional_and_proven | proven_off_list | experimental
    tier: int
    batches_in_style: int
    avg_in_style: float | None
    avg_with_ingredient: float | None


def _mean2(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def pairings_for_style(style: str, yeasts: dict[str, YeastSpec], hops: dict[str, HopVariety],
                       batches=()) -> list[Pairing]:
    """Every yeast/hop matched to `style` (reference) or brewed in it (history), ranked.

    Same rows and rules as mart_style_pairings for one style. `batches` are history.Batch objects
    (anything with .style, .yeast, .hops and .overall works).
    """
    ref_order: dict[tuple[str, str], int] = {}
    listed: dict[tuple[str, str], str] = {}  # (type, name) -> "traditional" | "experimental"
    for kind, specs in (("yeast", yeasts), ("hop", hops)):
        for spec in specs.values():
            key = (kind, spec.name)
            ref_order[key] = len(ref_order)
            if style in spec.recommended_styles:
                listed[key] = "traditional"
            elif style in spec.also_try_styles:
                listed[key] = "experimental"

    in_style: dict[tuple[str, str], list] = {}
    overall: dict[tuple[str, str], list] = {}
    for b in batches:
        for key in [("yeast", b.yeast)] + [("hop", h) for h in b.hops]:
            overall.setdefault(key, []).append(b.overall)
            if b.style == style:
                in_style.setdefault(key, []).append(b.overall)

    out = []
    for key in sorted(set(listed) | set(in_style), key=lambda k: ref_order.get(k, len(ref_order))):
        traditional = listed.get(key) == "traditional"
        brewed = key in in_style
        avg_in = _mean2([s for s in in_style.get(key, []) if s is not None])
        source = ("traditional_and_proven" if traditional and brewed else "traditional" if traditional
                  else "proven_off_list" if brewed else "experimental")
        out.append(Pairing(
            style, key[0], key[1], source, suggestion_tier(traditional, brewed, avg_in),
            len(in_style.get(key, [])), avg_in,
            _mean2([s for s in overall.get(key, []) if s is not None])))
    out.sort(key=lambda p: (p.tier, -(p.avg_in_style or 0), -(p.avg_with_ingredient or 0),
                            ref_order.get((p.ingredient_type, p.ingredient), len(ref_order))))
    return out


def style_pairings(style: str, yeasts: dict[str, YeastSpec], hops: dict[str, HopVariety],
                   batches=()) -> tuple[list[str], list[str]]:
    """(yeasts, hops) to suggest for `style`, best first; pairings in the skip tier are left out."""
    ranked = [p for p in pairings_for_style(style, yeasts, hops, batches) if p.tier < 4]
    return ([p.ingredient for p in ranked if p.ingredient_type == "yeast"],
            [p.ingredient for p in ranked if p.ingredient_type == "hop"])
