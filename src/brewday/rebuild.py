"""Rebuild the DuckDB warehouse (dbt build) from the app, without risking your CSVs.

dbt writes each seed's generated SQL to target/run/<project>/<seed folder>/<seed>.csv. When the seed
folder is given as an absolute path, that "relative" path joins to the seed file itself, and dbt
overwrites your CSVs with SQL. So the seed folder is always passed relative to warehouse/ (how
`make build` does it), a folder outside warehouse/ is refused, and the CSVs are snapshotted first and
put back if anything touched them.
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .cli import WAREHOUSE


@dataclass
class RebuildResult:
    ok: bool
    message: str
    restored: list[str]


def seed_folder_arg(seed_dir: str | Path, warehouse: Path = WAREHOUSE) -> str:
    """The seed folder relative to warehouse/ (what dbt's seed-paths expects). ValueError if outside it."""
    seeds, wh = Path(seed_dir).resolve(), warehouse.resolve()
    try:
        rel = seeds.relative_to(wh)
    except ValueError:
        raise ValueError(f"{seeds} isn't inside {wh}; rebuild with make build instead.") from None
    if rel == Path("."):
        raise ValueError("Pick a seed folder inside warehouse/, not warehouse/ itself.")
    return rel.as_posix()


def rebuild(seed_dir: str | Path, warehouse: Path = WAREHOUSE, run=subprocess.run) -> RebuildResult:
    """dbt build --full-refresh on `seed_dir`, with the CSVs protected (see the module docstring)."""
    try:
        rel = seed_folder_arg(seed_dir, warehouse)
    except ValueError as e:
        return RebuildResult(False, str(e), [])
    seeds = Path(seed_dir)
    snapshot = {p: p.read_bytes() for p in seeds.glob("*.csv")}
    env = dict(os.environ, BREWDAY_SEEDS=rel)
    bjcp = env.get("BREWDAY_BJCP_SEEDS")
    if bjcp and Path(bjcp).is_absolute():
        try:
            env["BREWDAY_BJCP_SEEDS"] = seed_folder_arg(bjcp, warehouse)
        except ValueError:
            env.pop("BREWDAY_BJCP_SEEDS")
    env.setdefault("BREWDAY_DB", "brewday_private.duckdb" if seeds.name == "seeds_private" else "brewday.duckdb")
    proc = run(["dbt", "build", "--profiles-dir", ".", "--full-refresh"], cwd=warehouse, env=env,
               capture_output=True, text=True)
    restored = []
    for path, data in snapshot.items():
        if not path.exists() or path.read_bytes() != data:
            path.write_bytes(data)
            restored.append(path.name)
    out = re.sub(r"\x1b\[[0-9;]*m", "", proc.stdout or "")      # dbt's terminal colors
    done = [ln for ln in out.splitlines() if "Done." in ln]
    msg = done[-1].strip() if done else (out or proc.stderr or "")[-2000:]
    if restored:
        msg += f"\nPut back {', '.join(restored)}: the build changed them."
    return RebuildResult(proc.returncode == 0 and not restored, msg, restored)
