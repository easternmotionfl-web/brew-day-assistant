import math
from pathlib import Path

import pytest

from brewday import calcs
from brewday.cli import main
from brewday.history import load_history
from brewday.plan import substitutes_line
from brewday.recipe import load_recipe
from brewday.recommend import hop_pairings
from brewday.reference import REFERENCE_DIR, aroma_similarity, load_hop_varieties, similar_hops

ROOT = Path(__file__).resolve().parents[1]
SEEDS = ROOT / "warehouse" / "seeds"


def test_garetz_storage_model():
    # Garetz's worked numbers: k = 0.00385 for 50% lost in 6 months; TF ~0.228 for a ~10°F home freezer.
    assert math.log(100 / 50) / 180 == pytest.approx(0.00385, abs=1e-5)
    assert calcs.hop_storage_temp_factor(68) == 1.0
    assert calcs.hop_storage_temp_factor(10) == pytest.approx(0.228, abs=0.005)
    # 6 months at 68°F, loose bag: exactly the retained share.
    assert calcs.alpha_after_storage(10.0, 40, 180) == pytest.approx(4.0)
    # Colder and oxygen-barrier packaging slow it down.
    room = calcs.alpha_after_storage(10.0, 40, 180, 72, "open")
    freezer = calcs.alpha_after_storage(10.0, 40, 180, 0, "barrier")
    assert room < 4.0 < freezer < 10.0
    with pytest.raises(ValueError):
        calcs.alpha_after_storage(10.0, 0, 30)


def test_merged_hop_table():
    hops = load_hop_varieties()
    assert len(hops) > 200
    hall = hops["Hallertau"]
    assert hall.is_curated and hall.spec_name == "Hallertauer Mittelfrüh"
    assert "Hallertauer Mittelfrüh" not in hops  # merged, not duplicated
    assert hops["Magnum"].alpha_retained_6mo_pct == 90 and hops["Cascade"].alpha_retained_6mo_pct == 40
    assert {h.country for h in hops.values()} >= {"United States", "Germany", "United Kingdom"}
    assert "USA" not in {h.country for h in hops.values()}
    # Curated substitutes override Wall Brew's (whose Saaz list says Centennial/Amarillo).
    assert hops["Saaz"].substitutes_source == "curated" and "Centennial" not in hops["Saaz"].substitutes
    spec_only = next(h for h in hops.values() if not h.is_curated and h.aroma_scores)
    assert spec_only.flavor_families == tuple(f for f in spec_only.flavor_families)  # derived, may be empty
    assert all(h.lineage and h.profile and h.usage_details for h in hops.values() if h.is_curated)


def test_curated_names_resolve():
    hops = load_hop_varieties()
    for h in hops.values():
        if h.is_curated:
            assert h.spec_name, f"{h.name} has no published specs"
            for name in h.substitutes + h.pairings:
                assert name in hops, f"{h.name}: {name}"


def test_aroma_similarity():
    hops = load_hop_varieties()
    assert aroma_similarity(hops["Citra"], hops["Citra"]) == pytest.approx(1.0)
    assert aroma_similarity(hops["Citra"], hops["Galaxy"]) > aroma_similarity(hops["Citra"], hops["Saaz"])
    picks = [v.name for v, _ in similar_hops("Citra", hops)[:5]]
    assert "Saaz" not in picks and "Citra" not in picks


def test_hop_pairings_match_dbt():
    # mart_hop_pairings on the sample data (default guest weight 0.25): Citra + Mosaic in 2 batches, 4.36.
    pairs = {(a, b): (sc, n) for a, b, sc, n in hop_pairings(load_history(SEEDS))}
    assert pairs[("Citra", "Mosaic")] == (4.36, 2)
    assert pairs[("Citra", "Magnum")] == (4.31, 3)


def test_license_files_shipped():
    lic = REFERENCE_DIR / "LICENSES"
    assert "Kasper" in (lic / "HopDatabase-MIT.txt").read_text()
    assert "Wall Brew" in (lic / "common-beer-data-MIT.txt").read_text()


def test_plan_substitutes_and_hop_command(capsys):
    line = substitutes_line(load_recipe(ROOT / "recipes" / "citra_pale_ale.toml"))
    assert line.startswith("Subs:    ") and "Citra -> Simcoe, Mosaic" in line
    main(["hop", "cascade", "--alpha", "6.5", "--months", "6", "--storage", "68", "--packaging", "open",
          "--history", str(SEEDS)])
    out = capsys.readouterr().out
    assert "Cascade" in out and "about 2.6% alpha" in out and "HopDatabase" in out and "Lineage:" in out
