"""Fermentation log: entry text, daily timeline, stable-gravity check (mirrors mart_batch_timeline)."""
import shutil
from datetime import date
from pathlib import Path

import pytest

from brewday.cli import main
from brewday.history import LogEntry, load_history

ROOT = Path(__file__).resolve().parents[1]
SEEDS = ROOT / "warehouse" / "seeds"
D = date(2026, 12, 11)


@pytest.mark.parametrize("entry, text", [
    (LogEntry(D, "gravity", "FG", gravity=1.02), "Gravity 1.020 (FG)"),
    (LogEntry(D, "gravity", gravity=1.0155, temp_f=66), "Gravity 1.016 at 66°F"),
    (LogEntry(D, "temperature", temp_f=65, notes="Diacetyl rest"), "Temp 65°F - Diacetyl rest"),
    (LogEntry(D, "dry_hop", "Citra", 1.0, "oz"), "Dry hop 1 oz Citra"),
    (LogEntry(D, "dry_hop", "Motueka", 0.76), "Dry hop 0.76 oz Motueka"),
    (LogEntry(D, "addition", "Coffee beans", 3.5, "oz", temp_f=50, notes="Lightly crushed"),
     "Added 3.5 oz Coffee beans at 50°F - Lightly crushed"),
    (LogEntry(D, "addition", "Gelatin"), "Added Gelatin"),
    (LogEntry(D, "transfer", "secondary"), "Transferred to secondary"),
    (LogEntry(D, "package", "keg"), "Packaged (keg)"),
    (LogEntry(D, "note", notes="Krausen falling"), "Krausen falling"),
    (LogEntry(D, "note", temp_f=66, notes="Held overnight"), "66°F - Held overnight"),
])
def test_entry_text(entry, text):
    assert entry.text == text


def _batch(bid, seeds=SEEDS):
    return next(b for b in load_history(seeds) if b.batch_id == bid)


def test_timeline_lists_only_logged_days_with_day_numbers():
    days = _batch(12).timeline()
    assert [d.day_number for d in days] == [0, 7, 10, 39, 41, 42]
    assert days[0].entries == "Gravity 1.041 (OG); Temp 50°F - Pitched cold"
    assert days[1].points_dropped == 30 and days[1].attenuation_so_far_pct == 73.2
    assert days[2].gravity is None and days[2].is_stable is None
    assert days[4].is_stable is True


def test_gravity_stable_needs_two_matching_readings():
    finished, conditioning = _batch(12), _batch(14)
    assert finished.gravity_stable is True and finished.latest_gravity == 1.007
    assert conditioning.gravity_stable is False and conditioning.latest_gravity == 1.016


def test_pre_boil_reading_is_not_a_fermentation_reading(tmp_path):
    for f in SEEDS.glob("*.csv"):
        shutil.copy(f, tmp_path / f.name)
    with open(tmp_path / "batch_log.csv", "a") as fh:
        fh.write("14,2026-11-07,,gravity,pre-boil,,,1.040,,\n")
    b = _batch(14, tmp_path)
    assert b.timeline()[0].gravity == 1.045
    assert "Gravity 1.040 (pre-boil)" in b.timeline()[0].entries


def test_history_loads_without_a_log_file(tmp_path):
    for f in SEEDS.glob("*.csv"):
        if f.name != "batch_log.csv":
            shutil.copy(f, tmp_path / f.name)
    b = _batch(12, tmp_path)
    assert b.log == [] and b.timeline() == [] and b.latest_gravity is None


def test_log_command(capsys):
    main(["log", "lawnmower", "--history", str(SEEDS)])
    out = capsys.readouterr().out
    assert "Day 41" in out and "stable" in out and "Diacetyl rest" in out


def test_same_day_entries_follow_log_time():
    later = LogEntry(D, "gravity", gravity=1.05, log_time="18:30")
    earlier = LogEntry(D, "note", notes="Pitched", log_time="09:15")
    untimed = LogEntry(D, "note", notes="Untimed")
    assert sorted([later, earlier, untimed], key=LogEntry.sort_key) == [untimed, earlier, later]
