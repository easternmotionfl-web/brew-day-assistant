"""Smoke tests of the Streamlit app (skipped without the `app` extra)."""
import csv
import shutil
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")

ROOT = Path(__file__).resolve().parents[1]
APP = str(ROOT / "app" / "streamlit_app.py")


@pytest.fixture
def seeds(tmp_path, monkeypatch):
    for f in (ROOT / "warehouse" / "seeds").glob("*.csv"):
        shutil.copy(f, tmp_path / f.name)
    monkeypatch.setenv("BREWDAY_SEEDS", str(tmp_path))
    # Like CI: no private recipes, whatever is in recipes_private/ on this machine.
    monkeypatch.setenv("BREWDAY_RECIPES_DIR", str(tmp_path / "no_private_recipes"))
    return tmp_path


def _app():
    return st_testing.AppTest.from_file(APP, default_timeout=30)


def test_home_shows_what_is_fermenting_and_on_tap(seeds):
    at = _app().run()
    assert not at.exception
    text = " ".join(m.value for m in at.markdown)
    assert "Oatmeal Stout" in " ".join(h.value for h in at.subheader)
    assert "On tap" in text and "Brew next" in text


def test_home_log_button_opens_the_form_on_that_batch(seeds):
    at = _app().run()
    at.button(key="log_14").click().run()
    assert not at.exception
    assert at.selectbox(key="batch").value.startswith("#14 ")


def test_log_entry_saves_a_gravity_reading(seeds):
    at = _app().run()
    at.switch_page("views/log.py").run()
    assert not at.exception
    assert at.selectbox(key="batch").value.startswith("#14 ")
    at.number_input(key="gravity").set_value(1.015)
    at.text_area(key="notes").input("From the app test")
    at.button(key="save").click().run()
    assert not at.exception
    with open(seeds / "batch_log.csv", newline="") as fh:
        last = list(csv.DictReader(fh))[-1]
    assert (last["batch_id"], last["entry_type"], last["gravity"], last["notes"]) == \
        ("14", "gravity", "1.015", "From the app test")
    assert "Logged" in at.success[0].value


def test_sample_data_is_read_only(monkeypatch, tmp_path):
    monkeypatch.delenv("BREWDAY_SEEDS", raising=False)
    monkeypatch.setenv("BREWDAY_RECIPES_DIR", str(tmp_path / "no_private_recipes"))
    before = (ROOT / "warehouse" / "seeds" / "batch_log.csv").read_text()
    at = _app().run()
    at.switch_page("views/log.py").run()
    assert "Demo mode" in at.info[0].value
    at.button(key="save").click().run()
    assert not at.exception
    assert (ROOT / "warehouse" / "seeds" / "batch_log.csv").read_text() == before


def test_brew_day_timer_starts_and_survives_reload(seeds):
    at = _app().run()
    at.switch_page("views/brew_day.py").run()
    assert not at.exception
    at.button(key="start").click().run()
    assert not at.exception
    assert "start" in at.query_params
    params = dict(at.query_params)
    again = _app()
    again.query_params.update(params)
    again.run()
    again.switch_page("views/brew_day.py").run()
    assert not again.exception
    assert any("since start" in m.value for m in again.markdown)


def test_brew_day_timer_survives_switching_screens(seeds):
    at = _app().run()
    at.switch_page("views/brew_day.py").run()
    at.button(key="start").click().run()
    at.switch_page("views/home.py").run()
    at.query_params.clear()
    at.switch_page("views/brew_day.py").run()
    assert not at.exception
    assert any("since start" in m.value for m in at.markdown)


def test_recipe_list_uses_recipe_names_with_your_own_first(tmp_path, monkeypatch):
    import sys
    sys.path.insert(0, str(ROOT / "app"))
    import common
    (tmp_path / "recipes_private").mkdir()
    (tmp_path / "recipes_private" / "my_ipa.toml").write_text('[recipe]\nname = "My IPA"\n')
    monkeypatch.setenv("BREWDAY_RECIPES_DIR", str(tmp_path / "recipes_private"))
    labels = list(common.recipe_files())
    assert labels[0] == "My IPA" and "Citra Pale Ale (sample)" in labels
    clone = "Russian River Pliny the Elder Clone (clone)"
    assert labels.index(clone) < labels.index("Citra Pale Ale (sample)")   # own, then clones, then samples


def test_brew_day_whirlpool_adjustment_updates_plan_and_url(seeds):
    at = _app().run()
    at.switch_page("views/brew_day.py").run()
    at.selectbox(key="recipe").select("Citra Pale Ale (sample)").run()   # has a whirlpool
    wp = [n for n in at.number_input if n.key.startswith("wp_min_")][0]
    temp = [n for n in at.number_input if n.key.startswith("wp_temp_")][0]
    wp.set_value(40)
    temp.set_value(185)
    at.run()
    assert not at.exception
    assert at.query_params["wp_min"] == ["40"] or at.query_params["wp_min"] == "40"
    assert any("Whirlpool 40 min at ~185°F" in m.value for m in at.markdown)


def test_recipe_builder_drafts_and_saves_a_recipe(seeds, tmp_path, monkeypatch):
    monkeypatch.setenv("BREWDAY_RECIPES_DIR", str(tmp_path / "mine"))
    at = _app().run()
    at.switch_page("views/recipes.py").run()
    at.selectbox(key="rb_style").select("American Pale Ale").run()
    assert not at.exception
    at.button[0].click().run()                      # Build draft
    assert not at.exception
    assert {m.label for m in at.metric} == {"OG", "FG", "ABV", "IBU", "SRM"}
    at.button(key="rb_save").click().run()
    assert not at.exception
    saved = tmp_path / "mine" / "my_american_pale_ale.toml"
    assert saved.exists()
    from brewday.recipe import load_recipe
    assert load_recipe(saved).style == "American Pale Ale"


def test_recipe_builder_shows_hop_roles_and_takes_picked_malts(seeds, tmp_path, monkeypatch):
    monkeypatch.setenv("BREWDAY_RECIPES_DIR", str(tmp_path / "mine"))
    at = _app().run()
    at.switch_page("views/recipes.py").run()
    at.selectbox(key="rb_style").select("American Pale Ale").run()
    assert any("Flavor / aroma" in m.value or "Bittering" in m.value for m in at.markdown)
    malts = next(m for m in at.multiselect if m.label == "Fermentables")
    assert "2-Row Pale Malt" in malts.value
    malts.select("Flaked Oats")                     # form widgets commit on submit
    at.button[0].click().run()                      # Build draft
    assert not at.exception
    assert any("Flaked Oats" in c.value for c in at.caption)


def test_recipe_builder_is_download_only_on_sample_data(monkeypatch, tmp_path):
    monkeypatch.delenv("BREWDAY_SEEDS", raising=False)
    monkeypatch.setenv("BREWDAY_RECIPES_DIR", str(tmp_path / "mine"))
    at = _app().run()
    at.switch_page("views/recipes.py").run()
    at.button[0].click().run()
    assert not at.exception
    assert any("Demo mode" in i.value for i in at.info)
    assert not (tmp_path / "mine").exists()


def test_opened_recipe_saves_back_to_its_own_file(seeds, tmp_path, monkeypatch):
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "house_pale.toml").write_text((ROOT / "recipes" / "citra_pale_ale.toml").read_text()
                                          .replace('name = "Citra Pale Ale"', 'name = "House Pale"'))
    monkeypatch.setenv("BREWDAY_RECIPES_DIR", str(mine))
    at = _app().run()
    at.switch_page("views/recipes.py").run()
    at.button_group(key="rb_mode").set_value("One of my recipes").run()
    at.selectbox(key="rb_pick").select("House Pale").run()
    at.button(key="rb_open").click().run()
    assert not at.exception
    at.checkbox[0].check().run()                    # replace the existing file
    at.button(key="rb_save").click().run()
    assert sorted(p.name for p in mine.iterdir()) == ["house_pale.toml"]
    from brewday.recipe import load_recipe
    assert load_recipe(mine / "house_pale.toml").name == "House Pale"


def test_start_batch_from_brew_day_opens_the_log_on_the_new_batch(seeds):
    at = _app().run()
    at.switch_page("views/brew_day.py").run()
    at.selectbox(key="recipe").select("Citra Pale Ale (sample)").run()
    at.button(key="bd_batch_start").click().run()
    assert not at.exception
    assert at.selectbox(key="batch").value == "#15 Citra Pale Ale"
    assert any("Batch #15 Citra Pale Ale started" in s.value for s in at.success)


def test_volume_entry_and_delete_from_the_log_screen(seeds):
    at = _app().run()
    at.switch_page("views/log.py").run()
    at.button_group(key="entry_type").set_value("Volume").run()
    at.number_input(key="vol_gal").set_value(5.25).run()
    at.button(key="save").click().run()
    assert not at.exception
    with open(seeds / "batch_log.csv", newline="") as fh:
        last = list(csv.DictReader(fh))[-1]
    assert (last["entry_type"], last["item"], last["amount"]) == ("volume", "into fermenter", "5.25")
    assert at.selectbox[-1].value.endswith("Volume 5.25 gal (into fermenter)")   # newest entry preselected
    next(c for c in at.checkbox if c.label == "Yes, delete this entry").check().run()
    at.button(key="fix_delete").click().run()
    assert not at.exception
    with open(seeds / "batch_log.csv", newline="") as fh:
        assert all(r["entry_type"] != "volume" for r in csv.DictReader(fh))


def test_multiselects_hide_the_clear_all_button(seeds):
    at = _app().run()
    assert any('[aria-label="Clear all"]{display:none}' in m.value for m in at.markdown)


def test_dry_hop_entry_logs_several_hops_at_once(seeds):
    at = _app().run()
    at.switch_page("views/log.py").run()
    at.button_group(key="entry_type").set_value("Dry hop").run()
    at.multiselect(key="hops").set_value(["Citra", "Mosaic"]).run()
    at.number_input(key="hop_oz_Citra").set_value(2.0).run()
    at.number_input(key="hop_oz_Mosaic").set_value(1.0).run()
    assert any("Total 3 oz across 2 hops" in c.value for c in at.caption)
    at.button(key="save").click().run()
    assert not at.exception
    with open(seeds / "batch_log.csv", newline="") as fh:
        last = list(csv.DictReader(fh))[-2:]
    assert [(r["entry_type"], r["item"], r["amount"]) for r in last] == [("dry_hop", "Citra", "2"),
                                                                          ("dry_hop", "Mosaic", "1")]
    assert last[0]["log_time"] == last[1]["log_time"]


def test_guest_link_shows_only_the_rating_form_and_saves_a_guest_rating(seeds):
    at = _app()
    at.query_params["guest"] = "1"
    at.run()
    assert not at.exception
    assert at.title[0].value == "Rate a beer"
    assert not any(b.label == "Download QR (PNG) to print" for b in at.get("download_button"))
    at.text_input[0].set_value("Aunt Sue")
    at.radio[0].set_value("Yes")
    at.button[0].click().run()
    assert not at.exception
    with open(seeds / "tastings.csv", newline="") as fh:
        last = list(csv.DictReader(fh))[-1]
    assert (last["taster"], last["rater_type"], last["would_brew_again"]) == ("Aunt Sue", "guest", "true")
    assert any("Thanks, Aunt Sue" in m.value for m in at.success)


def test_rate_screen_for_the_brewer_shows_scores_and_qr(seeds):
    at = _app().run()
    at.switch_page("views/rate.py").run()
    assert not at.exception
    assert at.title[0].value == "Rate"
    assert at.text_input(key="rate_qr_url").value.endswith("/rate?guest=1")
    assert any("guest" in e.label for e in at.expander)
    beer = at.selectbox[0]
    beer.select_index(len(beer.options) - 1)        # still fermenting, not rated yet
    at.radio[0].set_value("No")
    at.button[0].click().run()                      # name defaults to the brewer
    assert not at.exception
    with open(seeds / "tastings.csv", newline="") as fh:
        last = list(csv.DictReader(fh))[-1]
    assert (last["taster"], last["rater_type"]) == ("Brandon", "brewer")


def test_packaged_batch_shows_its_plan_and_goes_on_tap_from_home(seeds):
    from datetime import date

    from brewday import logbook
    logbook.save_entry(logbook.NewEntry(14, date(2026, 12, 1), "package", item="keg", temp_f=40), seeds)
    at = _app().run()
    assert not at.exception
    assert any("CO₂ target" == m.label for m in at.metric)
    at.button(key="tap_14").click().run()
    assert not at.exception
    with open(seeds / "batches.csv", newline="") as fh:
        row = next(r for r in csv.DictReader(fh) if r["batch_id"] == "14")
    assert row["tapped_date"] == date.today().isoformat()
    assert any("On tap" in m.value for m in at.markdown)


def test_package_form_previews_the_carbonation_plan(seeds):
    at = _app().run()
    at.switch_page("views/log.py").run()
    at.button_group(key="entry_type").set_value("Package").run()
    at.button_group(key="package_into").set_value("can").run()
    assert not at.exception
    assert any("Set and forget" in m.value and "then can it cold" in m.value for m in at.markdown)


def test_log_screen_on_an_on_tap_batch(seeds):
    at = _app().run()
    at.switch_page("views/log.py").run()
    at.selectbox(key="batch").select_index(1).run()       # newest first: #13, on tap in the sample data
    assert not at.exception
    assert any("On tap since" in c.value for c in at.caption)


def test_home_summary_shows_the_brewery_and_totals(seeds):
    (seeds / "brewery.toml").write_text('[brewery]\nname = "The Brewdio"\n')
    at = _app().run()
    assert not at.exception
    assert at.title[0].value == "The Brewdio"
    m = {x.label: x.value for x in at.metric}
    assert (m["Beers brewed"], m["Beers rated"]) == ("14", "13") and m["Avg rating"].endswith("/5")
