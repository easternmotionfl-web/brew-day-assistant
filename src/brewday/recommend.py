"""Rules-based recommendations from your batch history and tasting feedback.

Every recommendation carries the evidence behind it, so you can see *why*
it was suggested. An LLM layer can sit on top of this later; the rules give
it grounded facts to work from.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from statistics import mean

from .history import Batch
from .reference import HopVariety, YeastSpec, load_styles, similar_hops, style_pairings

# Styles worth suggesting next, grouped by family (warehouse/seeds_reference/styles.csv).
STYLE_CATALOG = load_styles()
STYLE_ORDER = [s for group in STYLE_CATALOG.values() for s in group]
# Tags too broad to say anything about taste.
GENERIC_TAGS = {"traditional-style", "craft-style", "top-fermented", "bottom-fermented", "any-fermentation",
                "north-america", "british-isles", "central-europe", "western-europe", "eastern-europe", "pacific"}

THIN_WORDS = ("thin", "watery", "light body", "lacks body")
SWEET_WORDS = ("sweet", "cloying", "heavy", "too full")
HARSH_WORDS = ("harsh", "astringent", "too bitter")


@dataclass
class Recommendation:
    kind: str
    title: str
    reason: str


def _a(word: str) -> str:
    return f"an {word}" if word[0].lower() in "aeiou" else f"a {word}"


def _batches(n: int) -> str:
    return f"{n} batch" if n == 1 else f"{n} batches"


def _rated(batches: list[Batch]) -> list[Batch]:
    return [b for b in batches if b.overall is not None]


def favorite_families(batches: list[Batch]) -> list[tuple[str, float, int]]:
    by_family = defaultdict(list)
    for b in _rated(batches):
        by_family[b.style_family].append(b.overall)
    ranked = [(fam, mean(v), len(v)) for fam, v in by_family.items()]
    return sorted(ranked, key=lambda x: (-x[1], -x[2]))


def hop_performance(batches: list[Batch], min_batches: int = 2) -> list[tuple[str, float, int]]:
    by_hop = defaultdict(list)
    for b in _rated(batches):
        for h in b.hops:
            by_hop[h].append(b.overall)
    ranked = [(h, mean(v), len(v)) for h, v in by_hop.items() if len(v) >= min_batches]
    return sorted(ranked, key=lambda x: -x[1])


def _hop_blurb(v: HopVariety) -> str:
    """'United States; pear, watermelon, stone fruit': country and the first three aroma notes."""
    notes = [n.strip() for n in v.aroma_notes.split(",") if n.strip()][:3]
    return "; ".join(x for x in (v.country or v.origin, ", ".join(notes)) if x)


def hop_pairings(batches: list[Batch]) -> list[tuple[str, str, float | None, int]]:
    """(hop_a, hop_b, avg score, batches together), best first. Same pairs and averages as mart_hop_pairings."""
    together: dict[tuple[str, str], list] = defaultdict(list)
    for b in batches:
        hops = sorted(set(b.hops))
        for i, a in enumerate(hops):
            for c in hops[i + 1:]:
                together[(a, c)].append(b.overall)
    out = []
    for (a, c), scores in together.items():
        rated = [s for s in scores if s is not None]
        out.append((a, c, round(mean(rated), 2) if rated else None, len(scores)))
    return sorted(out, key=lambda x: (x[2] is None, -(x[2] or 0), -x[3], x[0], x[1]))


def yeast_performance(batches: list[Batch], min_batches: int = 2) -> list[tuple[str, float, int]]:
    by_yeast = defaultdict(list)
    for b in _rated(batches):
        by_yeast[b.yeast].append(b.overall)
    ranked = [(y, mean(v), len(v)) for y, v in by_yeast.items() if len(v) >= min_batches]
    return sorted(ranked, key=lambda x: (-x[1], -x[2]))


def _pairing_text(style: str, yeasts, hops, batches: list[Batch]) -> str:
    if not yeasts and not hops:
        return ""
    ys, hs = style_pairings(style, yeasts or {}, hops or {}, batches)
    parts = []
    if ys:
        parts.append(" or ".join(ys[:2]) + " yeast")
    if hs:
        parts.append(" and ".join(hs[:2]) + " hops")
    return f" Fits: {', '.join(parts)}." if parts else ""


def attribute_preferences(batches: list[Batch], style_tags: dict[str, tuple[str, ...]],
                          min_batches: int = 2) -> list[tuple[str, float, int]]:
    """(tag, your avg score, rated batches) for style attributes such as roasty or hoppy, best first.

    Same averages as mart_style_attribute_preferences; tags with fewer rated batches are left out.
    """
    by_tag: dict[str, list[float]] = defaultdict(list)
    for b in _rated(batches):
        for tag in style_tags.get(b.style, ()):
            by_tag[tag].append(b.overall)
    ranked = [(t, mean(v), len(v)) for t, v in by_tag.items() if len(v) >= min_batches]
    return sorted(ranked, key=lambda x: (-x[1], -x[2], x[0]))


def recommend(
    batches: list[Batch],
    today: date | None = None,
    hop_varieties: dict[str, HopVariety] | None = None,
    yeasts: dict[str, YeastSpec] | None = None,
    style_tags: dict[str, tuple[str, ...]] | None = None,
) -> list[Recommendation]:
    today = today or date.today()
    recs: list[Recommendation] = []
    rated = _rated(batches)
    if not rated:
        return [Recommendation("start", "Rate a few batches",
                               "Recommendations need tasting scores. Log a tasting for each batch.")]

    # 1. Brew it again: highly rated, someone wants it again, not brewed in 6+ months.
    latest_by_style: dict[str, date] = {}
    for b in batches:
        latest_by_style[b.style] = max(latest_by_style.get(b.style, b.brew_date), b.brew_date)
    seen_styles: set[str] = set()
    rebrews = 0
    for b in sorted(rated, key=lambda b: -b.overall):
        if b.style in seen_styles or rebrews >= 3:
            continue
        seen_styles.add(b.style)
        if b.overall >= 4.2 and b.brew_again and (today - latest_by_style[b.style]).days > 180:
            rebrews += 1
            recs.append(Recommendation(
                "rebrew", f"Rebrew {b.name}",
                f"Scored {b.overall:.1f}/5 and tasters want it again, "
                f"but you haven't brewed {_a(b.style)} since {latest_by_style[b.style]:%b %Y}."))

    # 2. Try a new style in your best-rated family.
    brewed_styles = {b.style for b in batches}
    families = favorite_families(batches)
    for fam, score, n in families[:2]:
        untried = [s for s in STYLE_CATALOG.get(fam, []) if s not in brewed_styles]
        if untried:
            recs.append(Recommendation(
                "new_style", f"Try {_a(untried[0])}",
                f"Your {fam} beers average {score:.1f}/5 across {_batches(n)}, "
                f"and you haven't brewed {_a(untried[0])} yet."
                + _pairing_text(untried[0], yeasts, hop_varieties, batches)))

    # 2b. A new style that shares the attributes of your best-scoring beers (BJCP tags, local data).
    if style_tags:
        rated_all = _rated(batches)
        overall_avg = mean(b.overall for b in rated_all)
        liked = [(t, sc, n) for t, sc, n in attribute_preferences(batches, style_tags)
                 if sc >= overall_avg + 0.2 and not t.endswith("-strength") and t not in GENERIC_TAGS]
        if liked:
            weights = {t: sc - overall_avg for t, sc, _ in liked}
            already = {r.title for r in recs}
            best = None
            for style in STYLE_ORDER:
                if style in brewed_styles or f"Try {_a(style)}" in already or style not in style_tags:
                    continue
                shared = [t for t in weights if t in style_tags[style]]
                score = sum(weights[t] for t in shared)
                if shared and (best is None or score > best[0]):
                    best = (score, style, shared)
            if best:
                _, style, shared = best
                avg = {x: sc for x, sc, _ in liked}
                top = ", ".join(f"{t} (your avg {avg[t]:.1f})" for t in shared[:3])
                recs.append(Recommendation(
                    "new_style", f"Try {_a(style)}",
                    f"It's {' and '.join(shared[:3])}, like your best-scoring beers: {top}."
                    + _pairing_text(style, yeasts, hop_varieties, batches)))

    # 3. Families you've never brewed.
    never = [f for f in STYLE_CATALOG if f not in {b.style_family for b in batches}]
    if never:
        recs.append(Recommendation(
            "stretch", f"Stretch pick: {_a(never[0])} beer ({STYLE_CATALOG[never[0]][0]})",
            f"You haven't brewed anything in the {never[0]} family yet."
            + _pairing_text(STYLE_CATALOG[never[0]][0], yeasts, hop_varieties, batches)))

    # 4. Hops that show up in your best beers, and an untried hop with a similar profile.
    hops = hop_performance(batches)
    varieties = hop_varieties or {}
    if hops:
        hop, score, n = hops[0]
        notes = f" ({varieties[hop].aroma_notes})" if hop in varieties else ""
        recs.append(Recommendation(
            "ingredient", f"Build your next hoppy beer around {hop}",
            f"Batches with {hop}{notes} average {score:.1f}/5 over {_batches(n)}, your best of any hop."))
        used = {h for b in batches for h in b.hops}
        similar = similar_hops(hop, varieties, exclude=used)
        if similar:
            v, shared = similar[0]
            recs.append(Recommendation(
                "ingredient", f"Try {v.name} next to {hop}",
                f"{v.name} ({_hop_blurb(v)}) shares {' and '.join(f.replace('_', ' ') for f in shared)} "
                f"character with {hop}, and you haven't brewed with it yet."))

    # 4b. Yeast that shows up in your best beers.
    yeasts = yeast_performance(batches)
    if len(yeasts) >= 2:
        yeast, score, n = yeasts[0]
        recs.append(Recommendation(
            "ingredient", f"Lean on {yeast}",
            f"Beers fermented with {yeast} average {score:.1f}/5 over {_batches(n)}, your best of any yeast."))

    # 5. Process fixes from tasting feedback.
    thin = [b for b in rated if any(w in b.tasting_notes for w in THIN_WORDS)]
    if thin:
        avg_mash = mean(b.mash_temp_f for b in thin)
        recs.append(Recommendation(
            "process", "Raise mash temp on beers that came out thin",
            f"{_batches(len(thin)).capitalize()} called thin or watery ({', '.join(b.name for b in thin)}); "
            f"they mashed at {avg_mash:.0f}°F on average. Try 154-156°F or add flaked oats."))
    sweet = [b for b in rated if any(w in b.tasting_notes for w in SWEET_WORDS)]
    if sweet:
        recs.append(Recommendation(
            "process", "Mash lower or pitch more yeast on beers that finished sweet",
            f"{', '.join(b.name for b in sweet)} came across sweet/heavy. "
            "Try mashing at 148-150°F and check you pitched enough healthy yeast."))
    harsh = [b for b in rated if any(w in b.tasting_notes for w in HARSH_WORDS)]
    if harsh:
        recs.append(Recommendation(
            "process", "Check sparge temp and water chemistry for harshness",
            f"{', '.join(b.name for b in harsh)} got harsh/astringent notes. "
            "Keep sparge water under 170°F and mash pH under 5.6."))

    # 5b. Yeast that finished short of its published attenuation range.
    by_yeast: dict[str, list[Batch]] = defaultdict(list)
    for b in batches:
        if b.attenuation_status is not None:
            by_yeast[b.yeast].append(b)
    for yeast, used in sorted(by_yeast.items(), key=lambda kv: -len(kv[1])):
        short = [b for b in used if b.attenuation_status == "below"]
        if not short:
            continue
        spec = short[0].yeast_spec
        recs.append(Recommendation(
            "process", f"Help {yeast} finish drier",
            f"{yeast} finished below its {spec.attenuation_low_pct:.0f}-{spec.attenuation_high_pct:.0f}% "
            f"attenuation spec on {len(short)} of {_batches(len(used))} "
            f"(avg {mean(b.attenuation_pct for b in short):.0f}%, mashed at {mean(b.mash_temp_f for b in short):.0f}°F). "
            f"Pitch a full, fresh pack, keep it in its {spec.temp_low_f:.0f}-{spec.temp_high_f:.0f}°F range, "
            "and let it warm a few degrees near the end."))

    # 6. Efficiency drift: your recipes may be built on the wrong number.
    recent = [b for b in batches if b.actual_efficiency_pct is not None][-5:]
    gap = mean(b.actual_efficiency_pct - b.target_efficiency_pct for b in recent) if recent else 0
    if abs(gap) >= 4:
        direction = "under" if gap < 0 else "over"
        actual = mean(b.actual_efficiency_pct for b in recent)
        recs.append(Recommendation(
            "equipment", f"Set your recipe efficiency to about {actual:.0f}%",
            f"Your last {_batches(len(recent))} came in {abs(gap):.1f} points {direction} target, "
            "so your OGs are consistently off. Update the efficiency in your equipment profile."))

    return recs
