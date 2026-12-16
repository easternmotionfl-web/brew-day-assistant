"""Smoke test of the Streamlit log-entry app (skipped without the `app` extra)."""
import csv
import shutil
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")

ROOT = Path(__file__).resolve().parents[1]
APP = str(ROOT / "app" / "streamlit_app.py")


def _app(monkeypatch, seeds):
    monkeypatch.setenv("BREWDAY_SEEDS", str(seeds))
    return st_testing.AppTest.from_file(APP, default_timeout=30)


def test_app_saves_a_gravity_reading(monkeypatch, tmp_path):
    for f in (ROOT / "warehouse" / "seeds").glob("*.csv"):
        shutil.copy(f, tmp_path / f.name)
    at = _app(monkeypatch, tmp_path).run()
    assert not at.exception
    assert at.selectbox(key="batch").value.startswith("#14 ")
    at.number_input(key="gravity").set_value(1.015)
    at.text_area(key="notes").input("From the app test")
    at.button(key="save").click().run()
    assert not at.exception
    with open(tmp_path / "batch_log.csv", newline="") as fh:
        last = list(csv.DictReader(fh))[-1]
    assert (last["batch_id"], last["entry_type"], last["gravity"], last["notes"]) == \
        ("14", "gravity", "1.015", "From the app test")
    assert "Logged" in at.success[0].value


def test_sample_data_is_read_only(monkeypatch):
    monkeypatch.delenv("BREWDAY_SEEDS", raising=False)
    before = (ROOT / "warehouse" / "seeds" / "batch_log.csv").read_text()
    at = st_testing.AppTest.from_file(APP, default_timeout=30).run()
    assert "Demo mode" in at.info[0].value
    at.button(key="save").click().run()
    assert not at.exception
    assert (ROOT / "warehouse" / "seeds" / "batch_log.csv").read_text() == before
