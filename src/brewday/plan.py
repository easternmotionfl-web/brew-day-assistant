"""Turn a recipe into a timed, step-by-step brew-day plan.

Two flows, chosen from the equipment profile:
- BIAB (single vessel): full-volume mash, lift and drain the basket, no sparge.
- Three-vessel: strike water, mash tun, separate sparge.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import calcs
from .recipe import Recipe

MASH_IN_MIN = 10
LAUTER_MIN = 25
BASKET_DRAIN_MIN = 15


@dataclass
class Step:
    start_min: int
    duration_min: int
    phase: str
    title: str
    detail: str = ""
    alert: bool = False  # True for timed events you shouldn't miss (hop additions)

    @property
    def clock(self) -> str:
        h, m = divmod(self.start_min, 60)
        return f"{h}:{m:02d}"


class _Timeline:
    def __init__(self) -> None:
        self.t = 0
        self.steps: list[Step] = []

    def add(self, duration: int, phase: str, title: str, detail: str = "",
            alert: bool = False, advance: bool = True, at: int | None = None) -> None:
        start = self.t if at is None else at
        self.steps.append(Step(start, duration, phase, title, detail, alert))
        if advance and at is None:
            self.t += duration


def _strike_temp(recipe: Recipe, mash_water_gal: float) -> float:
    e = recipe.equipment
    ratio = e.mash_ratio_qt_per_lb if not e.is_biab else mash_water_gal * 4 / recipe.grain_lbs
    return calcs.strike_temp_f(recipe.mash_temp_f, e.grain_temp_f, ratio)


def _boil_and_after(tl: _Timeline, recipe: Recipe) -> None:
    """Boil, hops, whirlpool, chill and pitch. Shared by both flows."""
    e = recipe.equipment
    boil_start = tl.t
    boil_len = int(recipe.boil_min)
    tl.add(0, "Boil", f"Boil starts, {boil_len} min total", e.boil_note, alert=True, advance=False)

    where = "to the hop basket" if e.hop_basket else ""
    for h in sorted((h for h in recipe.hops if h.use == "boil"), key=lambda h: -h.minutes):
        label = "flameout" if h.minutes == 0 else f"{h.minutes:.0f} min"
        tl.add(0, "Boil", f"Add {h.oz} oz {h.name} {where} ({label})".replace("  ", " "),
               f"{h.alpha_pct}% AA", alert=True, at=boil_start + boil_len - int(h.minutes))

    if e.chiller == "plate" and boil_len >= 10:
        tl.add(0, "Boil", "Sanitize the plate chiller (10 min)",
               "Pump boiling wort through the chiller and hoses back into the kettle. "
               "No cooling water yet. Add kettle finings now too.",
               alert=True, at=boil_start + boil_len - 10)
    elif boil_len >= 15:
        tl.add(0, "Boil", "Drop in the immersion chiller and kettle finings (15 min)",
               "The boil sanitizes the chiller.", alert=True, at=boil_start + boil_len - 15)
    tl.t = boil_start + boil_len

    whirlpool = [h for h in recipe.hops if h.use == "whirlpool"]
    if whirlpool:
        wp_min = int(max(h.minutes for h in whirlpool))
        hops_txt = ", ".join(f"{h.oz} oz {h.name}" for h in whirlpool)
        temp = f"{recipe.whirlpool_temp_f:g}°F"
        how = (f"Kill the element, run cooling water briefly to drop to ~{temp}, "
               "then recirculate with the pump. " if e.recirc_pump else f"Cool to ~{temp} and stir. ")
        tl.add(wp_min, "Whirlpool", f"Whirlpool {wp_min} min at ~{temp}", how + f"Add {hops_txt}.", alert=True)

    pitch = recipe.yeast.pitch_temp_f
    if e.chiller == "plate":
        detail = ("Cooling water on, then pump wort through the chiller straight into the fermenter. "
                  "Throttle the wort valve to hit temp on the way out.")
    else:
        detail = "Stir gently and keep the lid on."
    floor = (e.groundwater_temp_f or 0) + e.chiller_approach_f
    if e.groundwater_temp_f is not None and floor > pitch:
        detail += (f" {e.groundwater_temp_f:.0f}°F water only gets you to ~{floor:.0f}°F: "
                   f"finish by recirculating ice water through the chiller, or let the fermenter "
                   f"drop to {pitch:.0f}°F in your fermentation chamber before pitching.")
    tl.add(e.chill_min, "Chill", f"Chill to {pitch:.0f}°F", detail)

    tl.add(10, "Ferment", f"Measure OG (target {recipe.target_og:.3f}) and volume (target {recipe.batch_size_gal} gal)",
           "Log both. They're how the app works out your real efficiency.")
    tl.add(5, "Ferment", f"Pitch {recipe.yeast.name}",
           f"Ferment at {recipe.yeast.ferment_temp_f:.0f}°F. Expected FG {recipe.target_fg:.3f}.")


def _biab_plan(recipe: Recipe) -> _Timeline:
    e = recipe.equipment
    w = recipe.water()
    strike = _strike_temp(recipe, w["mash_water_gal"])
    pre_boil_sg = calcs.preboil_gravity(recipe.target_og, w["post_boil_gal"], w["pre_boil_gal"])
    tl = _Timeline()

    pump = " Run the pump so the probe reads the whole kettle." if e.recirc_pump else ""
    tl.add(e.heat_to_strike_min, "Prep", f"Fill {w['mash_water_gal']} gal and heat to {strike:.0f}°F strike",
           f"Basket in.{pump} Mill {recipe.grain_lbs:.2f} lb grain and sanitize the fermenter while it heats.")
    if w["sparge_water_gal"]:
        tl.add(0, "Prep", f"Heat {w['sparge_water_gal']} gal sparge water to 168°F in a separate pot",
               f"Mash would be {w['total_water_gal'] + recipe.grain_lbs * e.grain_displacement_gal_per_lb:.1f} gal "
               f"at full volume, too much for the {e.kettle_capacity_gal} gal kettle.", advance=False)
    tl.add(MASH_IN_MIN, "Mash", f"Mash in, set controller to {recipe.mash_temp_f:.0f}°F",
           "Stir grain into the basket a little at a time and break up dough balls.")
    mash_start = tl.t
    recirc = "Recirculate gently with the pump so the grain bed doesn't compact. " if e.recirc_pump else ""
    tl.add(int(recipe.mash_min), "Mash", f"Mash {recipe.mash_min:.0f} min at {recipe.mash_temp_f:.0f}°F",
           recirc + "Check pH (5.2-5.6) about 10 min in.")
    tl.add(0, "Mash", "Halfway: stir the mash and check the temp", alert=True,
           at=mash_start + int(recipe.mash_min // 2))

    lift = tl.t
    sparge = f" Slowly pour the {w['sparge_water_gal']} gal sparge water over it." if w["sparge_water_gal"] else ""
    tl.add(BASKET_DRAIN_MIN, "Lift", "Pump off. Lift the basket onto the drain clips",
           f"Let it drain {BASKET_DRAIN_MIN} min; don't squeeze hard.{sparge}", advance=False)
    tl.add(e.ramp_to_boil_min, "Lift", "Set the controller to boil and heat while it drains",
           f"About {e.ramp_to_boil_min} min to a boil.")
    tl.add(0, "Lift", f"Remove the basket. Check pre-boil: {w['pre_boil_gal']} gal at {pre_boil_sg:.3f}",
           "Low gravity: boil a bit longer or add DME. Low volume: top up with water.",
           alert=True, at=lift + BASKET_DRAIN_MIN)
    _boil_and_after(tl, recipe)
    return tl


def _three_vessel_plan(recipe: Recipe) -> _Timeline:
    e = recipe.equipment
    w = recipe.water()
    strike = _strike_temp(recipe, w["mash_water_gal"])
    pre_boil_sg = calcs.preboil_gravity(recipe.target_og, w["post_boil_gal"], w["pre_boil_gal"])
    tl = _Timeline()

    tl.add(e.heat_to_strike_min, "Prep", f"Heat {w['mash_water_gal']} gal strike water to {strike:.0f}°F",
           f"Mill {recipe.grain_lbs:.2f} lb grain while it heats. Sanitize the fermenter.")
    tl.add(MASH_IN_MIN, "Mash", f"Mash in, target {recipe.mash_temp_f:.0f}°F",
           f"Stir out dough balls. Ratio {e.mash_ratio_qt_per_lb} qt/lb. Check temp after 5 min.")
    mash_start = tl.t
    tl.add(0, "Mash", f"Start heating {w['sparge_water_gal']} gal sparge water to 168°F", advance=False)
    tl.add(int(recipe.mash_min), "Mash", f"Mash rest {recipe.mash_min:.0f} min",
           "Hold temp; check pH (5.2-5.6) about 10 min in.")
    tl.add(0, "Mash", "Halfway: check the temp", alert=True, at=mash_start + int(recipe.mash_min // 2))
    tl.add(LAUTER_MIN, "Lauter", f"Vorlauf, drain, and sparge to {w['pre_boil_gal']} gal pre-boil",
           f"Expected pre-boil gravity: {pre_boil_sg:.3f}. Low? Boil longer or add DME.")
    tl.add(e.ramp_to_boil_min, "Boil", "Bring wort to a boil", "Watch for boil-over at the hot break.")
    _boil_and_after(tl, recipe)
    return tl


def build_plan(recipe: Recipe) -> list[Step]:
    tl = _biab_plan(recipe) if recipe.equipment.is_biab else _three_vessel_plan(recipe)
    return sorted(tl.steps, key=lambda s: (s.start_min, not s.alert))


@dataclass
class Progress:
    """Where a running brew day is, `elapsed_min` after you hit Start."""
    current: Step | None        # the timed step you're in (None before start or after the last step)
    next_alert: Step | None     # the next ⏰ you shouldn't miss
    next_alert_in_min: float | None
    done: list[bool]            # per step: its time has passed
    finished: bool


def progress(steps: list[Step], elapsed_min: float) -> Progress:
    """Current step, next alert and countdown for a brew-day timer (steps from build_plan)."""
    timed = [s for s in steps if s.duration_min > 0]
    current = next((s for s in reversed(timed) if s.start_min <= elapsed_min < s.start_min + s.duration_min), None)
    upcoming = [s for s in steps if s.alert and s.start_min > elapsed_min]
    nxt = upcoming[0] if upcoming else None
    end = max((s.start_min + s.duration_min for s in steps), default=0)
    done = [s.start_min + s.duration_min <= elapsed_min if s.duration_min else s.start_min <= elapsed_min
            for s in steps]
    return Progress(current, nxt, (nxt.start_min - elapsed_min) if nxt else None, done, elapsed_min >= end)


def after_brew_day(recipe: Recipe) -> list[str]:
    """Reminders for the days after brew day (dry hop, packaging)."""
    out = []
    for h in recipe.hops:
        if h.use == "dry_hop":
            out.append(f"Day {h.minutes:.0f}: dry hop {h.oz} oz {h.name}")
    psi = calcs.keg_psi(recipe.carb_volumes, 38)
    pints = calcs.keg_pints(recipe.batch_size_gal - 0.25, recipe.equipment.keg_loss_gal)
    out.append(f"When FG is stable for 3 days: keg it, set {psi} PSI at 38°F "
               f"for {recipe.carb_volumes} vol CO2. Expect about {pints} pints.")
    return out


def style_guide_line(recipe: Recipe, guides: dict | None = None, links: dict | None = None) -> str | None:
    """'Style:   BJCP 18B American Pale Ale: all targets in range' or the stats that fall outside.

    Educational only: style guides describe classic examples; brewing outside them is fine.
    """
    from .reference import load_style_guides, load_style_links, style_notes, style_summary

    guides = load_style_guides() if guides is None else guides
    links = load_style_links() if links is None else links
    values = {"OG": round(recipe.target_og, 3), "FG": round(recipe.target_fg, 3),
              "ABV": round(recipe.target_abv, 2), "IBU": round(recipe.target_ibu, 1),
              "SRM": round(recipe.target_srm, 1)}
    found = style_summary(recipe.style, values, guides, links)
    if found is None:
        return None
    entry, checks = found
    notes = style_notes(checks)
    return f"Style:   vs {entry.label}: " + (f"heads-up, {notes}" if notes else "all targets in range")


def substitutes_line(recipe: Recipe, varieties: dict | None = None) -> str | None:
    """'Subs:    Citra -> Simcoe, Mosaic; Cascade -> Centennial, Amarillo' for the recipe's hops."""
    from .reference import load_hop_varieties

    varieties = load_hop_varieties() if varieties is None else varieties
    parts = []
    for name in dict.fromkeys(h.name for h in recipe.hops):
        v = varieties.get(name)
        if v and v.substitutes:
            parts.append(f"{name} -> {', '.join(v.substitutes[:2])}")
    return "Subs:    " + "; ".join(parts) if parts else None


def render_plan(recipe: Recipe, guides: dict | None = None, links: dict | None = None) -> str:
    w = recipe.water()
    e = recipe.equipment
    lines = [
        f"{recipe.name} ({recipe.style}) on {e.name}",
    ] + ([f"Source:  {recipe.source}" + (f" ({recipe.source_url})" if recipe.source_url else "")]
         if recipe.source else []) + [
        f"Targets: OG {recipe.target_og:.3f} | FG {recipe.target_fg:.3f} | "
        f"ABV {recipe.target_abv:.1f}% | IBU {recipe.target_ibu:.0f} | SRM {recipe.target_srm:.1f}",
        f"Water:   {w['total_water_gal']} gal total ({w['mash_water_gal']} mash"
        + (f" + {w['sparge_water_gal']} sparge" if w["sparge_water_gal"] else ", no sparge")
        + f") -> {w['pre_boil_gal']} pre-boil -> {w['into_fermenter_gal']} into fermenter",
    ]
    if "mash_volume_gal" in w:
        lines.append(f"Kettle:  mash fills {w['mash_volume_gal']} of {w['kettle_capacity_gal']} gal")
    style_line = style_guide_line(recipe, guides, links)
    if style_line:
        lines.append(style_line)
    subs_line = substitutes_line(recipe)
    if subs_line:
        lines.append(subs_line)
    lines.append("")
    phase = None
    for s in build_plan(recipe):
        if s.phase != phase:
            phase = s.phase
            lines.append(f"== {phase} ==")
        marker = "⏰" if s.alert else "  "
        dur = f" [{s.duration_min} min]" if s.duration_min else ""
        lines.append(f"{s.clock:>5} {marker} {s.title}{dur}")
        if s.detail:
            lines.append(f"          {s.detail}")
    lines += ["", "== After brew day =="] + [f"  - {x}" for x in after_brew_day(recipe)]
    return "\n".join(lines)
