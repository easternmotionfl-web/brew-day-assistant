from pathlib import Path

from brewday.cli import main

ROOT = Path(__file__).resolve().parents[1]


def test_plan_command(capsys):
    main(["plan", str(ROOT / "recipes" / "citra_pale_ale.toml")])
    assert "Mash in" in capsys.readouterr().out


def test_keg_command(capsys):
    main(["keg", "--og", "1.054", "--fg", "1.011", "--cost", "58"])
    out = capsys.readouterr().out
    assert "Pints (16 oz):    38" in out and "Cost per pint" in out


def test_recommend_command(capsys):
    main(["recommend", "--history", str(ROOT / "warehouse" / "seeds")])
    assert "Recommendations:" in capsys.readouterr().out


def test_recommend_defaults_to_sample_seeds(monkeypatch):
    from brewday.cli import DEFAULT_SEEDS, default_history_dir

    monkeypatch.delenv("BREWDAY_SEEDS", raising=False)
    assert default_history_dir() == DEFAULT_SEEDS


def test_recommend_reads_brewday_seeds(monkeypatch, tmp_path, capsys):
    import shutil

    from brewday.cli import default_history_dir

    for f in (ROOT / "warehouse" / "seeds").glob("*.csv"):
        shutil.copy(f, tmp_path / f.name)
    monkeypatch.setenv("BREWDAY_SEEDS", str(tmp_path))
    assert default_history_dir() == tmp_path
    main(["recommend"])
    assert "14 batches in history" in capsys.readouterr().out
