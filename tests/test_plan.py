from pathlib import Path

import pytest

from brewday.plan import after_brew_day, build_plan, render_plan
from brewday.recipe import load_recipe

RECIPES = Path(__file__).resolve().parents[1] / "recipes"


def test_recipe_targets_are_plausible():
    r = load_recipe(RECIPES / "citra_pale_ale.toml")
    assert 1.050 < r.target_og < 1.062
    assert 5.0 < r.target_abv < 6.5
    assert 25 < r.target_ibu < 45


def test_hop_alerts_land_at_the_right_boil_minute():
    r = load_recipe(RECIPES / "citra_pale_ale.toml")
    steps = build_plan(r)
    boil_start = next(s for s in steps if s.title.startswith("Boil starts")).start_min
    ten_min = next(s for s in steps if "Citra to the hop basket (10 min)" in s.title)
    sixty = next(s for s in steps if "Magnum to the hop basket (60 min)" in s.title)
    assert sixty.start_min == boil_start
    assert ten_min.start_min == boil_start + 50
    assert ten_min.alert


def test_steps_are_in_time_order():
    steps = build_plan(load_recipe(RECIPES / "irish_stout.toml"))
    times = [s.start_min for s in steps]
    assert times == sorted(times)


def test_dry_hop_and_keg_reminders():
    notes = after_brew_day(load_recipe(RECIPES / "citra_pale_ale.toml"))
    assert any("dry hop" in n for n in notes)
    assert any("PSI" in n for n in notes)


def test_render_includes_targets():
    text = render_plan(load_recipe(RECIPES / "irish_stout.toml"))
    assert "Targets: OG" in text and "Pitch" in text


def _tmp_recipe(tmp_path, grain_lbs, profile="clawhammer_biab_120v"):
    p = tmp_path / "r.toml"
    p.write_text(f"""
[recipe]
name = "Big Beer"
style = "Imperial Stout"
batch_size_gal = 5.5
[equipment]
profile = "{profile}"
[[fermentables]]
name = "2-Row"
lbs = {grain_lbs}
ppg = 37
lovibond = 2
[yeast]
name = "US-05"
""")
    return load_recipe(p)


def test_clawhammer_profile_loads_and_is_full_volume_biab():
    r = load_recipe(RECIPES / "citra_pale_ale.toml")
    assert r.equipment.is_biab and r.equipment.kettle_capacity_gal == 10.5
    w = r.water()
    assert w["sparge_water_gal"] == 0
    assert w["mash_volume_gal"] <= 10.5


def test_biab_flow_lifts_basket_and_skips_sparge():
    titles = [s.title for s in build_plan(load_recipe(RECIPES / "citra_pale_ale.toml"))]
    assert any("Lift the basket" in t for t in titles)
    assert not any("Vorlauf" in t or "sparge water" in t for t in titles)
    assert any("Sanitize the plate chiller" in t for t in titles)


def test_biab_heat_times_come_from_the_profile():
    steps = build_plan(load_recipe(RECIPES / "citra_pale_ale.toml"))
    mash_in = next(s for s in steps if s.title.startswith("Mash in"))
    boil = next(s for s in steps if s.title.startswith("Boil starts"))
    lift = next(s for s in steps if "Lift the basket" in s.title)
    assert mash_in.start_min == 60            # 60 min heat to strike
    assert boil.start_min - lift.start_min == 45  # 45 min mash -> boil


def test_well_water_chiller_floor_is_flagged():
    chill = next(s for s in build_plan(load_recipe(RECIPES / "citra_pale_ale.toml"))
                 if s.title.startswith("Chill"))
    assert "~76°F" in chill.detail


def test_big_grain_bill_overflows_into_sparge(tmp_path):
    w = _tmp_recipe(tmp_path, 20).water()
    assert w["sparge_water_gal"] > 0
    assert w["mash_volume_gal"] <= 10.0  # 10.5 gal kettle minus 0.5 headroom
    titles = [s.title for s in build_plan(_tmp_recipe(tmp_path, 20))]
    assert any("sparge water" in t for t in titles)


def test_three_vessel_profile_still_sparges(tmp_path):
    titles = [s.title for s in build_plan(_tmp_recipe(tmp_path, 11, "cooler_mash_tun"))]
    assert any("Vorlauf" in t for t in titles)


def test_progress_tracks_current_step_and_next_alert():
    from brewday.plan import progress
    steps = build_plan(load_recipe(RECIPES / "citra_pale_ale.toml"))
    p0 = progress(steps, 0)
    assert p0.current is steps[0] and p0.next_alert is not None and not p0.finished
    boil = next(s for s in steps if s.title.startswith("Boil starts"))
    p = progress(steps, boil.start_min + 1)
    assert p.next_alert.start_min > boil.start_min + 1
    assert p.next_alert_in_min == pytest.approx(p.next_alert.start_min - boil.start_min - 1)
    assert all(p.done[i] for i, s in enumerate(steps) if s.start_min + s.duration_min <= boil.start_min)
    end = max(s.start_min + s.duration_min for s in steps)
    assert progress(steps, end).finished and progress(steps, end).next_alert is None


def test_whirlpool_temperature_comes_from_the_recipe(tmp_path):
    text = (RECIPES / "citra_pale_ale.toml").read_text()
    assert "Whirlpool 20 min at ~170°F" in render_plan(load_recipe(RECIPES / "citra_pale_ale.toml"))
    hot = tmp_path / "hot.toml"
    hot.write_text(text.replace("[recipe]\n", "[recipe]\nwhirlpool_temp_f = 185\n", 1))
    plan = render_plan(load_recipe(hot))
    assert "Whirlpool 20 min at ~185°F" in plan and "drop to ~185°F" in plan


def test_todays_whirlpool_adjustment_shifts_the_plan():
    r = load_recipe(RECIPES / "citra_pale_ale.toml")
    assert r.whirlpool_min == 20
    longer = r.with_whirlpool(minutes=40, temp_f=185)
    assert all(h.minutes == 40 for h in longer.hops if h.use == "whirlpool")
    assert [h.minutes for h in longer.hops if h.use != "whirlpool"] == [h.minutes for h in r.hops if h.use != "whirlpool"]
    assert r.whirlpool_min == 20                      # original untouched
    end = lambda steps: max(s.start_min + s.duration_min for s in steps)
    assert end(build_plan(longer)) == end(build_plan(r)) + 20
    assert "Whirlpool 40 min at ~185°F" in render_plan(longer)


def test_clone_recipe_matches_its_published_numbers_and_credits_the_source():
    r = load_recipe(RECIPES / "clones" / "russian_river_pliny_the_elder_clone.toml")
    assert r.category == "Clone" and r.source.startswith("Brew Your Own") and r.source_url.startswith("https://")
    assert r.target_og == pytest.approx(1.074, abs=0.002)        # published OG
    assert r.target_fg == pytest.approx(1.014, abs=0.002)        # published FG
    assert 5.5 <= r.target_srm <= 7                              # published SRM 6
    plan = render_plan(r)
    assert "Source:  Brew Your Own (BYO) magazine" in plan and "Boil starts, 90 min" in plan
