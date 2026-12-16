"""Saving log entries: validation mirrors the warehouse tests; side effects are opt-in."""
import csv
import shutil
from datetime import date
from pathlib import Path

import pytest

from brewday import logbook
from brewday.history import load_history
from brewday.logbook import NewEntry, save_entry, validate
from brewday.reference import load_hop_varieties

SEEDS = Path(__file__).resolve().parents[1] / "warehouse" / "seeds"
HOPS = set(load_hop_varieties())


@pytest.fixture
def seeds(tmp_path):
    for f in SEEDS.glob("*.csv"):
        shutil.copy(f, tmp_path / f.name)
    return tmp_path


def rows(path):
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


@pytest.mark.parametrize("entry, message", [
    (NewEntry(14, date(2026, 11, 20), "gravity"), "Enter the gravity"),
    (NewEntry(14, date(2026, 11, 20), "gravity", gravity=1.5), "between"),
    (NewEntry(14, date(2026, 11, 1), "gravity", gravity=1.01), "before brew day"),
    (NewEntry(14, date(2026, 11, 20), "dry_hop", amount=1), "Pick the hop"),
    (NewEntry(14, date(2026, 11, 20), "addition"), "Say what was added"),
    (NewEntry(14, date(2026, 11, 20), "temperature"), "Enter the temperature"),
    (NewEntry(14, date(2026, 11, 20), "note", notes="  "), "Write the note"),
    (NewEntry(14, date(2026, 11, 20), "note", notes="x", log_time="7pm"), "HH:MM"),
    (NewEntry(99, date(2026, 11, 20), "note", notes="x"), "No batch #99"),
])
def test_validation_errors(seeds, entry, message):
    errors, _ = validate(entry, seeds, HOPS)
    assert any(message in e for e in errors)


def test_unknown_hop_is_a_warning_not_an_error(seeds):
    errors, warnings = validate(NewEntry(14, date(2026, 11, 20), "dry_hop", item="Homegrown", amount=1),
                                seeds, HOPS)
    assert not errors and "Homegrown" in warnings[0]


def test_gravity_reading_round_trips_into_the_timeline(seeds):
    save_entry(NewEntry(14, date(2026, 11, 20), "gravity", log_time="18:05", gravity=1.016, temp_f=64,
                        notes="Clearing, tastes roasty"), seeds)
    last = rows(seeds / "batch_log.csv")[-1]
    assert last == {"batch_id": "14", "log_date": "2026-11-20", "log_time": "18:05", "entry_type": "gravity",
                    "item": "", "amount": "", "unit": "", "gravity": "1.016", "temp_f": "64",
                    "notes": "Clearing, tastes roasty"}
    b = next(b for b in load_history(seeds) if b.batch_id == 14)
    assert b.latest_gravity == 1.016 and b.gravity_stable is True   # matches the 11/17 reading


def test_og_label_updates_the_batch_only_when_asked(seeds):
    save_entry(NewEntry(14, date(2026, 11, 7), "gravity", item="OG", gravity=1.046), seeds, sync_gravity=False)
    assert next(r for r in rows(seeds / "batches.csv") if r["batch_id"] == "14")["actual_og"] == "1.045"
    result = save_entry(NewEntry(14, date(2026, 11, 7), "gravity", item="OG", gravity=1.046), seeds)
    assert next(r for r in rows(seeds / "batches.csv") if r["batch_id"] == "14")["actual_og"] == "1.046"
    assert any("actual_og 1.045 -> 1.046" in c for c in result.changes)


def test_package_sets_keg_date(seeds):
    save_entry(NewEntry(14, date(2026, 12, 1), "package", item="keg"), seeds)
    batch = next(r for r in rows(seeds / "batches.csv") if r["batch_id"] == "14")
    assert batch["keg_date"] == "2026-12-01" and batch["package_type"] == "keg"


def test_dry_hop_added_to_schedule_once(seeds):
    entry = NewEntry(14, date(2026, 11, 12), "dry_hop", item="Citra", amount=1.5)
    first = save_entry(entry, seeds, schedule_days=4)
    second = save_entry(entry, seeds, schedule_days=4)
    scheduled = [r for r in rows(seeds / "batch_hops.csv")
                 if r["batch_id"] == "14" and r["hop"] == "Citra" and r["hop_use"] == "dry_hop"]
    assert len(scheduled) == 1 and scheduled[0]["oz"] == "1.5" and scheduled[0]["minutes"] == "4"
    assert any("Hop schedule" in c for c in first.changes) and not any("Hop schedule" in c for c in second.changes)


def test_save_refuses_invalid_entries(seeds):
    before = (seeds / "batch_log.csv").read_text()
    with pytest.raises(ValueError):
        save_entry(NewEntry(14, date(2026, 11, 20), "gravity"), seeds)
    assert (seeds / "batch_log.csv").read_text() == before


def test_older_log_file_gets_log_time_column(seeds):
    path = seeds / "batch_log.csv"
    old = [r for r in rows(path)]
    cols = [c for c in logbook.LOG_COLUMNS if c != "log_time"]
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(old)
    logbook.ensure_log_file(seeds)
    assert list(rows(path)[0]) == logbook.LOG_COLUMNS
    assert len(rows(path)) == len(old)
