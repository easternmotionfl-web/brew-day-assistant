"""Load batch history from the warehouse seed CSVs (or your own exports with the same columns)."""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from statistics import mean

from . import calcs
from .kegging import (DEFAULT_CONDITION_DAYS, DEFAULT_DRINK_WITHIN_WEEKS, drink_by_date, load_style_conditioning,
                      ready_date)
from .reference import REFERENCE_DIR, YeastSpec, load_hop_varieties, load_yeasts


LOG_TYPES = ("gravity", "volume", "temperature", "dry_hop", "addition", "transfer", "package", "tapped", "note")
LOG_TYPE_ORDER = {t: i for i, t in enumerate(LOG_TYPES, 1)}   # mirrors the dbt macro log_type_order


def _g(x: float) -> str:
    """Number without trailing zeros, like printf('%g') in DuckDB."""
    return f"{x:g}"


@dataclass
class LogEntry:
    """One fermentation-log entry (a row of batch_log.csv)."""
    log_date: date
    entry_type: str
    item: str | None = None
    amount: float | None = None
    unit: str | None = None
    gravity: float | None = None
    temp_f: float | None = None
    notes: str | None = None
    log_time: str | None = None   # optional "HH:MM"; orders same-day entries

    @property
    def is_fermentation_reading(self) -> bool:
        """Gravity readings that track fermentation (pre-boil is brew-day calibration)."""
        return self.entry_type == "gravity" and (self.item or "").lower() != "pre-boil"

    @property
    def text(self) -> str:
        """Readable line for the entry. Mirrors the dbt macro log_entry_text."""
        t = self.entry_type
        if t == "gravity":
            head = f"Gravity {self.gravity:.3f}" + (f" ({self.item})" if self.item else "")
        elif t == "volume":
            head = f"Volume {_g(self.amount)} {self.unit or 'gal'}" + (f" ({self.item})" if self.item else "")
        elif t == "temperature":
            head = f"Temp {_g(self.temp_f)}°F"
        elif t == "dry_hop":
            head = f"Dry hop {_g(self.amount)} {self.unit or 'oz'} {self.item}"
        elif t == "addition":
            amount = f"{_g(self.amount)} {self.unit or ''} " if self.amount is not None else ""
            head = f"Added {amount}{self.item}"
        elif t == "transfer":
            head = "Transferred" + (f" to {self.item}" if self.item else "")
        elif t == "package":
            head = "Packaged" + (f" {_g(self.amount)} {self.unit or 'gal'}" if self.amount is not None else "") \
                + (f" ({self.item})" if self.item else "")
        elif t == "tapped":
            head = "On tap" + (f" ({self.item})" if self.item else "")
        else:
            head = self.notes if self.notes is not None else (self.item or "")
            if self.temp_f is not None:
                head = f"{_g(self.temp_f)}°F - {head}"
        if self.temp_f is not None and t not in ("temperature", "note"):
            head += f" at {_g(self.temp_f)}°F"
        if self.notes is not None and t != "note":
            head += f" - {self.notes}"
        return head.strip()

    def sort_key(self) -> tuple:
        """Same-day order: by time when logged (untimed first), then entry type. Mirrors stg_batch_log."""
        return (self.log_time or "", LOG_TYPE_ORDER.get(self.entry_type, 7), self.item or "", self.text)


@dataclass
class LogDay:
    """One logged day of a batch (same as a row of mart_batch_timeline)."""
    log_date: date
    day_number: int
    entries: str
    gravity: float | None
    attenuation_so_far_pct: float | None
    points_dropped: float | None
    is_stable: bool | None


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
    actual_og: float | None  # None until measured
    actual_fg: float | None  # None while the batch is still fermenting
    target_efficiency_pct: float
    volume_into_fermenter_gal: float | None
    yeast: str
    volume_packaged_gal: float | None
    ingredient_cost_usd: float | None
    hops: list[str] = field(default_factory=list)
    hop_additions: list[HopUse] = field(default_factory=list)
    yeast_spec: YeastSpec | None = None
    batch_size_gal: float | None = None
    color_bill: list[tuple[float, float]] = field(default_factory=list)  # (lbs, lovibond)
    fermentables: list[tuple[float, float, bool]] = field(default_factory=list)
    fermentable_names: list[str] = field(default_factory=list)
    scores: list[dict] = field(default_factory=list)
    log: list[LogEntry] = field(default_factory=list)
    keg_date: date | None = None        # packaged on (keg, bottle or can)
    tapped_date: date | None = None     # put on tap / opened for sharing
    package_type: str | None = None
    condition_days: int = DEFAULT_CONDITION_DAYS
    drink_within_weeks: int = DEFAULT_DRINK_WITHIN_WEEKS

    def timeline(self) -> list[LogDay]:
        """One row per logged day, numbered from brew day (day 0). Mirrors mart_batch_timeline.

        The day's gravity is its lowest fermentation reading; points_dropped and is_stable compare it
        with the previous day that had a reading (stable = same gravity to 0.001).
        """
        by_day: dict[date, list[LogEntry]] = defaultdict(list)
        for e in self.log:
            by_day[e.log_date].append(e)
        days, prev = [], None
        for d in sorted(by_day):
            entries = sorted(by_day[d], key=LogEntry.sort_key)
            readings = [e.gravity for e in entries if e.is_fermentation_reading and e.gravity is not None]
            gravity = min(readings) if readings else None
            dropped = stable = atten = None
            if gravity is not None:
                if prev is not None:
                    dropped = round((prev - 1.0) * 1000.0 - (gravity - 1.0) * 1000.0, 0)
                    stable = abs(gravity - prev) < 0.0005
                if self.actual_og is not None:
                    atten = round(100.0 * (self.actual_og - gravity) / (self.actual_og - 1.0), 1)
                prev = gravity
            days.append(LogDay(d, (d - self.brew_date).days, "; ".join(e.text for e in entries),
                               gravity, atten, dropped, stable))
        return days

    @property
    def stage(self) -> str:
        return self.stage_on(date.today())

    @property
    def is_packaged(self) -> bool:
        return self.keg_date is not None or self.volume_packaged_gal is not None

    @property
    def ready_date(self) -> date | None:
        """When it's carbonated and conditioned enough to serve (fct_batches.ready_date)."""
        return ready_date(self.keg_date, self.condition_days, self.package_type) if self.keg_date else None

    @property
    def drink_by_date(self) -> date | None:
        """End of its best-flavor window (fct_batches.drink_by_date)."""
        return drink_by_date(self.keg_date, self.drink_within_weeks) if self.keg_date else None

    @property
    def fridge_temp_f(self) -> float | None:
        """Temperature logged on the latest package entry (the fridge or keezer it went into)."""
        temps = [e.temp_f for e in self.log if e.entry_type == "package" and e.temp_f is not None]
        return temps[-1] if temps else None

    def stage_on(self, today: date) -> str:
        """fermenting -> fg logged -> ready to keg -> conditioning -> ready to tap -> on tap.

        Same rules as fct_batches.batch_stage (see brewday.kegging).
        """
        if self.tapped_date is not None:
            return "on tap"
        if self.is_packaged:
            if self.ready_date is not None and today < self.ready_date:
                return "conditioning"
            return "ready to tap"
        if self.gravity_stable:
            return "ready to keg"
        if self.actual_fg is not None:
            return "fg logged"
        return "fermenting"

    @property
    def latest_gravity(self) -> float | None:
        """Most recent fermentation reading (fct_batches.latest_gravity)."""
        readings = [day.gravity for day in self.timeline() if day.gravity is not None]
        return readings[-1] if readings else None

    @property
    def gravity_stable(self) -> bool | None:
        """True when the latest reading matches the previous one (fct_batches.gravity_stable)."""
        readings = [day for day in self.timeline() if day.gravity is not None]
        return readings[-1].is_stable if readings else None

    @property
    def is_fermenting(self) -> bool:
        """True until a final gravity is logged."""
        return self.actual_fg is None

    @property
    def actual_efficiency_pct(self) -> float | None:
        """Brewhouse efficiency recalculated from the grain bill and measured OG (None until both are logged)."""
        if self.actual_og is None or not self.volume_into_fermenter_gal:
            return None
        return 100 * calcs.brewhouse_efficiency(
            self.fermentables, self.actual_og, self.volume_into_fermenter_gal)

    @property
    def abv(self) -> float | None:
        if self.actual_og is None or self.actual_fg is None:
            return None
        return calcs.abv(self.actual_og, self.actual_fg)

    @property
    def attenuation_pct(self) -> float | None:
        """Apparent attenuation in %, rounded to 0.1 like fct_batches.apparent_attenuation_pct."""
        if self.actual_og is None or self.actual_fg is None:
            return None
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
        return {"OG": self.actual_og, "FG": self.actual_fg, "ABV": round(self.abv, 2) if self.abv is not None else None,
                "IBU": self.estimated_ibu, "SRM": self.srm}

    @property
    def estimated_ibu(self) -> float | None:
        """Tinseth IBUs from the logged boil additions at measured OG (same as fct_batches.estimated_ibu)."""
        boil = [(h.alpha_pct, h.oz, h.minutes) for h in self.hop_additions
                if h.use == "boil" and h.alpha_pct is not None]
        if not self.hop_additions or self.actual_og is None or not self.volume_into_fermenter_gal:
            return None
        return round(calcs.total_ibu(boil, self.volume_into_fermenter_gal, self.actual_og), 1)

    @property
    def overall(self) -> float | None:
        """Brewer and guest averages blended by the guest weight (brewday.ratings; = fct_batches.avg_overall)."""
        from .ratings import blend, round2
        v = blend(self._overall_by("brewer"), self._overall_by("guest"))
        return None if v is None else round2(v)

    def _overall_by(self, rater_type: str) -> list[float]:
        return [s["overall"] for s in self.scores if s.get("rater_type", "brewer") == rater_type]

    @property
    def brewer_overall(self) -> float | None:
        from .ratings import round2
        vals = self._overall_by("brewer")
        return round2(mean(vals)) if vals else None

    @property
    def guest_overall(self) -> float | None:
        from .ratings import round2
        vals = self._overall_by("guest")
        return round2(mean(vals)) if vals else None

    @property
    def guest_count(self) -> int:
        return len(self._overall_by("guest"))

    @property
    def tasting_notes(self) -> str:
        return " ".join(s["notes"] for s in self.scores).lower()

    @property
    def brew_again(self) -> bool:
        """Your call when you've rated it; otherwise whether any guest would drink it again."""
        own = [s for s in self.scores if s.get("rater_type", "brewer") == "brewer"]
        return any(s["would_brew_again"] for s in (own or self.scores))


def _opt_float(value: str | None) -> float | None:
    """Blank CSV cells (not measured yet) become None."""
    value = (value or "").strip()
    return float(value) if value else None

def _opt_date(value: str | None) -> date | None:
    value = (value or "").strip()
    return date.fromisoformat(value) if value else None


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
    cond = load_style_conditioning(reference_dir)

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
    ferm_names = defaultdict(list)
    colors = defaultdict(list)
    for row in _read(seed_dir / "batch_fermentables.csv"):
        ferms[int(row["batch_id"])].append(
            (float(row["lbs"]), float(row["ppg"]), row["is_mashed"].strip().lower() == "true"))
        colors[int(row["batch_id"])].append((float(row["lbs"]), float(row["lovibond"])))
        ferm_names[int(row["batch_id"])].append(row["fermentable"].strip())

    scores = defaultdict(list)
    for row in _read(seed_dir / "tastings.csv"):
        scores[int(row["batch_id"])].append({
            "overall": float(row["overall"]),
            "rater_type": (row.get("rater_type") or "brewer").strip().lower() or "brewer",
            "taster": row["taster"].strip(),
            "mouthfeel": float(row["mouthfeel"]),
            "would_brew_again": row["would_brew_again"].strip().lower() == "true",
            "notes": row["notes"],
        })

    logs = defaultdict(list)
    log_path = seed_dir / "batch_log.csv"
    for row in _read(log_path) if log_path.exists() else []:
        entry_type = row["entry_type"].strip().lower()
        unit = (row.get("unit") or "").strip() or {"dry_hop": "oz", "volume": "gal"}.get(entry_type)
        logs[int(row["batch_id"])].append(LogEntry(
            log_date=date.fromisoformat(row["log_date"].strip()),
            entry_type=entry_type,
            item=(row.get("item") or "").strip() or None,
            amount=_opt_float(row.get("amount")),
            unit=unit,
            gravity=_opt_float(row.get("gravity")),
            temp_f=_opt_float(row.get("temp_f")),
            notes=(row.get("notes") or "").strip() or None,
            log_time=(row.get("log_time") or "").strip() or None,
        ))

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
            actual_og=_opt_float(row["actual_og"]),
            actual_fg=_opt_float(row["actual_fg"]),
            target_efficiency_pct=float(row["target_efficiency_pct"]),
            volume_into_fermenter_gal=_opt_float(row["volume_into_fermenter_gal"]),
            yeast=row["yeast"],
            volume_packaged_gal=float(row["volume_packaged_gal"]) if row["volume_packaged_gal"] else None,
            ingredient_cost_usd=_opt_float(row["ingredient_cost_usd"]),
            hops=hops[bid],
            hop_additions=additions[bid],
            yeast_spec=yeasts.get(row["yeast"].strip()),
            batch_size_gal=float(row["batch_size_gal"]) if row.get("batch_size_gal") else None,
            color_bill=colors[bid],
            fermentables=ferms[bid],
            fermentable_names=ferm_names[bid],
            scores=scores[bid],
            log=logs[bid],
            keg_date=_opt_date(row.get("keg_date")),
            tapped_date=_opt_date(row.get("tapped_date")),
            package_type=(row.get("package_type") or "").strip().lower() or None,
            condition_days=cond[row["style"]].condition_days if row["style"] in cond else DEFAULT_CONDITION_DAYS,
            drink_within_weeks=(cond[row["style"]].drink_within_weeks if row["style"] in cond
                                else DEFAULT_DRINK_WITHIN_WEEKS),
        ))
    return sorted(batches, key=lambda b: b.brew_date)
