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

# Styles worth suggesting next, grouped by family.
STYLE_CATALOG = {
    "Hoppy": ["American Pale Ale", "American IPA", "Hazy IPA", "West Coast IPA", "Session IPA", "Double IPA"],
    "Dark": ["Irish Stout", "American Porter", "Oatmeal Stout", "Brown Ale", "Schwarzbier"],
    "Lager": ["Czech Pilsner", "German Pils", "Helles", "Vienna Lager", "Mexican Lager"],
    "Belgian": ["Belgian Blonde", "Saison", "Belgian Dubbel", "Witbier"],
    "Malty": ["Amber Ale", "ESB", "Scottish Export", "Oktoberfest"],
    "Wheat": ["Hefeweizen", "American Wheat", "Witbier"],
}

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


def recommend(batches: list[Batch], today: date | None = None) -> list[Recommendation]:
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
                f"and you haven't brewed {_a(untried[0])} yet."))

    # 3. Families you've never brewed.
    never = [f for f in STYLE_CATALOG if f not in {b.style_family for b in batches}]
    if never:
        recs.append(Recommendation(
            "stretch", f"Stretch pick: {_a(never[0])} beer ({STYLE_CATALOG[never[0]][0]})",
            f"You haven't brewed anything in the {never[0]} family yet."))

    # 4. Hops that show up in your best beers.
    hops = hop_performance(batches)
    if hops:
        hop, score, n = hops[0]
        recs.append(Recommendation(
            "ingredient", f"Build your next hoppy beer around {hop}",
            f"Batches with {hop} average {score:.1f}/5 over {_batches(n)}, your best of any hop."))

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

    # 6. Efficiency drift: your recipes may be built on the wrong number.
    recent = batches[-5:]
    gap = mean(b.actual_efficiency_pct - b.target_efficiency_pct for b in recent)
    if abs(gap) >= 4:
        direction = "under" if gap < 0 else "over"
        actual = mean(b.actual_efficiency_pct for b in recent)
        recs.append(Recommendation(
            "equipment", f"Set your recipe efficiency to about {actual:.0f}%",
            f"Your last {len(recent)} batches came in {abs(gap):.1f} points {direction} target, "
            "so your OGs are consistently off. Update the efficiency in your equipment profile."))

    return recs
