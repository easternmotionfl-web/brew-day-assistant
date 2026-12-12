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
