"""Ratings from the brewer and from guests: save them, and combine them into one score per beer.

Each tasting row has a rater_type: `brewer` (you) or `guest` (friends, family, later customers).
A beer's score blends the two averages with a guest weight you choose:

    score = (1 - w) * brewer average + w * guest average      (both rated)
    score = whichever average exists                           (only one side rated)

w comes from the BREWDAY_GUEST_WEIGHT environment variable (0 to 1, default 0.25, so your own
palate drives the recommendations and guests nudge them). The warehouse reads the same variable
(int_batch_tastings_summary), so Python and dbt give the same number.

`save_rating` is what the app's Rate screen calls: scores 1-5, a name, and one rating per person
per beer, the same rules as the warehouse tests on tastings.
"""

from __future__ import annotations

import csv
import math
import os
from dataclasses import dataclass
from pathlib import Path
from statistics import mean

RATER_TYPES = ("brewer", "guest")
DEFAULT_GUEST_WEIGHT = 0.25
TASTING_COLUMNS = ["tasting_id", "batch_id", "taster", "rater_type", "aroma", "flavor", "mouthfeel",
                   "overall", "would_brew_again", "notes"]
SCORE_FIELDS = ("aroma", "flavor", "mouthfeel", "overall")


def guest_weight() -> float:
    """The guest weight from BREWDAY_GUEST_WEIGHT, clamped to 0-1 (default 0.25)."""
    try:
        w = float(os.environ.get("BREWDAY_GUEST_WEIGHT", DEFAULT_GUEST_WEIGHT))
    except ValueError:
        return DEFAULT_GUEST_WEIGHT
    return min(1.0, max(0.0, w))


def round2(x: float) -> float:
    """Round to 2 decimals half away from zero, like DuckDB's round() (Python's round() goes half to even)."""
    return math.floor(abs(x) * 100 + 0.5) / 100 * (1 if x >= 0 else -1)


def blend(brewer: list[float], guest: list[float], weight: float | None = None) -> float | None:
    """One score from the brewer's and the guests' scores (see the module docstring)."""
    w = guest_weight() if weight is None else weight
    if brewer and guest:
        return (1 - w) * mean(brewer) + w * mean(guest)
    if brewer:
        return mean(brewer)
    if guest:
        return mean(guest)
    return None


@dataclass
class Rating:
    batch_id: int
    taster: str
    rater_type: str
    aroma: float | None
    flavor: float | None
    mouthfeel: float | None
    overall: float | None
    would_drink_again: bool | None
    notes: str | None = None


def _g(x: float) -> str:
    return f"{x:g}"


def _read(path: Path) -> tuple[list[str], list[dict]]:
    with open(path, newline="") as fh:
        reader = csv.DictReader(fh)
        return list(reader.fieldnames or []), list(reader)


def _write(path: Path, rows: list[dict]) -> None:
    tmp = path.with_suffix(".csv.tmp")
    with open(tmp, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=TASTING_COLUMNS, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows({c: (r.get(c) if r.get(c) is not None else "") for c in TASTING_COLUMNS} for r in rows)
    tmp.replace(path)


def ensure_tastings_file(seed_dir: str | Path) -> Path:
    """Create tastings.csv if missing; add the rater_type column to an older file (existing rows = brewer)."""
    path = Path(seed_dir) / "tastings.csv"
    if not path.exists():
        _write(path, [])
        return path
    columns, rows = _read(path)
    if columns != TASTING_COLUMNS:
        missing = [c for c in TASTING_COLUMNS if c not in columns]
        if missing not in ([], ["rater_type"]):
            raise ValueError(f"tastings.csv is missing columns: {', '.join(missing)}")
        for r in rows:
            r["rater_type"] = (r.get("rater_type") or "brewer").strip() or "brewer"
        _write(path, rows)
    return path


def validate_rating(r: Rating, seed_dir: str | Path) -> list[str]:
    """Errors that block saving (mirrors assert_scores_in_range and the one-rating-per-person rule)."""
    errors = []
    seed_dir = Path(seed_dir)
    _, batches = _read(seed_dir / "batches.csv")
    if not any(int(b["batch_id"]) == r.batch_id for b in batches):
        errors.append(f"No batch #{r.batch_id}.")
    name = (r.taster or "").strip()
    if not name:
        errors.append("Enter your name.")
    if r.rater_type not in RATER_TYPES:
        errors.append(f"Rater must be one of {', '.join(RATER_TYPES)}.")
    for f in SCORE_FIELDS:
        v = getattr(r, f)
        if v is None:
            errors.append(f"Rate the {f}.")
        elif not 1 <= v <= 5:
            errors.append(f"{f.capitalize()} must be 1 to 5.")
    if r.would_drink_again is None:
        errors.append("Say whether you'd drink it again.")
    path = seed_dir / "tastings.csv"
    if name and path.exists():
        _, rows = _read(path)
        if any(int(t["batch_id"]) == r.batch_id and t["taster"].strip().lower() == name.lower() for t in rows):
            errors.append(f"{name} has already rated this beer.")
    return errors


def save_rating(r: Rating, seed_dir: str | Path) -> dict:
    """Validate and append the rating to tastings.csv. Returns the row; raises ValueError on errors."""
    errors = validate_rating(r, seed_dir)
    if errors:
        raise ValueError(" ".join(errors))
    path = ensure_tastings_file(seed_dir)
    _, rows = _read(path)
    row = {
        "tasting_id": max((int(t["tasting_id"]) for t in rows), default=0) + 1,
        "batch_id": r.batch_id,
        "taster": " ".join(r.taster.split()),
        "rater_type": r.rater_type,
        **{f: _g(getattr(r, f)) for f in SCORE_FIELDS},
        "would_brew_again": str(bool(r.would_drink_again)).lower(),
        "notes": " ".join((r.notes or "").split()),
    }
    with open(path, "a", newline="") as fh:
        csv.DictWriter(fh, fieldnames=TASTING_COLUMNS, lineterminator="\n").writerow(row)
    return row
