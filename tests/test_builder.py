"""Recipe builder: reference tables, style briefs, drafts that hit the style, TOML round trip."""
import csv
from pathlib import Path

import pytest

from brewday.builder import (choose_grist, draft_recipe, hop_role, load_fermentables, load_style_grists, load_style_profiles,
                             measured_efficiency, recipe_to_toml, slugify, style_brief)
from brewday.history import load_history
from brewday.recipe import load_equipment, load_recipe
from brewday.reference import load_hop_varieties, load_styles, load_yeasts

ROOT = Path(__file__).resolve().parents[1]
SEEDS = ROOT / "warehouse" / "seeds"
Y, H, F = load_yeasts(), load_hop_varieties(), load_fermentables()
EQ = load_equipment({"profile": "clawhammer_biab_120v"})
ALL_STYLES = [s for styles in load_styles().values() for s in styles]


def draft(style, batches=(), **kw):
    brief = style_brief(style, Y, H, batches, F)
    return brief, draft_recipe(brief, name=style, batch_size_gal=5.0, equipment=EQ, efficiency=0.6,
                               fermentables=F, hops=H, yeasts=Y, **kw)


def test_every_style_has_a_grist_and_profile_that_add_up():
    grists, profiles = load_style_grists(), load_style_profiles()
    assert set(grists) == set(ALL_STYLES) == set(profiles)
    for style, rows in grists.items():
        assert sum(p for _, p in rows) == pytest.approx(100), style
        for name, pct in rows:
            assert name in F, (style, name)
            assert pct <= F[name].max_pct, (style, name)


def test_fermentables_cover_every_malt_in_the_batch_logs():
    for seeds in (SEEDS,):
        with open(seeds / "batch_fermentables.csv") as fh:
            names = {r["fermentable"] for r in csv.DictReader(fh)}
        assert names <= set(F), names - set(F)


@pytest.mark.parametrize("style", ["American Pale Ale", "Hazy IPA", "American Stout", "Czech Pilsner",
                                   "Hefeweizen", "Sweet Stout", "Witbier"])
def test_draft_hits_target_gravity_and_bitterness(style):
    brief, d = draft(style)
    r = d.recipe
    assert r.target_og == pytest.approx(brief.targets["OG"], abs=0.002)
    assert r.target_ibu == pytest.approx(brief.targets["IBU"], abs=3)
    assert r.style == style and r.fermentables and r.yeast.name


def test_draft_lands_in_the_style_color_range():
    brief, d = draft("American Stout")            # BJCP 30-40 when present locally, else BA 40+
    lo, hi = brief.guide.ranges["SRM"]
    assert (lo or 0) <= d.recipe.target_srm <= (hi or 99)


def test_draft_adjusts_color_malts_toward_the_target():
    from dataclasses import replace
    brief = style_brief("American Stout", Y, H, (), F)
    narrow = replace(brief.guide, ranges={**brief.guide.ranges, "SRM": (25.0, 30.0)})
    brief = replace(brief, guide=narrow, targets={**brief.targets, "SRM": 27.5})
    d = draft_recipe(brief, name="x", batch_size_gal=5.0, equipment=EQ, efficiency=0.6,
                     fermentables=F, hops=H, yeasts=Y)
    assert 25 <= d.recipe.target_srm <= 30
    assert d.recipe.target_og == pytest.approx(brief.targets["OG"], abs=0.002)   # gravity still on target
    assert any(n.startswith("Color:") for n in d.notes)


def test_hoppy_style_gets_whirlpool_and_dry_hop_from_the_profile():
    _, d = draft("Hazy IPA")
    uses = {h.use for h in d.recipe.hops}
    assert {"whirlpool", "dry_hop"} <= uses
    dry = sum(h.oz for h in d.recipe.hops if h.use == "dry_hop")
    assert dry == pytest.approx(load_style_profiles()["Hazy IPA"].dry_hop_oz_per_gal * 5.0, abs=0.5)


def test_your_choices_override_the_ranking():
    _, d = draft("American IPA", yeast="LalBrew Windsor", bittering_hops=["Magnum"], aroma_hops=["Simcoe"])
    assert d.recipe.yeast.name == "LalBrew Windsor"
    assert d.recipe.hops[0].name == "Magnum" and {h.name for h in d.recipe.hops[1:]} == {"Simcoe"}


def test_style_without_a_matched_yeast_falls_back_within_the_family():
    brief, d = draft("Belgian Dubbel")
    assert not brief.yeasts
    assert any("No yeast in your reference list" in n for n in d.notes)
    assert d.recipe.yeast.name in Y


def test_history_ranks_what_you_brewed_first():
    batches = load_history(SEEDS)
    b = next(b for b in batches if b.style == "Hazy IPA" and b.overall)
    brief = style_brief("Hazy IPA", Y, H, batches, F)
    assert brief.yeasts[0].name == b.yeast and brief.yeasts[0].tier == 1
    assert any(s.tier == 1 for s in brief.hops)


def test_measured_efficiency_averages_your_batches():
    batches = load_history(SEEDS)
    eff = measured_efficiency(batches)
    vals = [b.actual_efficiency_pct for b in batches if b.actual_efficiency_pct]
    assert eff == pytest.approx(sum(vals) / len(vals) / 100, abs=0.001)
    assert measured_efficiency([]) is None


def test_toml_round_trip_keeps_targets_and_equipment_overrides(tmp_path):
    _, d = draft("Sweet Stout")                      # has lactose (not mashed)
    r = d.recipe.with_whirlpool(temp_f=185)
    path = tmp_path / f"{slugify('Milk & Cookies \"Stout\"')}.toml"
    path.write_text(recipe_to_toml(r, "clawhammer_biab_120v", {"kettle_loss_gal": 0.4}))
    r2 = load_recipe(path)
    assert path.name == "milk_cookies_stout.toml"
    assert r2.target_og == pytest.approx(r.target_og) and r2.target_ibu == pytest.approx(r.target_ibu)
    assert r2.equipment.kettle_loss_gal == 0.4 and r2.whirlpool_temp_f == 185
    assert any(not f.mashed for f in r2.fermentables)


def test_several_bittering_hops_share_the_bitterness():
    from brewday import calcs
    brief, d = draft("West Coast IPA", bittering_hops=["Magnum", "Columbus"], aroma_hops=["Simcoe"])
    r = d.recipe
    bitter = [h for h in r.hops if h.use == "boil" and h.minutes == 60]
    assert [h.name for h in bitter] == ["Magnum", "Columbus"]
    ibus = [calcs.ibu_tinseth(h.alpha_pct, h.oz, h.minutes, r.batch_size_gal, r.target_og) for h in bitter]
    assert ibus[0] == pytest.approx(ibus[1], abs=1.5)
    assert r.target_ibu == pytest.approx(brief.targets["IBU"], abs=3)
    assert "split evenly" in " ".join(d.notes)


def test_toml_round_trip_keeps_category_and_source(tmp_path):
    r = load_recipe(ROOT / "recipes" / "clones" / "russian_river_pliny_the_elder_clone.toml")
    path = tmp_path / "copy.toml"
    path.write_text(recipe_to_toml(r, "clawhammer_biab_120v"))
    r2 = load_recipe(path)
    assert (r2.category, r2.source, r2.source_url) == (r.category, r.source, r.source_url)
    assert r2.target_og == pytest.approx(r.target_og)


def test_picked_malts_keep_style_shares_and_hit_the_gravity():
    brief = style_brief("American Pale Ale", Y, H, (), F)
    picks = [n for n, _ in brief.grist] + ["Flaked Oats", "Honey Malt"]
    _, d = draft("American Pale Ale", fermentable_names=picks)
    names = [f.name for f in d.recipe.fermentables]
    assert names[:len(brief.grist)] == [n for n, _ in brief.grist] and {"Flaked Oats", "Honey Malt"} <= set(names)
    assert d.recipe.target_og == pytest.approx(brief.targets["OG"], abs=0.002)
    assert any("added Flaked Oats (~10%), Honey Malt (~5%)" in n for n in d.notes)


def test_choose_grist_adds_a_base_malt_and_splits_bases():
    grist, note = choose_grist([("2-Row Pale Malt", 88), ("Crystal 40", 7)], ["Crystal 40"], F)
    assert grist[0][0] == "2-Row Pale Malt" and sum(p for _, p in grist) == pytest.approx(100)
    assert "no base malt" in note
    grist, _ = choose_grist([("2-Row Pale Malt", 88), ("Crystal 40", 7)],
                            ["2-Row Pale Malt", "Maris Otter", "Crystal 40"], F)
    pct = dict(grist)
    assert pct["Crystal 40"] == 7 and pct["2-Row Pale Malt"] == pytest.approx(pct["Maris Otter"])
    assert sum(pct.values()) == pytest.approx(100)


def test_added_malts_respect_their_max_share():
    grist, _ = choose_grist([], ["2-Row Pale Malt", "Black Patent Malt", "Flaked Barley"], F)
    pct = dict(grist)
    assert pct["Black Patent Malt"] == 3 and pct["Flaked Barley"] == 10


def test_hop_role_reads_the_brewing_tradition():
    assert hop_role(H["Columbus"]) == "Bittering"
    assert hop_role(H["Cascade"]) == "Flavor / aroma"
    assert hop_role(H["Citra"]) == "Both"
    assert hop_role(None) == ""
