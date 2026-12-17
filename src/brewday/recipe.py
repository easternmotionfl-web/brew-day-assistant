"""Recipe and equipment models, loaded from TOML files."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import calcs


@dataclass
class Fermentable:
    name: str
    lbs: float
    ppg: float
    lovibond: float
    mashed: bool = True


@dataclass
class HopAddition:
    name: str
    oz: float
    alpha_pct: float
    use: str = "boil"  # boil | whirlpool | dry_hop
    minutes: float = 60  # boil minutes, whirlpool minutes, or dry-hop days


@dataclass
class Yeast:
    name: str
    attenuation: float = 0.75  # fraction
    pitch_temp_f: float = 66
    ferment_temp_f: float = 66


@dataclass
class Equipment:
    name: str = "Default all-grain system"
    system_type: str = "three_vessel"  # three_vessel | biab
    mash_ratio_qt_per_lb: float = 1.5  # three-vessel only; BIAB uses full volume
    boil_off_gal_per_hr: float = 1.0
    grain_absorption_gal_per_lb: float = 0.125
    grain_displacement_gal_per_lb: float = 0.08
    kettle_loss_gal: float = 0.5  # trub + anything left in pump, hoses, chiller
    mash_tun_deadspace_gal: float = 0.0
    kettle_capacity_gal: float | None = None
    efficiency: float = 0.72
    grain_temp_f: float = 70
    groundwater_temp_f: float | None = None  # limits how cold a chiller can get
    chiller_approach_f: float = 4  # how close the chiller gets wort to the cooling-water temp
    keg_loss_gal: float = 0.25
    # Brew-day timing
    heat_to_strike_min: int = 30
    ramp_to_boil_min: int = 20
    chill_min: int = 25
    # Features that change the steps
    chiller: str = "immersion"  # immersion | plate
    recirc_pump: bool = False
    hop_basket: bool = False
    boil_note: str = ""

    @property
    def is_biab(self) -> bool:
        return self.system_type == "biab"


@dataclass
class Recipe:
    name: str
    style: str
    batch_size_gal: float
    boil_min: float
    mash_temp_f: float
    mash_min: float
    fermentables: list[Fermentable]
    hops: list[HopAddition]
    yeast: Yeast
    equipment: Equipment = field(default_factory=Equipment)
    carb_volumes: float = 2.4
    notes: str = ""
    whirlpool_temp_f: float = 170  # hop stand temperature; hotter pulls more bitterness
    category: str = ""             # e.g. "Clone"
    source: str = ""               # where the recipe comes from (credit it)
    source_url: str = ""

    def with_whirlpool(self, minutes: float | None = None, temp_f: float | None = None) -> "Recipe":
        """A copy with today's whirlpool time and/or temperature (every whirlpool addition gets the new time)."""
        hops = [replace(h, minutes=minutes) if minutes is not None and h.use == "whirlpool" else h
                for h in self.hops]
        return replace(self, hops=hops,
                       whirlpool_temp_f=self.whirlpool_temp_f if temp_f is None else temp_f)

    @property
    def whirlpool_min(self) -> float | None:
        """The whirlpool stand time (longest whirlpool addition), or None if there's no whirlpool."""
        times = [h.minutes for h in self.hops if h.use == "whirlpool"]
        return max(times) if times else None

    # --- derived targets -------------------------------------------------
    @property
    def grain_lbs(self) -> float:
        return sum(f.lbs for f in self.fermentables if f.mashed)

    @property
    def target_og(self) -> float:
        return calcs.estimate_og(
            [(f.lbs, f.ppg, f.mashed) for f in self.fermentables],
            self.equipment.efficiency,
            self.batch_size_gal,
        )

    @property
    def target_fg(self) -> float:
        return calcs.estimate_fg(self.target_og, self.yeast.attenuation)

    @property
    def target_abv(self) -> float:
        return calcs.abv(self.target_og, self.target_fg)

    @property
    def target_ibu(self) -> float:
        boil = [(h.alpha_pct, h.oz, h.minutes) for h in self.hops if h.use == "boil"]
        return calcs.total_ibu(boil, self.batch_size_gal, self.target_og)

    @property
    def target_srm(self) -> float:
        return calcs.srm_morey([(f.lbs, f.lovibond) for f in self.fermentables], self.batch_size_gal)

    def water(self) -> dict[str, float]:
        e = self.equipment
        if e.is_biab:
            return calcs.biab_water_volumes(
                self.grain_lbs,
                self.batch_size_gal,
                self.boil_min,
                kettle_capacity_gal=e.kettle_capacity_gal or 10.0,
                boil_off_gal_per_hr=e.boil_off_gal_per_hr,
                grain_absorption_gal_per_lb=e.grain_absorption_gal_per_lb,
                grain_displacement_gal_per_lb=e.grain_displacement_gal_per_lb,
                kettle_loss_gal=e.kettle_loss_gal,
            )
        return calcs.water_volumes(
            self.grain_lbs,
            self.batch_size_gal,
            self.boil_min,
            mash_ratio_qt_per_lb=e.mash_ratio_qt_per_lb,
            boil_off_gal_per_hr=e.boil_off_gal_per_hr,
            grain_absorption_gal_per_lb=e.grain_absorption_gal_per_lb,
            kettle_loss_gal=e.kettle_loss_gal,
            mash_tun_deadspace_gal=e.mash_tun_deadspace_gal,
        )


EQUIPMENT_DIR = Path(__file__).resolve().parents[2] / "equipment"


def load_equipment(settings: dict, equipment_dir: Path = EQUIPMENT_DIR) -> Equipment:
    """Build equipment from `profile = "<name>"` (equipment/<name>.toml) plus any overrides."""
    settings = dict(settings)
    values: dict = {}
    profile = settings.pop("profile", None)
    if profile:
        with open(equipment_dir / f"{profile}.toml", "rb") as fh:
            values.update(tomllib.load(fh)["equipment"])
    values.update(settings)
    return Equipment(**values)


def load_recipe(path: str | Path) -> Recipe:
    with open(path, "rb") as fh:
        data = tomllib.load(fh)
    r = data["recipe"]
    return Recipe(
        name=r["name"],
        style=r["style"],
        batch_size_gal=r["batch_size_gal"],
        boil_min=r.get("boil_min", 60),
        mash_temp_f=r.get("mash_temp_f", 152),
        mash_min=r.get("mash_min", 60),
        carb_volumes=r.get("carb_volumes", 2.4),
        whirlpool_temp_f=r.get("whirlpool_temp_f", 170),
        notes=r.get("notes", ""),
        category=r.get("category", ""),
        source=r.get("source", ""),
        source_url=r.get("source_url", ""),
        fermentables=[Fermentable(**f) for f in data.get("fermentables", [])],
        hops=[HopAddition(**h) for h in data.get("hops", [])],
        yeast=Yeast(**data["yeast"]),
        equipment=load_equipment(data.get("equipment", {})),
    )
