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


def test_volume_into_fermenter_sets_the_batch_volume_and_efficiency(seeds):
    errors, _ = validate(NewEntry(14, date(2026, 11, 7), "volume", item="kettle", amount=5), seeds)
    assert any("Pick which volume" in e for e in errors)
    result = save_entry(NewEntry(14, date(2026, 11, 7), "volume", item="into fermenter", amount=4.8), seeds)
    assert any("volume_into_fermenter_gal" in c for c in result.changes)
    assert rows(seeds / "batch_log.csv")[-1]["unit"] == "gal"
    b = next(b for b in load_history(seeds) if b.batch_id == 14)
    assert b.volume_into_fermenter_gal == 4.8 and b.actual_efficiency_pct is not None
    assert b.log[-1].text == "Volume 4.8 gal (into fermenter)"


def test_other_volumes_are_logged_without_touching_the_batch(seeds):
    before = (seeds / "batches.csv").read_text()
    save_entry(NewEntry(14, date(2026, 11, 7), "volume", item="water in", amount=7.6), seeds)
    assert (seeds / "batches.csv").read_text() == before


def test_start_batch_copies_the_recipe_into_the_log(seeds):
    from brewday.recipe import load_recipe
    recipe = load_recipe(Path(__file__).resolve().parents[1] / "recipes" / "citra_pale_ale.toml")
    result = logbook.start_batch(recipe, seeds, date(2026, 12, 20), "Hoppy")
    new_id = int(result.row["batch_id"])
    assert new_id == 15
    b = next(b for b in load_history(seeds) if b.batch_id == new_id)
    assert (b.name, b.style, b.brew_date, b.stage) == (recipe.name, recipe.style, date(2026, 12, 20), "fermenting")
    assert b.actual_og is None and len(b.fermentables) == len(recipe.fermentables)
    assert len(b.hop_additions) == len(recipe.hops) and b.yeast == recipe.yeast.name
    assert b.log[0].text == f"Brewed from the recipe {recipe.name}"
    target = next(r for r in rows(seeds / "batches.csv") if r["batch_id"] == str(new_id))
    assert float(target["target_og"]) == pytest.approx(recipe.target_og, abs=0.0005)
    with pytest.raises(ValueError, match="already logged"):
        logbook.start_batch(recipe, seeds, date(2026, 12, 20), "Hoppy")


def test_delete_entry_removes_exactly_one_row(seeds):
    save_entry(NewEntry(14, date(2026, 11, 20), "note", notes="Oops"), seeds)
    save_entry(NewEntry(14, date(2026, 11, 20), "note", notes="Oops"), seeds)
    before = rows(seeds / "batch_log.csv")
    target = before[-1]
    assert logbook.delete_entry(seeds, target)
    after = rows(seeds / "batch_log.csv")
    assert len(after) == len(before) - 1 and after[-1] == before[-2]
    assert not logbook.delete_entry(seeds, {**target, "notes": "never logged"})


def test_several_dry_hops_log_together_and_schedule_each(seeds):
    hops = [("Citra", 2.0), ("Mosaic", 1.5), ("Galaxy", 0.5)]
    result = logbook.save_dry_hops(14, date(2026, 11, 12), hops, seeds, log_time="18:30", temp_f=66,
                                   notes="Day 2 charge", schedule_days=4, hop_names=HOPS)
    log = [r for r in rows(seeds / "batch_log.csv") if r["entry_type"] == "dry_hop" and r["log_time"] == "18:30"]
    assert [(r["item"], r["amount"], r["unit"]) for r in log] == [("Citra", "2", "oz"), ("Mosaic", "1.5", "oz"),
                                                                  ("Galaxy", "0.5", "oz")]
    assert (log[0]["temp_f"], log[0]["notes"]) == ("66", "Day 2 charge")
    assert all(r["temp_f"] == "" and r["notes"] == "" for r in log[1:])
    assert result.changes[0] == "Logged: dry hop 2 oz Citra, 1.5 oz Mosaic, 0.5 oz Galaxy on 2026-11-12"
    scheduled = {r["hop"] for r in rows(seeds / "batch_hops.csv") if r["batch_id"] == "14" and r["hop_use"] == "dry_hop"}
    assert {"Citra", "Mosaic", "Galaxy"} <= scheduled
    day = next(d for d in load_history(seeds) if d.batch_id == 14).timeline()
    text = next(d.entries for d in day if d.log_date == date(2026, 11, 12))
    assert "Dry hop 2 oz Citra" in text and "Dry hop 1.5 oz Mosaic" in text


@pytest.mark.parametrize("hops, message", [
    ([], "at least one hop"),
    ([("Citra", 2.0), ("Citra", 1.0)], "more than once"),
    ([("Citra", 2.0), ("Mosaic", 0)], "Mosaic: Enter how much"),
])
def test_dry_hop_batch_is_all_or_nothing(seeds, hops, message):
    before = (seeds / "batch_log.csv").read_text()
    with pytest.raises(ValueError, match=message):
        logbook.save_dry_hops(14, date(2026, 11, 12), hops, seeds)
    assert (seeds / "batch_log.csv").read_text() == before
