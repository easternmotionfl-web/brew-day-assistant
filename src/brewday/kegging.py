"""After fermentation: packaging, conditioning, carbonation and serving, by style.

A packaged batch moves through two more stages (same rules as fct_batches.batch_stage):

- conditioning: packaged, still carbonating and maturing, until its ready date;
- ready to tap: the ready date has passed but you haven't logged it as on tap yet;
- on tap: you logged an "On tap" entry (the batch's tapped_date), so it's out for sharing.

ready_date = package date + the style's condition_days (bottles: at least 14 days, for bottle
conditioning at room temperature). drink_by_date = package date + the style's drink_within_weeks,
the window where it tastes its best. Both come from seeds_reference/style_conditioning.csv; a style
that isn't listed uses 14 days and 16 weeks.

`carb_plan` turns the style's carbonation target (style_profiles.csv) into a regulator setting at your
fridge or keezer temperature, a burst-then-serve schedule and, for bottles, the priming sugar.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from . import calcs
from .reference import REFERENCE_DIR, _rows

PACKAGE_TYPES = ("keg", "bottle", "can")
DEFAULT_CONDITION_DAYS = 14
DEFAULT_DRINK_WITHIN_WEEKS = 16
BOTTLE_MIN_CONDITION_DAYS = 14          # bottle conditioning at room temperature
DEFAULT_CARB_VOLUMES = 2.4
DEFAULT_FRIDGE_TEMP_F = 38.0
SET_AND_FORGET_DAYS = 7                 # carbonated at serving pressure in about a week
BURST_HOURS = 24
BURST_DAYS = 3                          # burst for a day, then 2 more at serving pressure


@dataclass(frozen=True)
class StyleConditioning:
    style: str
    condition_days: int
    drink_within_weeks: int
    package_tip: str


def load_style_conditioning(reference_dir: str | Path = REFERENCE_DIR) -> dict[str, StyleConditioning]:
    return {r["style"].strip(): StyleConditioning(r["style"].strip(), int(r["condition_days"]),
                                                   int(r["drink_within_weeks"]), r["package_tip"].strip())
            for r in _rows(Path(reference_dir) / "style_conditioning.csv")}


def load_carb_volumes(reference_dir: str | Path = REFERENCE_DIR) -> dict[str, float]:
    return {r["style"].strip(): float(r["carb_volumes"]) for r in _rows(Path(reference_dir) / "style_profiles.csv")}


def condition_days_for(condition_days: int, package_type: str | None) -> int:
    """Days from packaging to ready (bottle conditioning takes at least two weeks)."""
    if package_type == "bottle":
        return max(condition_days, BOTTLE_MIN_CONDITION_DAYS)
    return condition_days


def ready_date(packaged_on: date, condition_days: int, package_type: str | None) -> date:
    return packaged_on + timedelta(days=condition_days_for(condition_days, package_type))


def drink_by_date(packaged_on: date, drink_within_weeks: int) -> date:
    return packaged_on + timedelta(weeks=drink_within_weeks)


@dataclass
class CarbPlan:
    package_type: str
    volumes_co2: float
    temp_f: float
    serve_psi: float
    burst_psi: float
    packaged_on: date
    carbonated_by: date          # set-and-forget at serve_psi
    carbonated_by_burst: date    # burst at burst_psi for BURST_HOURS, then serve_psi
    ready_on: date
    drink_by: date
    tip: str
    priming_sugar_oz: float | None = None    # bottles only

    def lines(self) -> list[str]:
        """The plan as short lines for the app and CLI."""
        if self.package_type == "bottle":
            out = [f"Bottle conditioning to {self.volumes_co2:g} volumes CO₂: "
                   + (f"{self.priming_sugar_oz:g} oz corn sugar, " if self.priming_sugar_oz else "")
                   + "then 2+ weeks at 68-72°F before chilling."]
        else:
            out = [f"Target {self.volumes_co2:g} volumes CO₂ = {self.serve_psi:g} psi at {self.temp_f:g}°F.",
                   f"Set and forget at {self.serve_psi:g} psi: carbonated about {self.carbonated_by:%a %m/%d}.",
                   f"Faster: {self.burst_psi:g} psi for {BURST_HOURS} hours, vent, then {self.serve_psi:g} psi: "
                   f"about {self.carbonated_by_burst:%a %m/%d}."]
            if self.package_type == "can":
                out.append("Carbonate in the keg first, then can it cold (counter-pressure or a seamer) "
                           "so the cans hold their carbonation.")
        out.append(f"Ready to serve {self.ready_on:%a %m/%d}; best by {self.drink_by:%a %m/%d}.")
        return out


def carb_plan(style: str, packaged_on: date, package_type: str = "keg", temp_f: float | None = None,
              volume_gal: float | None = None, reference_dir: str | Path = REFERENCE_DIR) -> CarbPlan:
    """Carbonation and serving plan for a beer packaged on `packaged_on` (see the module docstring)."""
    package_type = package_type if package_type in PACKAGE_TYPES else "keg"
    cond = load_style_conditioning(reference_dir).get(style)
    vols = load_carb_volumes(reference_dir).get(style, DEFAULT_CARB_VOLUMES)
    temp = DEFAULT_FRIDGE_TEMP_F if temp_f is None else temp_f
    serve = calcs.keg_psi(vols, temp)
    days = cond.condition_days if cond else DEFAULT_CONDITION_DAYS
    weeks = cond.drink_within_weeks if cond else DEFAULT_DRINK_WITHIN_WEEKS
    priming = (calcs.priming_sugar_oz(volume_gal, vols, 68) if package_type == "bottle" and volume_gal
               else None)
    return CarbPlan(
        package_type=package_type, volumes_co2=vols, temp_f=temp, serve_psi=serve,
        burst_psi=min(30.0, round(serve * 2)), packaged_on=packaged_on,
        carbonated_by=packaged_on + timedelta(days=SET_AND_FORGET_DAYS),
        carbonated_by_burst=packaged_on + timedelta(days=BURST_DAYS),
        ready_on=ready_date(packaged_on, days, package_type), drink_by=drink_by_date(packaged_on, weeks),
        tip=cond.package_tip if cond else "", priming_sugar_oz=priming)
