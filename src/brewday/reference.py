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
import os
from dataclasses import dataclass
from pathlib import Path

WAREHOUSE_DIR = Path(__file__).resolve().parents[2] / "warehouse"
REFERENCE_DIR = WAREHOUSE_DIR / "seeds_reference"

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


AROMA_AXES = ("citrus", "tropical", "stone_fruit", "berry", "floral", "grassy", "herbal", "spice", "resin_pine")
# Aroma axis -> flavor family, for hops without curated families (score >= 3, same as stg_hop_varieties).
AXIS_FAMILY = {"citrus": "citrus", "tropical": "tropical", "stone_fruit": "stone_fruit", "berry": "berry",
               "floral": "floral", "grassy": "grassy", "herbal": "herbal", "spice": "spicy", "resin_pine": "pine"}


@dataclass(frozen=True)
class HopVariety:
    name: str
    origin: str
    purpose: str  # brewing tradition (curated): aroma | bittering | dual; "" if not curated
    alpha_low_pct: float | None
    alpha_high_pct: float | None
    flavor_families: tuple[str, ...]
    aroma_notes: str
    recommended_styles: tuple[str, ...] = ()
    also_try_styles: tuple[str, ...] = ()
    is_curated: bool = True
    spec_name: str = ""
    country: str = ""
    chem_purpose: str = ""  # HopDatabase's chemistry-based class
    published_alpha: tuple = (None, None)
    beta: tuple = (None, None)
    oil_ml: tuple = (None, None)
    cohumulone: tuple = (None, None)
    aroma_scores: tuple = ()  # (axis, score) pairs in AROMA_AXES order; empty if unknown
    aroma_tags: tuple[str, ...] = ()
    substitutes: tuple[str, ...] = ()
    substitutes_source: str = ""
    pairings: tuple[str, ...] = ()
    lineage: str = ""
    profile: str = ""
    usage_details: str = ""
    alpha_retained_6mo_pct: float | None = None
    storage_note: str = ""
    spec_sources: str = ""
    source_url: str = ""
    curation_sources: str = ""

    @property
    def alpha_typical_pct(self) -> float | None:
        """Midpoint of the typical range (same as stg_hop_varieties.alpha_typical_pct)."""
        if self.alpha_low_pct is None or self.alpha_high_pct is None:
            return None
        return round((self.alpha_low_pct + self.alpha_high_pct) / 2, 2)

    @property
    def aroma(self) -> dict[str, float]:
        return dict(self.aroma_scores)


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


def _f(v: str | None) -> float | None:
    v = (v or "").strip()
    return float(v) if v else None


def _list(v: str | None) -> tuple[str, ...]:
    return tuple(x.strip() for x in (v or "").split(";") if x.strip())


def load_hop_varieties(reference_dir: str | Path = REFERENCE_DIR) -> dict[str, HopVariety]:
    """Curated hops (hop_varieties.csv) merged with published specs (hop_specs.csv). Mirrors stg_hop_varieties."""
    reference_dir = Path(reference_dir)
    specs = {r["hop"].strip(): r for r in _rows(reference_dir / "hop_specs.csv")}
    curated = _rows(reference_dir / "hop_varieties.csv")
    out: dict[str, HopVariety] = {}
    used_specs = set()

    def build(c: dict | None, sp: dict | None) -> HopVariety:
        c, sp = c or {}, sp or {}
        scores = tuple((a, float(sp[f"aroma_{a}"])) for a in AROMA_AXES) if sp.get("aroma_citrus", "").strip() else ()
        families = _split(c.get("flavor_families")) or tuple(AXIS_FAMILY[a] for a, v in scores if v >= 3)
        cur_subs = _list(c.get("substitutes"))
        wall_subs = _list(sp.get("wallbrew_substitutes"))
        return HopVariety(
            name=(c.get("hop") or sp.get("hop", "")).strip(),
            origin=c.get("origin", ""),
            purpose=(c.get("purpose") or "").lower(),
            alpha_low_pct=_f(c.get("alpha_low_pct")) if c.get("alpha_low_pct") else _f(sp.get("alpha_low_pct")),
            alpha_high_pct=_f(c.get("alpha_high_pct")) if c.get("alpha_high_pct") else _f(sp.get("alpha_high_pct")),
            flavor_families=families,
            aroma_notes=c.get("aroma_notes") or ", ".join(_split(sp.get("aroma_tags"))),
            recommended_styles=_split(c.get("recommended_styles")),
            also_try_styles=_split(c.get("also_try_styles")),
            is_curated=bool(c),
            spec_name=sp.get("hop", ""),
            country=sp.get("country") or c.get("origin", ""),
            chem_purpose=sp.get("chem_purpose", ""),
            published_alpha=(_f(sp.get("alpha_low_pct")), _f(sp.get("alpha_high_pct"))),
            beta=(_f(sp.get("beta_low_pct")), _f(sp.get("beta_high_pct"))),
            oil_ml=(_f(sp.get("oil_low_ml")), _f(sp.get("oil_high_ml"))),
            cohumulone=(_f(sp.get("cohumulone_low_pct")), _f(sp.get("cohumulone_high_pct"))),
            aroma_scores=scores,
            aroma_tags=_split(sp.get("aroma_tags")),
            substitutes=cur_subs or wall_subs,
            substitutes_source="curated" if cur_subs else ("Wall Brew" if wall_subs else ""),
            pairings=_list(c.get("pairings")),
            lineage=c.get("lineage", ""),
            profile=c.get("profile", ""),
            usage_details=c.get("usage_details", ""),
            alpha_retained_6mo_pct=_f(c.get("alpha_retained_6mo_pct")),
            storage_note=c.get("storage_note", ""),
            spec_sources=sp.get("spec_sources", ""),
            source_url=sp.get("source_url", ""),
            curation_sources=c.get("curation_sources", ""),
        )

    for c in curated:
        key = (c.get("spec_name") or "").strip() or c["hop"].strip()
        sp = specs.get(key)
        if sp:
            used_specs.add(key)
        v = build(c, sp)
        out[v.name] = v
    for name, sp in specs.items():
        if name not in used_specs and name not in out:
            out[name] = build(None, sp)
    return out


def aroma_similarity(a: HopVariety, b: HopVariety) -> float | None:
    """Cosine similarity of two hops' 9-axis aroma scores (None if either lacks scores)."""
    va, vb = a.aroma, b.aroma
    if not va or not vb:
        return None
    dot = sum(va[k] * vb[k] for k in AROMA_AXES)
    na = sum(v * v for v in va.values()) ** 0.5
    nb = sum(v * v for v in vb.values()) ** 0.5
    return dot / (na * nb) if na and nb else None


def similar_hops(
    hop: str, varieties: dict[str, HopVariety], exclude: set[str] | frozenset[str] = frozenset()
) -> list[tuple[HopVariety, tuple[str, ...]]]:
    """Varieties that share flavor families with `hop`, most similar first (aroma scores, then overlap).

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
            sim = aroma_similarity(base, v)
            # Aroma-score similarity first when both hops have scores, then flavor-family overlap.
            ranked.append((-(sim if sim is not None else -1), -len(shared), -len(shared) / len(union), v.name, v, shared))
    ranked.sort(key=lambda x: x[:4])
    return [(v, shared) for *_, v, shared in ranked]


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


# ---------------------------------------------------------------------------
# Style guides (educational reference ranges, not a judging tool)
# ---------------------------------------------------------------------------

STATS = ("OG", "FG", "ABV", "IBU", "SRM")
SOURCE_PRIORITY = {"BJCP": 1, "BA": 2}
BA_YEAR = 2026
BJCP_YEAR = 2021
CREDITS = {
    "BA": (f"Based on Brewers Association {BA_YEAR} Beer Style Guidelines with changes. "
           "Used with permission of Brewers Association."),
    "BJCP": (f"BJCP {BJCP_YEAR} Beer Style Guidelines, Copyright {BJCP_YEAR}, Beer Judge Certification "
             "Program, Inc., kept locally for personal educational use. The most current guidelines are at "
             "www.bjcp.org."),
}


def default_bjcp_dir() -> Path:
    """Local BJCP data (git-ignored) if you've fetched it, else the header-only stand-in.

    BREWDAY_BJCP_SEEDS overrides, like the dbt seed path of the same name.
    """
    env = os.environ.get("BREWDAY_BJCP_SEEDS")
    if env:
        return WAREHOUSE_DIR / env
    local = WAREHOUSE_DIR / "seeds_bjcp"
    return local if (local / "style_guide_bjcp.csv").exists() else WAREHOUSE_DIR / "seeds_bjcp_empty"


@dataclass(frozen=True)
class StyleGuideEntry:
    source: str  # "BA" | "BJCP"
    guide_style_id: str
    guide_style: str
    ranges: dict  # stat -> (low | None, high | None)
    tags: tuple[str, ...] = ()
    url: str = ""

    @property
    def label(self) -> str:
        code = self.guide_style_id.split(":")[0] + " " if self.source == "BJCP" else ""
        return f"{self.source} {code}{self.guide_style}"


def _num(v: str | None) -> float | None:
    v = (v or "").strip()
    return float(v) if v else None


def _entry(source: str, guide_id: str, r: dict) -> StyleGuideEntry:
    return StyleGuideEntry(
        source=source, guide_style_id=guide_id, guide_style=r["guide_style"].strip(),
        ranges={st: (_num(r[f"{st.lower()}_low"]), _num(r[f"{st.lower()}_high"])) for st in STATS},
        tags=_split(r.get("tags")), url=r.get("url", "") or "")


def load_style_guides(reference_dir: str | Path = REFERENCE_DIR,
                      bjcp_dir: str | Path | None = None) -> dict[tuple[str, str], StyleGuideEntry]:
    """(source, guide_style_id) -> entry, for BA (public) and BJCP (local, if present)."""
    guides = {}
    for r in _rows(Path(reference_dir) / "style_guide_ba.csv"):
        guides[("BA", r["guide_style"].strip())] = _entry("BA", r["guide_style"].strip(), r)
    for r in _rows(Path(bjcp_dir or default_bjcp_dir()) / "style_guide_bjcp.csv"):
        guides[("BJCP", r["guide_style_id"].strip())] = _entry("BJCP", r["guide_style_id"].strip(), r)
    return guides


def load_style_links(reference_dir: str | Path = REFERENCE_DIR) -> dict[str, dict[str, str]]:
    """Our style name -> {"BA": guide style, "BJCP": style id} from styles.csv (blank links left out)."""
    links = {}
    for r in _rows(Path(reference_dir) / "styles.csv"):
        links[r["style"].strip()] = {k: v for k, v in (("BA", (r.get("ba_style") or "").strip()),
                                                       ("BJCP", (r.get("bjcp_style_id") or "").strip())) if v}
    return links


def guides_for_style(style: str, guides: dict, links: dict) -> list[StyleGuideEntry]:
    """The style's guide entries, BJCP first (same order as int_style_guide_targets.source_priority)."""
    found = [guides[(src, gid)] for src, gid in links.get(style, {}).items() if (src, gid) in guides]
    return sorted(found, key=lambda e: SOURCE_PRIORITY[e.source])


@dataclass(frozen=True)
class StatCheck:
    stat: str
    actual: float | None
    low: float | None
    high: float | None
    status: str | None

    @property
    def range_text(self) -> str:
        from .calcs import format_range
        return format_range(self.stat, self.low, self.high)


def compare_to_guide(entry: StyleGuideEntry, values: dict) -> list[StatCheck]:
    """values: stat -> measured/target value. Same rules as int_batch_style_checks."""
    from .calcs import range_status
    return [StatCheck(st, values.get(st), *entry.ranges[st],
                      range_status(values.get(st), *entry.ranges[st])) for st in STATS]


def style_notes(checks: list[StatCheck]) -> str | None:
    """'IBU above 35-60; SRM below 40+' (same text as int_batch_style_summary.notes)."""
    out = [f"{c.stat} {c.status} {c.range_text}" for c in checks if c.status in ("below", "above")]
    return "; ".join(out) or None


def style_summary(style: str, values: dict, guides: dict, links: dict):
    """(entry, checks) for the preferred guide that can check anything, or None. Mirrors int_batch_style_summary."""
    for entry in guides_for_style(style, guides, links):
        checks = compare_to_guide(entry, values)
        if any(c.status for c in checks):
            return entry, checks
    return None
