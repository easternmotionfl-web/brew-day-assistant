"""Rebuilding the warehouse from the app never touches the seed CSVs."""
import shutil
import subprocess
from pathlib import Path

import pytest

from brewday.rebuild import rebuild, seed_folder_arg

SEEDS = Path(__file__).resolve().parents[1] / "warehouse" / "seeds"


@pytest.fixture
def warehouse(tmp_path):
    wh = tmp_path / "warehouse"
    (wh / "seeds_private").mkdir(parents=True)
    for f in SEEDS.glob("*.csv"):
        shutil.copy(f, wh / "seeds_private" / f.name)
    return wh


def fake_dbt(clobber=False, code=0):
    calls = []

    def run(cmd, cwd, env, **kw):
        calls.append(env)
        if clobber:    # what dbt did with an absolute seed path: SQL written over the CSV
            (Path(cwd) / env["BREWDAY_SEEDS"] / "batch_hops.csv").write_text('create table "x" (...)')
        return subprocess.CompletedProcess(cmd, code, stdout="12:00  Done. PASS=130 WARN=0 ERROR=0", stderr="")
    return run, calls


def test_seed_folder_is_passed_relative_to_the_warehouse(warehouse):
    run, calls = fake_dbt()
    result = rebuild(warehouse / "seeds_private", warehouse, run=run)
    assert result.ok and "PASS=130" in result.message
    assert calls[0]["BREWDAY_SEEDS"] == "seeds_private"


def test_clobbered_csvs_are_put_back(warehouse):
    before = (warehouse / "seeds_private" / "batch_hops.csv").read_text()
    run, _ = fake_dbt(clobber=True)
    result = rebuild(warehouse / "seeds_private", warehouse, run=run)
    assert not result.ok and result.restored == ["batch_hops.csv"]
    assert (warehouse / "seeds_private" / "batch_hops.csv").read_text() == before


def test_folders_outside_the_warehouse_are_refused(tmp_path, warehouse):
    run, calls = fake_dbt()
    result = rebuild(tmp_path, warehouse, run=run)
    assert not result.ok and "isn't inside" in result.message and not calls
    with pytest.raises(ValueError):
        seed_folder_arg(warehouse, warehouse)


def test_absolute_bjcp_folder_is_made_relative(warehouse, monkeypatch):
    (warehouse / "seeds_bjcp").mkdir()
    monkeypatch.setenv("BREWDAY_BJCP_SEEDS", str(warehouse / "seeds_bjcp"))
    run, calls = fake_dbt()
    rebuild(warehouse / "seeds_private", warehouse, run=run)
    assert calls[0]["BREWDAY_BJCP_SEEDS"] == "seeds_bjcp"
