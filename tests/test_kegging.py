"""After fermentation: conditioning, ready and best-by dates, carbonation plans, stages through on tap."""
import shutil
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from brewday import calcs, logbook
from brewday.history import load_history
from brewday.kegging import PACKAGE_TYPES, carb_plan, load_style_conditioning
from brewday.reference import load_styles

ROOT = Path(__file__).resolve().parents[1]
SEEDS = ROOT / "warehouse" / "seeds"


@pytest.fixture
def seeds(tmp_path):
    for f in SEEDS.glob("*.csv"):
        shutil.copy(f, tmp_path / f.name)
    return tmp_path


def test_every_style_has_conditioning_values():
    cond = load_style_conditioning()
    styles = {s for ss in load_styles().values() for s in ss}
    assert styles <= set(cond)
    for c in cond.values():
        assert 1 <= c.condition_days <= 90 and 4 <= c.drink_within_weeks <= 156 and c.package_tip


def test_keg_plan_for_a_hazy_at_40f():
    p = carb_plan("Hazy IPA", date(2026, 12, 20), "keg", 40)
    assert p.volumes_co2 == 2.4 and p.serve_psi == calcs.keg_psi(2.4, 40)
    assert p.ready_on == date(2026, 12, 25) and p.drink_by == date(2027, 1, 31)
    assert p.carbonated_by == date(2026, 12, 27) and p.carbonated_by_burst == date(2026, 12, 23)
    assert p.burst_psi == round(p.serve_psi * 2)
    assert "oxygen" in p.tip and any("Set and forget" in line for line in p.lines())


def test_bottles_condition_at_least_two_weeks_and_get_priming_sugar():
    p = carb_plan("Hazy IPA", date(2026, 12, 20), "bottle", 40, volume_gal=4.5)
    assert p.ready_on == date(2027, 1, 3)
    assert p.priming_sugar_oz == calcs.priming_sugar_oz(4.5, 2.4, 68)
    assert p.lines()[0].startswith("Bottle conditioning")


def test_cans_carbonate_in_the_keg_first():
    p = carb_plan("American Stout", date(2026, 10, 29), "can", 38)
    assert any("then can it cold" in line for line in p.lines())
    assert "can" in PACKAGE_TYPES


def test_unknown_style_uses_defaults():
    p = carb_plan("Gruit", date(2026, 1, 1))
    assert (p.volumes_co2, p.temp_f, p.ready_on, p.drink_by) == (2.4, 38.0, date(2026, 1, 15), date(2026, 4, 23))


def test_stages_after_packaging(seeds):
    b = next(b for b in load_history(seeds) if b.batch_id == 13)          # West Coast IPA: 7 days, 8 weeks
    kegged = replace(b, tapped_date=None)
    assert kegged.stage_on(date(2026, 9, 15)) == "conditioning"
    assert kegged.stage_on(date(2026, 9, 19)) == "ready to tap"
    assert b.stage_on(date(2026, 9, 15)) == "on tap"                     # tapped wins
    assert replace(kegged, keg_date=None, volume_packaged_gal=None).stage_on(date(2026, 9, 15)) != "conditioning"


def test_on_tap_entry_sets_the_tapped_date(seeds):
    logbook.save_entry(logbook.NewEntry(14, date(2026, 12, 1), "package", item="can", amount=4.75, temp_f=40), seeds)
    b = next(b for b in load_history(seeds) if b.batch_id == 14)
    assert (b.keg_date, b.package_type, b.volume_packaged_gal, b.fridge_temp_f) == (date(2026, 12, 1), "can", 4.75, 40)
    assert b.stage_on(date(2026, 12, 2)) == "conditioning"
    result = logbook.save_entry(logbook.NewEntry(14, date(2026, 12, 20), "tapped"), seeds)
    assert any("tapped_date" in c for c in result.changes)
    b = next(b for b in load_history(seeds) if b.batch_id == 14)
    assert b.tapped_date == date(2026, 12, 20) and b.stage == "on tap"
    texts = [e.text for e in b.log]
    assert "Packaged 4.75 gal (can) at 40°F" in texts and "On tap" in texts


def test_package_type_is_checked(seeds):
    errors, _ = logbook.validate(logbook.NewEntry(14, date(2026, 12, 1), "package", item="growler"), seeds)
    assert any("keg, bottle, can" in e for e in errors)


def test_tapped_date_column_is_added_to_an_older_batches_file(seeds):
    path = seeds / "batches.csv"
    lines = path.read_text().splitlines()
    cols = lines[0].split(",")
    i = cols.index("tapped_date")
    path.write_text("\n".join(",".join(c for j, c in enumerate(line.split(",")) if j != i) for line in lines) + "\n")
    logbook.save_entry(logbook.NewEntry(14, date(2026, 12, 20), "tapped"), seeds)
    assert next(b for b in load_history(seeds) if b.batch_id == 14).tapped_date == date(2026, 12, 20)
