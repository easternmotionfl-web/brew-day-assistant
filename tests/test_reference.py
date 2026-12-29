import csv
import shutil
from datetime import date
from pathlib import Path

import pytest

from brewday import calcs
from brewday.history import load_history
from brewday.recommend import recommend, yeast_performance
from brewday.reference import load_hop_varieties, load_yeasts, similar_hops

ROOT = Path(__file__).resolve().parents[1]
SEEDS = ROOT / "warehouse" / "seeds"
TODAY = date(2026, 12, 11)


def test_reference_tables_load():
    yeasts, hops = load_yeasts(), load_hop_varieties()
    assert yeasts["LalBrew Windsor"].attenuation_low_pct == 65
    assert hops["Citra"].alpha_typical_pct == 13.0
    assert all(y.attenuation_low_pct <= y.attenuation_high_pct for y in yeasts.values())
    assert all(h.alpha_low_pct <= h.alpha_high_pct for h in hops.values() if None not in (h.alpha_low_pct, h.alpha_high_pct))
    assert len(hops) > 200 and sum(h.is_curated for h in hops.values()) == 19


def test_every_sample_yeast_and_hop_has_reference_specs():
    yeasts, hops = load_yeasts(), load_hop_varieties()
    for b in load_history(SEEDS):
        assert b.yeast in yeasts, b.yeast
        assert all(h in hops for h in b.hops), b.hops


@pytest.mark.parametrize("actual,expected", [(64.9, "below"), (65, "within"), (72, "within"), (72.1, "above")])
def test_attenuation_status(actual, expected):
    assert calcs.attenuation_status(actual, 65, 72) == expected


def test_attenuation_status_unknown():
    assert calcs.attenuation_status(70, None, None) is None


def test_matches_dbt_estimated_ibu_and_attenuation():
    # Values from fct_batches after `make build` on the sample data: Python and dbt must agree.
    batches = {b.batch_id: b for b in load_history(SEEDS)}
    assert batches[1].estimated_ibu == pytest.approx(31.0)
    assert batches[13].estimated_ibu == pytest.approx(48.9)
    us05 = [b for b in batches.values() if b.yeast == "SafAle US-05"]
    assert sum(b.attenuation_status == "below" for b in us05) == 4


def test_blank_alpha_falls_back_to_typical(tmp_path):
    for f in SEEDS.glob("*.csv"):
        shutil.copy(f, tmp_path / f.name)
    path = tmp_path / "batch_hops.csv"
    rows = list(csv.DictReader(open(path)))
    for r in rows:
        r["alpha_pct"] = ""
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    hops = load_hop_varieties()
    for b in load_history(tmp_path):
        for h in b.hop_additions:
            assert h.alpha_is_estimated
            assert h.alpha_pct == hops[h.hop].alpha_typical_pct


def test_similar_hops_share_flavors_and_skip_used():
    hops = load_hop_varieties()
    picks = similar_hops("Citra", hops, exclude={"Mosaic"})
    names = [v.name for v, _ in picks]
    assert "Citra" not in names and "Mosaic" not in names
    assert picks[0][1]  # shares at least one flavor family
    assert similar_hops("Not A Hop", hops) == []


def test_yeast_and_hop_recommendations():
    batches = load_history(SEEDS)
    recs = recommend(batches, today=TODAY, hop_varieties=load_hop_varieties())
    titles = [r.title for r in recs]
    assert "Help SafAle US-05 finish drier" in titles
    assert any(t.startswith("Try ") and " next to " in t for t in titles)
    assert yeast_performance(batches)[0][2] >= 2


def test_style_vocabulary_covers_everything():
    from brewday.reference import load_styles

    styles = {s for group in load_styles().values() for s in group}
    assert len(styles) == sum(len(g) for g in load_styles().values())  # each style in one family
    for y in load_yeasts().values():
        assert y.recommended_styles and set(y.recommended_styles) <= styles, y.name
    for h in load_hop_varieties().values():
        assert set(h.recommended_styles) <= styles, h.name
        assert h.recommended_styles or not h.is_curated, h.name
    for spec in list(load_yeasts().values()) + list(load_hop_varieties().values()):
        assert set(spec.also_try_styles) <= styles, spec.name
    assert {b.style for b in load_history(SEEDS)} <= styles


def test_style_pairings_traditional_lists():
    from brewday.reference import style_pairings

    ys, hs = style_pairings("American Stout", load_yeasts(), load_hop_varieties())
    assert "SafAle US-05" in ys and "Columbus" in hs
    assert "WLP300 Hefeweizen" not in ys


def test_proven_off_list_pairings_come_from_history():
    # Sample data: East Kent Goldings isn't a listed American Porter hop, but Black Creek Porter used it
    # (4.45: brewer and guest scores blended at the default guest weight).
    from brewday.reference import pairings_for_style, style_pairings

    batches = load_history(SEEDS)
    pairs = {p.ingredient: p for p in pairings_for_style("American Porter", load_yeasts(), load_hop_varieties(), batches)}
    ekg = pairs["East Kent Goldings"]
    assert (ekg.fit_source, ekg.tier, ekg.avg_in_style) == ("proven_off_list", 1, 4.45)
    assert pairs["SafAle US-05"].fit_source == "traditional_and_proven"
    assert pairs["Chinook"].fit_source == "traditional"
    assert style_pairings("American Porter", load_yeasts(), load_hop_varieties(), batches)[1][0] == "East Kent Goldings"


def test_off_list_tiers_explore_and_skip():
    from brewday.reference import suggestion_tier

    assert suggestion_tier(False, True, 4.0) == 1
    assert suggestion_tier(True, True, 3.0) == 2      # still a traditional pairing
    assert suggestion_tier(False, True, 3.95) == 3    # off-list, middling: worth exploring
    assert suggestion_tier(False, True, None) == 3    # brewed, not rated yet
    assert suggestion_tier(False, True, 3.4) == 4     # off-list and it didn't work
    assert suggestion_tier(False, False, None) == 3   # experimental idea


def test_experimental_also_try_styles(tmp_path):
    from brewday.reference import pairings_for_style

    for f in (ROOT / "warehouse" / "seeds_reference").glob("*.csv"):
        shutil.copy(f, tmp_path / f.name)
    path = tmp_path / "yeasts.csv"
    rows = list(csv.DictReader(open(path)))
    for r in rows:
        if r["yeast"] == "LalBrew Windsor":
            r["also_try_styles"] = "Imperial Stout"
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=rows[0].keys(), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    pairs = {p.ingredient: p for p in pairings_for_style("Imperial Stout", load_yeasts(tmp_path), load_hop_varieties(tmp_path))}
    assert (pairs["LalBrew Windsor"].fit_source, pairs["LalBrew Windsor"].tier) == ("experimental", 3)
    assert pairs["LalBrew Nottingham"].tier == 2


def test_score_thresholds_match_dbt_vars():
    import re

    from brewday.reference import PROVEN_MIN_SCORE, SKIP_BELOW_SCORE

    cfg = (ROOT / "warehouse" / "dbt_project.yml").read_text()
    assert float(re.search(r"proven_min_score:\s*([\d.]+)", cfg).group(1)) == PROVEN_MIN_SCORE
    assert float(re.search(r"skip_below_score:\s*([\d.]+)", cfg).group(1)) == SKIP_BELOW_SCORE


def test_new_style_recs_name_fitting_ingredients():
    recs = recommend(load_history(SEEDS), today=TODAY,
                     hop_varieties=load_hop_varieties(), yeasts=load_yeasts())
    new = [r for r in recs if r.kind == "new_style"]
    assert new and all(" Fits: " in r.reason for r in new)


def test_fermenting_batch_loads_with_blank_gravities(tmp_path):
    """A batch still in the fermenter has no FG (and maybe no OG or volume) yet; nothing should crash."""
    for f in SEEDS.glob("*.csv"):
        shutil.copy(f, tmp_path / f.name)
    path = tmp_path / "batches.csv"
    rows = list(csv.DictReader(open(path)))
    last = rows[-1]
    for col in ("actual_og", "actual_fg", "volume_into_fermenter_gal", "volume_packaged_gal",
                "keg_date", "ingredient_cost_usd"):
        last[col] = ""
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    batches = load_history(tmp_path)
    b = next(x for x in batches if x.batch_id == int(last["batch_id"]))
    assert b.is_fermenting
    assert b.abv is None and b.attenuation_pct is None and b.attenuation_status is None
    assert b.actual_efficiency_pct is None and b.estimated_ibu is None
    assert b.style_values()["ABV"] is None
    assert recommend(batches, today=TODAY) is not None


def test_lalbrew_new_england_in_reference():
    spec = load_yeasts()["LalBrew New England"]
    assert (spec.attenuation_low_pct, spec.attenuation_high_pct) == (78, 83)
    assert (spec.temp_low_f, spec.temp_high_f) == (64, 77)
