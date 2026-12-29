"""Brewer and guest ratings: saving, the one-rating-per-person rule, and the weighted score."""
import csv
import shutil
from pathlib import Path

import pytest

from brewday.history import load_history
from brewday.ratings import (Rating, blend, ensure_tastings_file, guest_weight, round2, save_rating,
                             validate_rating)

SEEDS = Path(__file__).resolve().parents[1] / "warehouse" / "seeds"


@pytest.fixture
def seeds(tmp_path):
    for f in SEEDS.glob("*.csv"):
        shutil.copy(f, tmp_path / f.name)
    return tmp_path


def rate(name="Kim", rater="guest", overall=4.5, again=True, batch=13, **kw):
    scores = {"aroma": 4.0, "flavor": 4.5, "mouthfeel": 4.0, "overall": overall, **kw}
    return Rating(batch, name, rater, scores["aroma"], scores["flavor"], scores["mouthfeel"], scores["overall"],
                  again, "Loved it")


def test_blend_weights_guests_and_falls_back_to_one_side():
    assert blend([4.0], [5.0], 0.25) == pytest.approx(4.25)
    assert blend([4.0], [5.0], 0.0) == 4.0 and blend([4.0], [5.0], 1.0) == 5.0
    assert blend([4.0], [], 0.25) == 4.0 and blend([], [3.0, 5.0], 0.25) == 4.0
    assert blend([], [], 0.25) is None


@pytest.mark.parametrize("value, expected", [(None, 0.25), ("0.5", 0.5), ("2", 1.0), ("-1", 0.0), ("lots", 0.25)])
def test_guest_weight_from_the_environment(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("BREWDAY_GUEST_WEIGHT", raising=False)
    else:
        monkeypatch.setenv("BREWDAY_GUEST_WEIGHT", value)
    assert guest_weight() == expected


def test_round2_matches_duckdb_half_up():
    assert round2(3.125) == 3.13 and round2(4.444) == 4.44 and round2(2.0) == 2.0


def test_guest_rating_saves_and_moves_the_score(seeds, monkeypatch):
    monkeypatch.setenv("BREWDAY_GUEST_WEIGHT", "0.5")
    before = next(b for b in load_history(seeds) if b.batch_id == 13)
    row = save_rating(rate(overall=5.0), seeds)
    assert (row["taster"], row["rater_type"], row["overall"], row["would_brew_again"]) == ("Kim", "guest", "5", "true")
    after = next(b for b in load_history(seeds) if b.batch_id == 13)
    assert after.guest_count == before.guest_count + 1
    assert after.overall == round2(0.5 * after.brewer_overall + 0.5 * after.guest_overall)
    assert after.brewer_overall == before.brewer_overall


def test_one_rating_per_person_per_beer(seeds):
    save_rating(rate("Kim"), seeds)
    with pytest.raises(ValueError, match="already rated"):
        save_rating(rate(" kim "), seeds)
    save_rating(rate("Kim", batch=12), seeds)     # a different beer is fine


@pytest.mark.parametrize("rating, message", [
    (rate(name="  "), "Enter your name"),
    (rate(overall=6), "Overall must be 1 to 5"),
    (rate(overall=None), "Rate the overall"),
    (rate(again=None), "drink it again"),
    (rate(rater="customer"), "Rater must be"),
    (rate(batch=999), "No batch #999"),
])
def test_rating_validation(seeds, rating, message):
    assert any(message in e for e in validate_rating(rating, seeds))


def test_brew_again_is_the_brewers_call(seeds):
    save_rating(rate("Kim", again=True, batch=1), seeds)       # batch 1: the brewer said no
    b = next(b for b in load_history(seeds) if b.batch_id == 1)
    assert b.brew_again is False


def test_older_tastings_file_gets_rater_type(tmp_path):
    (tmp_path / "tastings.csv").write_text(
        "tasting_id,batch_id,taster,aroma,flavor,mouthfeel,overall,would_brew_again,notes\n"
        "1,1,Brandon,5,5,4.5,5,true,Great\n")
    ensure_tastings_file(tmp_path)
    with open(tmp_path / "tastings.csv", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert rows[0]["rater_type"] == "brewer" and rows[0]["notes"] == "Great"
