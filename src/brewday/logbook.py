"""Write fermentation-log entries: validate, append to batch_log.csv, keep the batch in sync.

The app (and anything else that logs) goes through `save_entry`, so a row written here passes the
same checks as the warehouse's `assert_batch_log_valid` test. Side effects are opt-in and reported:

- a gravity reading labeled OG or FG can update the batch's measured OG / FG in batches.csv;
- a dry hop can be added to the hop schedule (batch_hops.csv), which IBUs and hop stats use;
  `save_dry_hops` logs several hops added together (one row per hop, same date and time) in one go;
- a package entry (keg, bottle or can) can set the batch's package date and type;
- an "on tap" entry (tapped) can set the batch's tapped date, when it's out for sharing;
- a volume labeled "into fermenter" can set the batch's volume into the fermenter (so efficiency calculates).

`start_batch` turns a recipe into a new batch (batches, grain bill and hop schedule) on brew day, and
`delete_entry` removes one log entry you got wrong.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .history import LOG_TYPES
from .kegging import PACKAGE_TYPES

LOG_COLUMNS = ["batch_id", "log_date", "log_time", "entry_type", "item", "amount", "unit",
               "gravity", "temp_f", "notes"]
GRAVITY_RANGE = (0.990, 1.200)          # same bounds as assert_batch_log_valid
GRAVITY_LABELS = ("OG", "FG", "pre-boil")
VOLUME_POINTS = ("water in", "pre-boil", "post-boil", "into fermenter")   # brew-day volumes, in gallons
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


@dataclass
class NewEntry:
    """One log entry as typed into the form (everything but batch, date and type is optional)."""
    batch_id: int
    log_date: date
    entry_type: str
    log_time: str | None = None
    item: str | None = None
    amount: float | None = None
    unit: str | None = None
    gravity: float | None = None
    temp_f: float | None = None
    notes: str | None = None


@dataclass
class SaveResult:
    row: dict
    changes: list[str] = field(default_factory=list)


def _g(x: float | None) -> str:
    return "" if x is None else f"{x:g}"


def _clean(text: str | None) -> str | None:
    text = (text or "").strip()
    return text or None


def _read(path: Path) -> tuple[list[str], list[dict]]:
    with open(path, newline="") as fh:
        reader = csv.DictReader(fh)
        return list(reader.fieldnames or []), list(reader)


def _write(path: Path, columns: list[str], rows: list[dict]) -> None:
    tmp = path.with_suffix(".csv.tmp")
    with open(tmp, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=columns, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows({c: (r.get(c) if r.get(c) is not None else "") for c in columns} for r in rows)
    tmp.replace(path)


def ensure_log_file(seed_dir: str | Path) -> Path:
    """Create batch_log.csv if missing; add the log_time column to an older file (rows unchanged)."""
    path = Path(seed_dir) / "batch_log.csv"
    if not path.exists():
        _write(path, LOG_COLUMNS, [])
        return path
    columns, rows = _read(path)
    if columns != LOG_COLUMNS:
        missing = [c for c in LOG_COLUMNS if c not in columns]
        if missing != ["log_time"] and missing:
            raise ValueError(f"batch_log.csv is missing columns: {', '.join(missing)}")
        _write(path, LOG_COLUMNS, rows)
    return path


def validate(entry: NewEntry, seed_dir: str | Path, hop_names: set[str] | None = None
             ) -> tuple[list[str], list[str]]:
    """Errors block saving; warnings don't. Errors mirror the warehouse tests on batch_log."""
    errors, warnings = [], []
    _, batches = _read(Path(seed_dir) / "batches.csv")
    batch = next((b for b in batches if int(b["batch_id"]) == entry.batch_id), None)
    if batch is None:
        return [f"No batch #{entry.batch_id}."], warnings
    t = entry.entry_type
    if t not in LOG_TYPES:
        errors.append(f"Unknown entry type {t!r}.")
    if entry.log_date < date.fromisoformat(batch["brew_date"]):
        errors.append(f"Date is before brew day ({batch['brew_date']}).")
    if entry.log_date > date.today():
        warnings.append("Date is in the future.")
    if entry.log_time and not _TIME.match(entry.log_time):
        errors.append("Time must be HH:MM (24-hour).")
    if t == "gravity":
        lo, hi = GRAVITY_RANGE
        if entry.gravity is None:
            errors.append("Enter the gravity reading.")
        elif not lo <= entry.gravity <= hi:
            errors.append(f"Gravity should be between {lo:.3f} and {hi:.3f}.")
        if entry.item and entry.item not in GRAVITY_LABELS:
            errors.append(f"Gravity label must be one of {', '.join(GRAVITY_LABELS)}.")
    if t in ("dry_hop", "addition") and not _clean(entry.item):
        errors.append("Say what was added." if t == "addition" else "Pick the hop.")
    if t == "dry_hop":
        if entry.amount is None or entry.amount <= 0:
            errors.append("Enter how much (oz).")
        if hop_names is not None and _clean(entry.item) and entry.item not in hop_names:
            warnings.append(f"{entry.item} isn't in the hop reference; IBU and hop stats will skip it.")
    if t == "volume":
        if entry.item not in VOLUME_POINTS:
            errors.append(f"Pick which volume: {', '.join(VOLUME_POINTS)}.")
        if entry.amount is None or entry.amount <= 0:
            errors.append("Enter the volume (gal).")
        elif entry.amount > 20:
            warnings.append("That's a lot of gallons for a homebrew batch; double-check the number.")
    if t == "package" and entry.item and entry.item not in PACKAGE_TYPES:
        errors.append(f"Packaged into must be one of {', '.join(PACKAGE_TYPES)}.")
    if t == "tapped" and not any(b["batch_id"] == str(entry.batch_id) and (b.get("keg_date") or "").strip()
                                 for b in batches):
        warnings.append("This batch has no package date yet; log the Package entry too.")
    if t == "temperature" and entry.temp_f is None:
        errors.append("Enter the temperature.")
    if t == "note" and not _clean(entry.notes):
        errors.append("Write the note.")
    return errors, warnings


def entry_row(entry: NewEntry) -> dict:
    """The CSV row for an entry, formatted like hand-written rows (3-decimal gravity, no trailing zeros)."""
    unit = _clean(entry.unit) or {"dry_hop": "oz", "volume": "gal"}.get(entry.entry_type) or \
        ("gal" if entry.entry_type == "package" and entry.amount is not None else None)
    return {
        "batch_id": entry.batch_id,
        "log_date": entry.log_date.isoformat(),
        "log_time": entry.log_time or "",
        "entry_type": entry.entry_type,
        "item": _clean(entry.item) or "",
        "amount": _g(entry.amount),
        "unit": unit or "",
        "gravity": f"{entry.gravity:.3f}" if entry.gravity is not None else "",
        "temp_f": _g(entry.temp_f),
        "notes": _clean(entry.notes) or "",
    }


def save_entry(entry: NewEntry, seed_dir: str | Path, *, sync_gravity: bool = True,
               schedule_days: float | None = None, set_keg_date: bool = True, set_tapped_date: bool = True,
               sync_volume: bool = True, hop_names: set[str] | None = None) -> SaveResult:
    """Validate and append the entry; apply the opted-in side effects. Raises ValueError on errors."""
    seed_dir = Path(seed_dir)
    errors, _ = validate(entry, seed_dir, hop_names)
    if errors:
        raise ValueError(" ".join(errors))
    path = ensure_log_file(seed_dir)
    row = entry_row(entry)
    with open(path, "a", newline="") as fh:
        csv.DictWriter(fh, fieldnames=LOG_COLUMNS, lineterminator="\n").writerow(row)
    result = SaveResult(row, [f"Logged: {entry.entry_type.replace('_', ' ')} on {row['log_date']}"])

    updates = {}
    if entry.entry_type == "gravity" and sync_gravity and entry.item in ("OG", "FG"):
        updates["actual_og" if entry.item == "OG" else "actual_fg"] = row["gravity"]
    if entry.entry_type == "volume" and sync_volume and entry.item == "into fermenter":
        updates["volume_into_fermenter_gal"] = row["amount"]
    if entry.entry_type == "package" and set_keg_date:
        updates["keg_date"] = row["log_date"]
        if row["amount"]:
            updates["volume_packaged_gal"] = row["amount"]
        if entry.item in PACKAGE_TYPES:
            updates["package_type"] = entry.item
    if entry.entry_type == "tapped" and set_tapped_date:
        updates["tapped_date"] = row["log_date"]
    if updates:
        result.changes += _update_batch(seed_dir, entry.batch_id, updates)

    if entry.entry_type == "dry_hop" and schedule_days is not None:
        result.changes += _add_dry_hop(seed_dir, entry, schedule_days)
    return result


def save_dry_hops(batch_id: int, log_date: date, hops: list[tuple[str, float | None]], seed_dir: str | Path, *,
                  log_time: str | None = None, temp_f: float | None = None, notes: str | None = None,
                  schedule_days: float | None = None, hop_names: set[str] | None = None) -> SaveResult:
    """Log a dry hop of one or more varieties as one entry per hop, all with the same date and time.

    All or nothing: if any hop fails validation (no amount, picked twice...) nothing is written. The
    temperature and note go on the first row so the timeline doesn't repeat them. With schedule_days,
    each hop not already scheduled as a dry hop is added to batch_hops.csv.
    """
    seed_dir = Path(seed_dir)
    entries, errors = dry_hop_entries(batch_id, log_date, hops, seed_dir, log_time=log_time, temp_f=temp_f,
                                      notes=notes, hop_names=hop_names)
    if errors:
        raise ValueError(" ".join(errors))
    path = ensure_log_file(seed_dir)
    rows = [entry_row(e) for e in entries]
    with open(path, "a", newline="") as fh:
        csv.DictWriter(fh, fieldnames=LOG_COLUMNS, lineterminator="\n").writerows(rows)
    what = ", ".join(f"{r['amount']} oz {r['item']}" for r in rows)
    result = SaveResult(rows[0], [f"Logged: dry hop {what} on {rows[0]['log_date']}"])
    if schedule_days is not None:
        for e in entries:
            result.changes += _add_dry_hop(seed_dir, e, schedule_days)
    return result


def dry_hop_entries(batch_id: int, log_date: date, hops: list[tuple[str, float | None]], seed_dir: str | Path, *,
                    log_time: str | None = None, temp_f: float | None = None, notes: str | None = None,
                    hop_names: set[str] | None = None) -> tuple[list[NewEntry], list[str]]:
    """The entries save_dry_hops would write, and the errors that would stop it (warnings are left to validate)."""
    errors: list[str] = []
    if not hops:
        return [], ["Pick at least one hop."]
    names = [_clean(h) for h, _ in hops]
    dupes = sorted({n for n in names if n and names.count(n) > 1})
    if dupes:
        errors.append(f"{', '.join(dupes)} is picked more than once; enter the total amount once.")
    entries = [NewEntry(batch_id, log_date, "dry_hop", log_time=log_time, item=h, amount=oz,
                        temp_f=temp_f if i == 0 else None, notes=notes if i == 0 else None)
               for i, (h, oz) in enumerate(hops)]
    for e in entries:
        errs, _ = validate(e, seed_dir, hop_names)
        errors += [f"{e.item}: {m}" if e.item and "oz" in m else m for m in errs]
    return entries, list(dict.fromkeys(errors))


def _update_batch(seed_dir: Path, batch_id: int, updates: dict) -> list[str]:
    path = seed_dir / "batches.csv"
    columns, rows = _read(path)
    changes = []
    for r in rows:
        if int(r["batch_id"]) == batch_id:
            for col, value in updates.items():
                if r.get(col, "") != value:
                    changes.append(f"Batch #{batch_id}: {col} {r.get(col) or '(blank)'} -> {value}")
                    r[col] = value
    if changes:
        columns += [c for c in updates if c not in columns]     # e.g. tapped_date on an older file
        _write(path, columns, rows)
    return changes


def _add_dry_hop(seed_dir: Path, entry: NewEntry, days: float) -> list[str]:
    """Add the dry hop to batch_hops.csv unless that hop is already scheduled as a dry hop."""
    path = seed_dir / "batch_hops.csv"
    columns, rows = _read(path)
    hop = _clean(entry.item)
    if any(int(r["batch_id"]) == entry.batch_id and r["hop"].strip() == hop
           and r["hop_use"].strip() == "dry_hop" for r in rows):
        return []
    rows.append({"batch_id": entry.batch_id, "hop": hop, "oz": _g(entry.amount), "alpha_pct": "",
                 "hop_use": "dry_hop", "minutes": _g(days)})
    _write(path, columns, rows)
    return [f"Hop schedule: added dry hop {_g(entry.amount)} oz {hop} ({_g(days)} days)"]


def delete_entry(seed_dir: str | Path, row: dict) -> bool:
    """Remove the first log row equal to `row` (as read from batch_log.csv). True if one was removed.

    Only the log entry goes; anything it set on the batch (OG, keg date...) stays as it is.
    """
    path = ensure_log_file(seed_dir)
    columns, rows = _read(path)
    want = {c: str(row.get(c, "") if row.get(c) is not None else "") for c in LOG_COLUMNS}
    for i, r in enumerate(rows):
        if {c: (r.get(c) or "") for c in LOG_COLUMNS} == want:
            del rows[i]
            _write(path, columns, rows)
            return True
    return False


def start_batch(recipe, seed_dir: str | Path, brew_date: date, style_family: str = "Other",
                package_type: str = "keg") -> SaveResult:
    """Create a batch from a recipe: a batches.csv row (targets from the recipe, actuals blank),
    its grain bill and hop schedule, and a brew-day note in the log. Returns the new batch's row."""
    seed_dir = Path(seed_dir)
    columns, batches = _read(seed_dir / "batches.csv")
    if any(b["batch_name"] == recipe.name and b["brew_date"] == brew_date.isoformat() for b in batches):
        raise ValueError(f"{recipe.name} is already logged for {brew_date:%m/%d}.")
    batch_id = max((int(b["batch_id"]) for b in batches), default=0) + 1
    row = {
        "batch_id": batch_id, "batch_name": recipe.name, "style": recipe.style, "style_family": style_family,
        "brew_date": brew_date.isoformat(), "keg_date": "", "batch_size_gal": _g(recipe.batch_size_gal),
        "target_og": f"{recipe.target_og:.3f}", "actual_og": "", "target_fg": f"{recipe.target_fg:.3f}",
        "actual_fg": "", "target_ibu": f"{recipe.target_ibu:.1f}", "mash_temp_f": _g(recipe.mash_temp_f),
        "target_efficiency_pct": _g(round(recipe.equipment.efficiency * 100, 1)), "yeast": recipe.yeast.name,
        "volume_into_fermenter_gal": "", "volume_packaged_gal": "", "package_type": package_type,
        "ingredient_cost_usd": "",
    }
    _write(seed_dir / "batches.csv", columns, batches + [row])

    fcols, ferms = _read(seed_dir / "batch_fermentables.csv")
    ferms += [{"batch_id": batch_id, "fermentable": f.name, "lbs": _g(f.lbs), "ppg": _g(f.ppg),
               "lovibond": _g(f.lovibond), "is_mashed": str(f.mashed).lower()} for f in recipe.fermentables]
    _write(seed_dir / "batch_fermentables.csv", fcols, ferms)

    hcols, hops = _read(seed_dir / "batch_hops.csv")
    hops += [{"batch_id": batch_id, "hop": h.name, "oz": _g(h.oz), "alpha_pct": _g(h.alpha_pct),
              "hop_use": h.use, "minutes": _g(h.minutes)} for h in recipe.hops]
    _write(seed_dir / "batch_hops.csv", hcols, hops)

    note = save_entry(NewEntry(batch_id, brew_date, "note", notes=f"Brewed from the recipe {recipe.name}"),
                      seed_dir)
    return SaveResult(row, [f"Batch #{batch_id} {recipe.name} started {brew_date:%m/%d}",
                            f"{len(recipe.fermentables)} fermentables and {len(recipe.hops)} hop additions "
                            "copied from the recipe"] + note.changes[1:])
