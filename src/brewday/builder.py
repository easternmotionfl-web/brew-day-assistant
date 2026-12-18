"""Recipe builder: style targets, ingredient recommendations and a first-draft recipe.

Everything here is a starting point to edit, built from:
- style ranges (BJCP when you have it locally, else Brewers Association) -> target OG / IBU / color;
- `style_grists.csv` (typical grain bill per style) and `fermentables.csv` (extract, color, flavor);
- `style_profiles.csv` (mash temp, boil, fermentation temp, carbonation, hop amounts per gallon);
- yeast and hop pairings ranked with your own history (proven first, then traditional, then ideas);
- your measured efficiency, so the draft hits its gravity on *your* system.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import calcs
from .recipe import Equipment, Fermentable, HopAddition, Recipe, Yeast
from .reference import (REFERENCE_DIR, HopVariety, StyleGuideEntry, YeastSpec, _rows, guides_for_style,
                        load_style_guides, load_style_links, pairings_for_style)

TIER_LABELS = {1: "Proven for you", 2: "Traditional", 3: "Worth a try", 4: "Didn't score well for you"}


@dataclass(frozen=True)
class FermentableSpec:
    name: str
    category: str      # base | crystal | specialty | roast | adjunct | sugar
    ppg: float
    lovibond: float
    is_mashed: bool
    max_pct: float
    flavor: str


@dataclass(frozen=True)
class StyleProfile:
    style: str
    mash_temp_f: float
    boil_min: float
    ferment_temp_f: float
    carb_volumes: float
    late_oz_per_gal: float
    whirlpool_oz_per_gal: float
    whirlpool_min: float
    dry_hop_oz_per_gal: float
    dry_hop_day: float
    notes: str


def load_fermentables(reference_dir: str | Path = REFERENCE_DIR) -> dict[str, FermentableSpec]:
    out = {}
    for r in _rows(Path(reference_dir) / "fermentables.csv"):
        out[r["fermentable"].strip()] = FermentableSpec(
            r["fermentable"].strip(), r["category"].strip(), float(r["ppg"]), float(r["lovibond"]),
            r["is_mashed"].strip().lower() == "true", float(r["max_pct"]), r["flavor"].strip())
    return out


def load_style_grists(reference_dir: str | Path = REFERENCE_DIR) -> dict[str, list[tuple[str, float]]]:
    """style -> [(fermentable, pct of grist by weight)], biggest first."""
    out: dict[str, list[tuple[str, float]]] = {}
    for r in _rows(Path(reference_dir) / "style_grists.csv"):
        out.setdefault(r["style"].strip(), []).append((r["fermentable"].strip(), float(r["pct"])))
    return {k: sorted(v, key=lambda x: -x[1]) for k, v in out.items()}


def load_style_profiles(reference_dir: str | Path = REFERENCE_DIR) -> dict[str, StyleProfile]:
    out = {}
    for r in _rows(Path(reference_dir) / "style_profiles.csv"):
        out[r["style"].strip()] = StyleProfile(
            r["style"].strip(), *(float(r[k]) for k in (
                "mash_temp_f", "boil_min", "ferment_temp_f", "carb_volumes", "late_oz_per_gal",
                "whirlpool_oz_per_gal", "whirlpool_min", "dry_hop_oz_per_gal", "dry_hop_day")),
            r["notes"].strip())
    return out


def _mid(lo: float | None, hi: float | None) -> float | None:
    if lo is None and hi is None:
        return None
    if lo is None or hi is None:
        return lo if hi is None else hi
    return (lo + hi) / 2


@dataclass
class Suggestion:
    name: str
    tier: int
    reason: str

    @property
    def label(self) -> str:
        return TIER_LABELS[self.tier]


@dataclass
class StyleBrief:
    """What the builder knows about a style: guide ranges, targets, process values and ingredient ideas."""
    style: str
    guide: StyleGuideEntry | None
    targets: dict              # OG, FG, ABV, IBU, SRM midpoints of the guide's ranges (None if unknown)
    profile: StyleProfile | None
    grist: list[tuple[str, float]]
    fermentables: list[Suggestion] = field(default_factory=list)
    yeasts: list[Suggestion] = field(default_factory=list)
    hops: list[Suggestion] = field(default_factory=list)


def style_brief(style: str, yeasts: dict[str, YeastSpec], hops: dict[str, HopVariety], batches=(),
                fermentables: dict[str, FermentableSpec] | None = None, guides: dict | None = None,
                links: dict | None = None, reference_dir: str | Path = REFERENCE_DIR) -> StyleBrief:
    fermentables = load_fermentables(reference_dir) if fermentables is None else fermentables
    guides = load_style_guides(reference_dir) if guides is None else guides
    links = load_style_links(reference_dir) if links is None else links
    entries = guides_for_style(style, guides, links)
    guide = entries[0] if entries else None
    targets = {st: (_mid(*guide.ranges[st]) if guide else None) for st in ("OG", "FG", "ABV", "IBU", "SRM")}
    grist = load_style_grists(reference_dir).get(style, [])
    brief = StyleBrief(style, guide, targets, load_style_profiles(reference_dir).get(style), grist)

    # Fermentables: the style's typical grist, then anything you've used in this style before.
    used_in_style: dict[str, list] = {}
    for b in batches:
        if b.style == style:
            for name in getattr(b, "fermentable_names", ()):
                used_in_style.setdefault(name, []).append(b.overall)
    for name, pct in grist:
        spec = fermentables.get(name)
        scores = [s for s in used_in_style.get(name, []) if s is not None]
        tier = 1 if scores and sum(scores) / len(scores) >= 4.0 else 2
        brief.fermentables.append(Suggestion(name, tier, f"~{pct:g}% of the grist. {spec.flavor if spec else ''}".strip()))
    for name, scores in used_in_style.items():
        if name not in dict(grist):
            rated = [s for s in scores if s is not None]
            avg = sum(rated) / len(rated) if rated else None
            tier = 1 if avg is not None and avg >= 4.0 else 3
            brief.fermentables.append(Suggestion(name, tier, "You've used it in this style"
                                                 + (f" (avg {avg:.1f}/5)." if avg is not None else
                                                    " (not rated yet).")))

    # Yeasts and hops: same ranking as mart_style_pairings, with a reason per pick.
    for p in pairings_for_style(style, yeasts, hops, batches):
        if p.tier == 4:
            continue
        if p.batches_in_style and p.avg_in_style is not None:
            why = f"You've brewed {style} with it ({p.avg_in_style:.1f}/5)."
        elif p.batches_in_style:
            why = f"You've brewed {style} with it (not rated yet)."
        elif p.fit_source == "traditional":
            why = "A classic choice for the style."
        else:
            why = "A crossover idea for the style."
        if p.ingredient_type == "yeast":
            y = yeasts.get(p.ingredient)
            if y:
                why += f" {y.attenuation_low_pct:g}-{y.attenuation_high_pct:g}% attenuation, {y.temp_low_f:g}-{y.temp_high_f:g}°F."
            brief.yeasts.append(Suggestion(p.ingredient, p.tier, why))
        else:
            h = hops.get(p.ingredient)
            if h:
                if h.flavor_families:
                    why += " " + ", ".join(h.flavor_families[:3]).capitalize() + "."
            brief.hops.append(Suggestion(p.ingredient, p.tier, why))
    # Within a tier, things you've already brewed in the style come first.
    brewed = {p.ingredient for p in pairings_for_style(style, yeasts, hops, batches) if p.batches_in_style}
    brewed |= set(used_in_style)
    for items in (brief.fermentables, brief.yeasts, brief.hops):
        items.sort(key=lambda s: (s.tier, s.name not in brewed))
    return brief


# Starting share (% of the grist) for a malt you add that isn't in the style's typical grist.
ADDED_PCT = {"crystal": 5.0, "specialty": 5.0, "roast": 3.0, "adjunct": 10.0, "sugar": 5.0}


def choose_grist(style_grist: list[tuple[str, float]], names: list[str],
                 fermentables: dict[str, FermentableSpec]) -> tuple[list[tuple[str, float]], str]:
    """Percentages for a chosen set of fermentables.

    Style-grist malts keep their share, added non-base malts get ADDED_PCT (capped at their max %), and the
    base malts split what is left (style base malts in their style ratio, added ones at the average base share).
    With no base malt chosen, 2-Row is added so there is something to build on.
    """
    names = [n for n in dict.fromkeys(names) if n in fermentables]
    note = ""
    if not any(fermentables[n].category == "base" for n in names):
        names = ["2-Row Pale Malt"] + names
        note = "Grain bill: no base malt was picked, so 2-Row Pale Malt carries the gravity."
    style_pct = dict(style_grist)
    other = {n: style_pct.get(n, min(ADDED_PCT.get(fermentables[n].category, 5.0), fermentables[n].max_pct))
             for n in names if fermentables[n].category != "base"}
    base_left = max(0.0, 100.0 - sum(other.values()))
    style_bases = [style_pct[n] for n in names if fermentables[n].category == "base" and n in style_pct]
    weight = {n: style_pct.get(n, sum(style_bases) / len(style_bases) if style_bases else 1.0)
              for n in names if fermentables[n].category == "base"}
    total_w = sum(weight.values())
    pct = {**other, **{n: base_left * w / total_w for n, w in weight.items()}}
    added = [n for n in names if n not in style_pct and not (note and n == "2-Row Pale Malt")]
    if added:
        note += (" " if note else "Grain bill: ") + "added " + \
            ", ".join(f"{n} (~{pct[n]:.0f}%)" for n in added) + " to the style's grist."
    return [(n, round(pct[n], 2)) for n in names], note


def hop_role(h: "HopVariety | None") -> str:
    """How a hop is traditionally used: Bittering, Flavor / aroma, or Both."""
    purpose = (h.purpose or h.chem_purpose) if h else ""
    return {"bittering": "Bittering", "aroma": "Flavor / aroma", "dual": "Both"}.get(purpose, "")


@dataclass
class Draft:
    recipe: Recipe
    notes: list[str]   # why each choice was made


def _round(x: float, step: float) -> float:
    return round(round(x / step) * step, 3)


def draft_recipe(brief: StyleBrief, *, name: str, batch_size_gal: float, equipment: Equipment,
                 efficiency: float, fermentables: dict[str, FermentableSpec], hops: dict[str, HopVariety],
                 yeasts: dict[str, YeastSpec], yeast: str | None = None, bittering_hops: list[str] | str | None = None,
                 aroma_hops: list[str] | None = None, fermentable_names: list[str] | None = None) -> Draft:
    """A first draft that hits the style's target OG (on your efficiency) and IBU.

    Several bittering hops share the 60-minute bitterness equally (each contributes the same IBUs).
    fermentable_names picks the grain bill: malts from the style's grist keep their percentages, others
    get a typical starting share for their kind (see ADDED_PCT), and the base malts take up the rest.
    """
    notes = []
    prof = brief.profile
    og = brief.targets.get("OG") or 1.050
    ibu = brief.targets.get("IBU") or 25
    eq = Equipment(**{**equipment.__dict__, "efficiency": efficiency})

    # Grain bill: the style's percentages, color-adjusted toward the style's SRM, scaled to hit target OG.
    grist = brief.grist or [("2-Row Pale Malt", 100.0)]
    grist_note = ""
    if fermentable_names is not None:
        grist, grist_note = choose_grist(brief.grist, fermentable_names, fermentables)
    specs = [(fermentables[n], pct / 100) for n, pct in grist if n in fermentables]
    srm_target = brief.targets.get("SRM")
    srm_range = brief.guide.ranges["SRM"] if brief.guide else (None, None)
    points = calcs.gravity_points(og) * batch_size_gal

    def build(k: float) -> list[Fermentable]:
        """Scale the color malts by k (capped at their max %), the base malt takes up the rest."""
        color = [(s, min(share * k, s.max_pct / 100)) if s.lovibond >= 20 else (s, share) for s, share in specs]
        bases = [i for i, (s, _) in enumerate(color) if s.category == "base"] or \
            [i for i, (s, _) in enumerate(color) if s.lovibond < 20] or list(range(len(color)))
        base_i = max(bases, key=lambda i: color[i][1])
        extra = 1 - sum(sh for _, sh in color)
        color[base_i] = (color[base_i][0], max(0.0, color[base_i][1] + extra))
        per_lb = sum(sh * s.ppg * (efficiency if s.is_mashed else 1.0) for s, sh in color)
        total = points / per_lb
        return [Fermentable(s.name, _round(total * sh, 0.25 if sh >= 0.25 else 0.05), s.ppg, s.lovibond,
                            s.is_mashed) for s, sh in color if sh > 0]

    def srm(fs): return calcs.srm_morey([(f.lbs, f.lovibond) for f in fs], batch_size_gal)
    ferms = build(1.0)
    lo, hi = srm_range
    has_color = any(s.lovibond >= 20 for s, _ in specs)
    if srm_target and has_color and ((lo is not None and srm(ferms) < lo) or (hi is not None and srm(ferms) > hi)):
        a, b = 0.1, 3.0
        for _ in range(30):
            mid = (a + b) / 2
            if srm(build(mid)) < srm_target:
                a = mid
            else:
                b = mid
        before = srm(ferms)
        ferms = build((a + b) / 2)
        notes.append(f"Color: specialty malts adjusted to land mid-style (SRM {before:.0f} -> {srm(ferms):.0f}).")
    custom = fermentable_names is not None and [n for n, _ in grist] != [n for n, _ in brief.grist]
    notes.append(f"Grain bill: {'your pick of malts' if custom else f'the typical {brief.style} grist'} "
                 f"scaled to OG {og:.3f} "
                 f"at {efficiency:.0%} efficiency.")
    if grist_note:
        notes.append(grist_note)

    # Yeast: your pick, else the top-ranked one, else one from a style in the same family.
    fallback = None
    if not yeast and not brief.yeasts:
        from .reference import load_styles
        family = next((fam for fam, styles in load_styles().items() if brief.style in styles), None)
        family_styles = set(load_styles().get(family, [])) if family else set()
        fallback = next((y.name for y in yeasts.values() if family_styles & set(y.recommended_styles)), "SafAle US-05")
        notes.append(f"No yeast in your reference list is matched to {brief.style}; using {fallback} from the "
                     f"{family or 'same'} family. Add a style-appropriate strain to yeasts.csv for a better pick.")
    yname = yeast or (brief.yeasts[0].name if brief.yeasts else fallback)
    y = yeasts.get(yname)
    att = ((y.attenuation_low_pct + y.attenuation_high_pct) / 200) if y else 0.75
    ferment = prof.ferment_temp_f if prof else 66
    if y:
        ferment = min(max(ferment, y.temp_low_f), y.temp_high_f)
    notes.append(f"Yeast: {yname}" + (f" ({brief.yeasts[0].label.lower()})" if not yeast and brief.yeasts else "")
                 + f", fermented at {ferment:g}°F.")

    # Hops: bittering to hit target IBU after the late additions; aroma hops by the style's per-gallon amounts.
    ranked = [s.name for s in brief.hops if s.name in hops]
    if isinstance(bittering_hops, str):
        bittering_hops = [bittering_hops]
    if not bittering_hops:
        bitter = [n for n in ranked if hops[n].purpose in ("bittering", "dual")]
        bittering_hops = [max(bitter[:4], key=lambda n: hops[n].alpha_typical_pct or 0) if bitter
                          else (ranked[0] if ranked else "Magnum")]
    bittering_hops = list(dict.fromkeys(bittering_hops))
    if aroma_hops is None:
        aroma_hops = [n for n in ranked if hops[n].purpose in ("aroma", "dual")][:2] or bittering_hops[:1]
    def alpha(n): return (hops[n].alpha_typical_pct if n in hops else None) or 10.0
    adds: list[HopAddition] = []
    if prof:
        for use, per_gal, minutes in (("boil", prof.late_oz_per_gal, 10),
                                      ("whirlpool", prof.whirlpool_oz_per_gal, prof.whirlpool_min),
                                      ("dry_hop", prof.dry_hop_oz_per_gal, prof.dry_hop_day)):
            total = per_gal * batch_size_gal
            if total <= 0:
                continue
            each = _round(total / len(aroma_hops), 0.25) or 0.25
            adds += [HopAddition(n, each, alpha(n), use, minutes) for n in aroma_hops]
    late_ibu = calcs.total_ibu([(h.alpha_pct, h.oz, h.minutes) for h in adds if h.use == "boil"],
                               batch_size_gal, og)
    boil_60 = min(60, prof.boil_min if prof else 60)
    share = max(0.0, ibu - late_ibu) / len(bittering_hops)
    bittering = []
    for n in bittering_hops:
        per_oz = calcs.ibu_tinseth(alpha(n), 1.0, boil_60, batch_size_gal, og)
        oz = _round(share / per_oz, 0.05) if per_oz else 0.0
        if oz > 0:
            bittering.append(HopAddition(n, oz, alpha(n), "boil", boil_60))
    adds = bittering + adds
    names = " and ".join([", ".join(bittering_hops[:-1]), bittering_hops[-1]] if len(bittering_hops) > 1
                         else bittering_hops)
    notes.append(f"Hops: {names} for bitterness (target {ibu:.0f} IBU"
                 + (", split evenly" if len(bittering_hops) > 1 else "") + ")"
                 + (f"; {', '.join(aroma_hops)} for flavor and aroma." if any(h.use != "boil" or h.minutes < 60
                                                                              for h in adds) else "."))
    if prof and prof.notes:
        notes.append(prof.notes)

    fg_lo, fg_hi = brief.guide.ranges["FG"] if brief.guide else (None, None)
    fg = calcs.estimate_fg(og, att)
    if fg_lo is not None and fg < fg_lo:
        notes.append(f"Expected FG {fg:.3f} is below the style's {fg_lo:.3f}-{fg_hi:.3f}: mash a few degrees "
                     "warmer or pick a less attenuative yeast for more body.")
    elif fg_hi is not None and fg > fg_hi:
        notes.append(f"Expected FG {fg:.3f} is above the style's {fg_lo:.3f}-{fg_hi:.3f}: mash a few degrees "
                     "cooler or pick a more attenuative yeast for a drier finish.")

    recipe = Recipe(name=name, style=brief.style, batch_size_gal=batch_size_gal,
                    boil_min=prof.boil_min if prof else 60, mash_temp_f=prof.mash_temp_f if prof else 152,
                    mash_min=60, fermentables=ferms, hops=adds,
                    yeast=Yeast(yname, round(att, 3), ferment, ferment), equipment=eq,
                    carb_volumes=prof.carb_volumes if prof else 2.4, notes=prof.notes if prof else "")
    return Draft(recipe, notes)


def measured_efficiency(batches) -> float | None:
    """Average brewhouse efficiency (fraction) over batches with measured OG and volume."""
    vals = [b.actual_efficiency_pct for b in batches if getattr(b, "actual_efficiency_pct", None)]
    return round(sum(vals) / len(vals) / 100, 3) if vals else None


def _q(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def recipe_to_toml(recipe: Recipe, profile: str | None = None, equipment_overrides: dict | None = None) -> str:
    """Write a recipe in the same TOML layout as recipes/*.toml (loadable by load_recipe).

    `equipment_overrides` keeps per-recipe equipment settings (e.g. kettle_loss_gal) besides efficiency.
    """
    lines = ["[recipe]", f"name = {_q(recipe.name)}", f"style = {_q(recipe.style)}",
             f"batch_size_gal = {recipe.batch_size_gal:g}     # into the fermenter",
             f"boil_min = {recipe.boil_min:g}", f"mash_temp_f = {recipe.mash_temp_f:g}",
             f"mash_min = {recipe.mash_min:g}", f"carb_volumes = {recipe.carb_volumes:g}"]
    if recipe.whirlpool_temp_f != 170:
        lines.append(f"whirlpool_temp_f = {recipe.whirlpool_temp_f:g}")
    for key in ("category", "source", "source_url"):
        if getattr(recipe, key):
            lines.append(f"{key} = {_q(getattr(recipe, key))}")
    if recipe.notes:
        lines.append(f"notes = {_q(recipe.notes)}")
    lines += ["", "[equipment]"]
    if profile:
        lines.append(f"profile = {_q(profile)}")
    lines.append(f"efficiency = {recipe.equipment.efficiency:g}")
    for k, v in (equipment_overrides or {}).items():
        if k in ("profile", "efficiency"):
            continue
        lines.append(f"{k} = " + (_q(v) if isinstance(v, str) else str(v).lower() if isinstance(v, bool) else f"{v:g}"))
    for f in recipe.fermentables:
        lines += ["", "[[fermentables]]", f"name = {_q(f.name)}", f"lbs = {f.lbs:g}", f"ppg = {f.ppg:g}",
                  f"lovibond = {f.lovibond:g}"] + ([] if f.mashed else ["mashed = false"])
    for h in recipe.hops:
        lines += ["", "[[hops]]", f"name = {_q(h.name)}", f"oz = {h.oz:g}", f"alpha_pct = {h.alpha_pct:g}",
                  f"use = {_q(h.use)}", f"minutes = {h.minutes:g}"]
    y = recipe.yeast
    lines += ["", "[yeast]", f"name = {_q(y.name)}", f"attenuation = {y.attenuation:g}",
              f"pitch_temp_f = {y.pitch_temp_f:g}", f"ferment_temp_f = {y.ferment_temp_f:g}", ""]
    return "\n".join(lines)


def slugify(name: str) -> str:
    out = "".join(c.lower() if c.isalnum() else "_" for c in name).strip("_")
    while "__" in out:
        out = out.replace("__", "_")
    return out or "recipe"
