from datetime import date
from pathlib import Path

from brewday.history import load_history
from brewday.recommend import favorite_families, hop_performance, recommend

SEEDS = Path(__file__).resolve().parents[1] / "warehouse" / "seeds"
TODAY = date(2026, 12, 11)


def test_history_loads_and_recalculates_efficiency():
    batches = load_history(SEEDS)
    assert len(batches) == 14
    assert all(55 < b.actual_efficiency_pct < 80 for b in batches)


def test_unrated_batches_are_ignored_in_rankings():
    batches = load_history(SEEDS)
    fams = favorite_families(batches)
    assert sum(n for _, _, n in fams) == sum(1 for b in batches if b.overall is not None)


def test_recommendations_cover_each_kind():
    recs = recommend(load_history(SEEDS), today=TODAY)
    kinds = {r.kind for r in recs}
    assert {"rebrew", "new_style", "ingredient", "process", "equipment"} <= kinds


def test_rebrews_are_one_per_style():
    recs = [r for r in recommend(load_history(SEEDS), today=TODAY) if r.kind == "rebrew"]
    assert len(recs) == len({r.reason.split("brewed ")[1] for r in recs})


def test_efficiency_drift_is_flagged():
    recs = recommend(load_history(SEEDS), today=TODAY)
    eq = next(r for r in recs if r.kind == "equipment")
    assert "under target" in eq.reason


def test_hop_performance_min_batches():
    assert all(n >= 2 for _, _, n in hop_performance(load_history(SEEDS)))


def test_empty_history():
    assert recommend([], today=TODAY)[0].kind == "start"
