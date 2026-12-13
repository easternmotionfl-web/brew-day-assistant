"""Core brewing math.

All functions are pure and use US homebrew units (gallons, pounds, ounces, °F)
because that's what most US recipes and equipment use.
"""

from __future__ import annotations

import math
from typing import Iterable

OZ_PER_GALLON = 128


# ---------------------------------------------------------------------------
# Gravity, alcohol, attenuation
# ---------------------------------------------------------------------------

def gravity_points(sg: float) -> float:
    """1.050 -> 50 gravity points."""
    return (sg - 1.0) * 1000.0


def sg_from_points(points: float) -> float:
    """50 gravity points -> 1.050."""
    return 1.0 + points / 1000.0


def abv(og: float, fg: float) -> float:
    """Alcohol by volume (%), standard homebrew approximation."""
    if fg > og:
        raise ValueError("FG cannot be higher than OG")
    return (og - fg) * 131.25


def apparent_attenuation(og: float, fg: float) -> float:
    """Apparent attenuation as a fraction (0.75 = 75%)."""
    if og <= 1.0:
        raise ValueError("OG must be above 1.000")
    return (og - fg) / (og - 1.0)


def range_status(actual: float | None, low: float | None, high: float | None) -> str | None:
    """'below', 'within' or 'above' a published range. Mirrors the dbt macro range_status.

    A missing high is open-ended (e.g. SRM 40+). None when the value or the whole range is unknown.
    """
    if actual is None or (low is None and high is None):
        return None
    if low is not None and actual < low:
        return "below"
    if high is not None and actual > high:
        return "above"
    return "within"


def format_range(stat: str, low: float | None, high: float | None) -> str:
    """'1.050-1.075', '35-60', '40+' (same text as the dbt macro fmt_range)."""
    def f(v: float) -> str:
        return f"{v:.3f}" if stat in ("OG", "FG") else f"{v:.1f}".removesuffix(".0")
    return (f(low) if low is not None else "") + ("+" if high is None else "-" + f(high))


def attenuation_status(actual_pct: float | None, low_pct: float | None, high_pct: float | None) -> str | None:
    """'below', 'within' or 'above' a yeast's published attenuation range (all in %).

    Mirrors the dbt macro attenuation_status. Returns None when either side is unknown.
    """
    if actual_pct is None or low_pct is None or high_pct is None:
        return None
    if actual_pct < low_pct:
        return "below"
    if actual_pct > high_pct:
        return "above"
    return "within"


def estimate_fg(og: float, attenuation: float) -> float:
    """Predict FG from OG and the yeast's expected attenuation (fraction)."""
    return sg_from_points(gravity_points(og) * (1.0 - attenuation))


def estimate_og(
    fermentables: Iterable[tuple[float, float, bool]],
    efficiency: float,
    volume_gal: float,
) -> float:
    """Estimate OG from a grain bill.

    fermentables: (pounds, ppg, is_mashed). Mashed grains are scaled by
    brewhouse efficiency; extracts and sugars contribute 100%.
    efficiency: brewhouse efficiency as a fraction (0.72 = 72%).
    """
    points = 0.0
    for lbs, ppg, is_mashed in fermentables:
        points += lbs * ppg * (efficiency if is_mashed else 1.0)
    return sg_from_points(points / volume_gal)


def brewhouse_efficiency(
    fermentables: Iterable[tuple[float, float, bool]],
    measured_og: float,
    volume_gal: float,
) -> float:
    """Back out the efficiency you actually got from a measured OG."""
    mashed_potential = 0.0
    fixed_points = 0.0
    for lbs, ppg, is_mashed in fermentables:
        if is_mashed:
            mashed_potential += lbs * ppg
        else:
            fixed_points += lbs * ppg
    if mashed_potential == 0:
        raise ValueError("No mashed fermentables to measure efficiency against")
    collected = gravity_points(measured_og) * volume_gal - fixed_points
    return collected / mashed_potential


def preboil_gravity(post_boil_og: float, post_boil_gal: float, pre_boil_gal: float) -> float:
    """What the wort should read before the boil to hit the target OG after it."""
    return sg_from_points(gravity_points(post_boil_og) * post_boil_gal / pre_boil_gal)


# ---------------------------------------------------------------------------
# Bitterness and color
# ---------------------------------------------------------------------------

def ibu_tinseth(alpha_pct: float, oz: float, boil_min: float, volume_gal: float, og: float) -> float:
    """IBUs from one hop addition using the Tinseth formula."""
    if boil_min <= 0:
        return 0.0
    bigness = 1.65 * 0.000125 ** (og - 1.0)
    boil_time_factor = (1 - math.exp(-0.04 * boil_min)) / 4.15
    utilization = bigness * boil_time_factor
    mg_per_l_alpha = (alpha_pct / 100.0) * oz * 7490 / volume_gal
    return utilization * mg_per_l_alpha


# Hop storage (Mark Garetz, "Hop Storage", Brewing Techniques): alpha decays exponentially.
# k comes from the share of alpha left after 6 months at 68°F; the rate halves for every 27°F (15°C) colder
# (temperature factor = 1 at 68°F); oxygen-barrier, nitrogen-flushed packaging halves it again (SF 0.5),
# an ordinary poly bag is SF 1.
STORAGE_TEMPS_F = {"freezer": 0.0, "fridge": 38.0, "room": 72.0}
PACKAGING_FACTOR = {"open": 1.0, "barrier": 0.5}
DEFAULT_RETAINED_6MO_PCT = 60.0  # assumption when a variety has no published storage figure


def hop_storage_temp_factor(temp_f: float) -> float:
    """Garetz temperature factor: 1.0 at 68°F, halving for every 27°F colder."""
    return 2 ** ((temp_f - 68.0) / 27.0)


def alpha_after_storage(alpha_pct: float, retained_6mo_pct: float, days: float,
                        temp_f: float = 68.0, packaging: str = "open") -> float:
    """Estimated alpha acid % after `days` of storage.

    retained_6mo_pct: % of alpha a variety keeps after 6 months at 68°F (e.g. USDA: Cascade 40, Magnum 90).
    """
    if not 0 < retained_6mo_pct <= 100:
        raise ValueError("retained_6mo_pct must be in (0, 100]")
    k = math.log(100.0 / retained_6mo_pct) / 180.0
    return alpha_pct * math.exp(-k * hop_storage_temp_factor(temp_f) * PACKAGING_FACTOR[packaging] * days)


def total_ibu(
    additions: Iterable[tuple[float, float, float]], volume_gal: float, og: float
) -> float:
    """Sum IBUs over (alpha_pct, oz, boil_min) additions."""
    return sum(ibu_tinseth(a, oz, t, volume_gal, og) for a, oz, t in additions)


def srm_morey(fermentables: Iterable[tuple[float, float]], volume_gal: float) -> float:
    """Beer color (SRM) from (pounds, degrees Lovibond) using the Morey equation."""
    mcu = sum(lbs * lovibond for lbs, lovibond in fermentables) / volume_gal
    return 1.4922 * mcu ** 0.6859 if mcu > 0 else 0.0


# ---------------------------------------------------------------------------
# Water and temperatures
# ---------------------------------------------------------------------------

def strike_temp_f(target_mash_f: float, grain_temp_f: float, ratio_qt_per_lb: float) -> float:
    """Strike water temperature needed to land on the target mash temperature."""
    return (0.2 / ratio_qt_per_lb) * (target_mash_f - grain_temp_f) + target_mash_f


def water_volumes(
    grain_lbs: float,
    batch_size_gal: float,
    boil_min: float,
    *,
    mash_ratio_qt_per_lb: float = 1.5,
    boil_off_gal_per_hr: float = 1.0,
    grain_absorption_gal_per_lb: float = 0.125,
    kettle_loss_gal: float = 0.5,
    mash_tun_deadspace_gal: float = 0.0,
) -> dict[str, float]:
    """Water plan for a mash + sparge brew day.

    batch_size_gal is the volume you want in the fermenter.
    """
    post_boil = batch_size_gal + kettle_loss_gal
    pre_boil = post_boil + boil_off_gal_per_hr * (boil_min / 60.0)
    absorbed = grain_lbs * grain_absorption_gal_per_lb
    total = pre_boil + absorbed + mash_tun_deadspace_gal
    mash = grain_lbs * mash_ratio_qt_per_lb / 4.0
    sparge = max(total - mash, 0.0)
    return {
        "mash_water_gal": round(mash, 2),
        "sparge_water_gal": round(sparge, 2),
        "total_water_gal": round(total, 2),
        "pre_boil_gal": round(pre_boil, 2),
        "post_boil_gal": round(post_boil, 2),
        "into_fermenter_gal": round(batch_size_gal, 2),
    }


def biab_water_volumes(
    grain_lbs: float,
    batch_size_gal: float,
    boil_min: float,
    *,
    kettle_capacity_gal: float,
    boil_off_gal_per_hr: float = 0.6,
    grain_absorption_gal_per_lb: float = 0.1,
    grain_displacement_gal_per_lb: float = 0.08,
    kettle_loss_gal: float = 0.75,
    headroom_gal: float = 0.5,
) -> dict[str, float]:
    """Water plan for a single-vessel brew-in-a-bag/basket system.

    Default is a full-volume mash: all the water goes in at the start and
    there's no sparge. If water + grain won't fit in the kettle (minus some
    headroom), the overflow is held back as sparge water to pour over the
    lifted basket.
    """
    post_boil = batch_size_gal + kettle_loss_gal
    pre_boil = post_boil + boil_off_gal_per_hr * (boil_min / 60.0)
    total = pre_boil + grain_lbs * grain_absorption_gal_per_lb
    displacement = grain_lbs * grain_displacement_gal_per_lb
    max_mash_water = kettle_capacity_gal - headroom_gal - displacement
    mash = min(total, max_mash_water)
    sparge = max(total - mash, 0.0)
    return {
        "mash_water_gal": round(mash, 2),
        "sparge_water_gal": round(sparge, 2),
        "total_water_gal": round(total, 2),
        "mash_volume_gal": round(mash + displacement, 2),
        "kettle_capacity_gal": kettle_capacity_gal,
        "pre_boil_gal": round(pre_boil, 2),
        "post_boil_gal": round(post_boil, 2),
        "into_fermenter_gal": round(batch_size_gal, 2),
    }


# ---------------------------------------------------------------------------
# Packaging
# ---------------------------------------------------------------------------

def keg_pints(volume_gal: float, loss_gal: float = 0.25, pour_oz: float = 16.0) -> int:
    """Pours you can expect from a keg after dip-tube/trub loss and first-pour foam."""
    usable = max(volume_gal - loss_gal, 0.0)
    return int(usable * OZ_PER_GALLON // pour_oz)


def bottles(volume_gal: float, bottle_oz: float = 12.0, loss_gal: float = 0.25) -> int:
    usable = max(volume_gal - loss_gal, 0.0)
    return int(usable * OZ_PER_GALLON // bottle_oz)


def keg_psi(volumes_co2: float, temp_f: float) -> float:
    """Regulator PSI to force-carbonate to a target CO2 volume at a given temperature."""
    t, v = temp_f, volumes_co2
    psi = (
        -16.6999
        - 0.0101059 * t
        + 0.00116512 * t * t
        + 0.173354 * t * v
        + 4.24267 * v
        - 0.0684226 * v * v
    )
    return round(max(psi, 0.0), 1)


def priming_sugar_oz(volume_gal: float, volumes_co2: float, beer_temp_f: float) -> float:
    """Corn sugar (dextrose) for bottle conditioning."""
    residual = 3.0378 - 0.050062 * beer_temp_f + 0.00026555 * beer_temp_f ** 2
    grams = 15.195 * volume_gal * max(volumes_co2 - residual, 0.0)
    return round(grams / 28.3495, 2)


def cost_per_pint(ingredient_cost: float, volume_packaged_gal: float, pour_oz: float = 16.0) -> float:
    pints = volume_packaged_gal * OZ_PER_GALLON / pour_oz
    return round(ingredient_cost / pints, 2) if pints else 0.0
