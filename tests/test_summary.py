"""Home screen summary: private brewery name and headline totals."""
import shutil
from pathlib import Path

from brewday.history import load_history
from brewday.ratings import round2
from brewday.summary import DEFAULT_NAME, brewery_summary

SEEDS = Path(__file__).resolve().parents[1] / "warehouse" / "seeds"


def test_sample_data_has_no_name_and_counts_rated_batches():
    batches = load_history(SEEDS)
    s = brewery_summary(batches, SEEDS)
    rated = [b.overall for b in batches if b.overall is not None]
    assert s.name == DEFAULT_NAME
    assert (s.beers_brewed, s.beers_rated) == (14, 13) and s.beers_rated == len(rated)
    assert s.average_rating == round2(sum(rated) / len(rated))


def test_brewery_name_comes_from_brewery_toml(tmp_path):
    for f in SEEDS.glob("*.csv"):
        shutil.copy(f, tmp_path / f.name)
    (tmp_path / "brewery.toml").write_text('[brewery]\nname = "The Brewdio"\n')
    assert brewery_summary(load_history(tmp_path), tmp_path).name == "The Brewdio"
