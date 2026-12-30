"""Shared bits for the app's screens: where the data lives, whether we may write, small helpers."""

from __future__ import annotations

import os
import tomllib
from datetime import date
from pathlib import Path

from brewday.cli import DEFAULT_SEEDS, default_history_dir

ROOT = Path(__file__).resolve().parents[1]


def data_dir() -> tuple[Path, bool]:
    """(seed folder, may we write to it). Sample data is a read-only demo unless BREWDAY_APP_WRITE=1.

    Read on every run (not at import) so the folder follows BREWDAY_SEEDS.
    """
    seeds = default_history_dir()
    writable = seeds.resolve() != DEFAULT_SEEDS.resolve() or os.environ.get("BREWDAY_APP_WRITE") == "1"
    return seeds, writable

EQUIPMENT_DIR = ROOT / "equipment"


def private_recipe_dir() -> Path:
    """Your own recipes (git-ignored). BREWDAY_RECIPES_DIR overrides it (used by the tests)."""
    return Path(os.environ.get("BREWDAY_RECIPES_DIR", ROOT / "recipes_private"))


def recipe_dirs() -> list[Path]:
    """Sample recipes ship in recipes/; your own go in recipes_private/."""
    return [ROOT / "recipes", private_recipe_dir()]

STAGE_LABELS = {"fermenting": "Fermenting", "fg logged": "FG logged, confirm it",
                "ready to keg": "Ready to keg", "conditioning": "Conditioning",
                "ready to tap": "Ready to tap", "on tap": "On tap"}
PACKAGED_STAGES = ("conditioning", "ready to tap", "on tap")


def carb_plan_for(b):
    """The style's carbonation and serving plan for a packaged batch (brewday.kegging)."""
    from brewday.kegging import carb_plan
    return carb_plan(b.style, b.keg_date, b.package_type or "keg", b.fridge_temp_f,
                     b.volume_packaged_gal or b.volume_into_fermenter_gal)


def status_line(b) -> str:
    """Where the batch stands: fermentation from the log, then conditioning and serving dates."""
    days = [d for d in b.timeline() if d.gravity is not None]
    stage = b.stage
    pkg = b.package_type or "keg"
    if stage == "conditioning":
        return (f"In the {pkg} since {b.keg_date:%m/%d}, conditioning. Ready about {b.ready_date:%a %m/%d}; "
                f"best by {b.drink_by_date:%m/%d}.")
    if stage == "ready to tap":
        tail = f" since {b.ready_date:%m/%d}" if b.ready_date else ""
        return f"Carbonated and ready to serve{tail}. Log On tap when it's out for sharing."
    if stage == "on tap":
        when = f"On tap since {b.tapped_date:%m/%d}"
        if b.drink_by_date and b.drink_by_date < date.today():
            return when + f"; past its best-by date ({b.drink_by_date:%m/%d}), drink up."
        return when + (f"; best by {b.drink_by_date:%m/%d}." if b.drink_by_date else ".")
    if not days:
        return "No gravity readings yet."
    last = days[-1]
    att = f", {last.attenuation_so_far_pct:.0f}% attenuated" if last.attenuation_so_far_pct is not None else ""
    if last.is_stable:
        return f"Stable at {last.gravity:.3f}{att}: ready to keg."
    if b.actual_fg is not None:
        return (f"FG {b.actual_fg:.3f} logged {last.log_date:%m/%d}{att}. "
                "One more matching reading confirms it.")
    return f"Latest {last.gravity:.3f} on {last.log_date:%m/%d}{att}. Package once two readings match."


def recipe_files() -> dict[str, Path]:
    """Recipe label -> TOML path: your own recipes (recipes_private/) first, then clones, then samples.

    Public recipes live in recipes/ and its subfolders (recipes/clones/ for famous-beer clones).
    """
    groups: dict[str, dict[str, Path]] = {"own": {}, "clone": {}, "sample": {}}
    private = private_recipe_dir()
    for d in reversed(recipe_dirs()):
        if not d.exists():
            continue
        for p in sorted(d.glob("*.toml") if d == private else d.rglob("*.toml")):
            try:
                with open(p, "rb") as fh:
                    r = tomllib.load(fh)["recipe"]
                name, category = r["name"], r.get("category", "")
            except (OSError, KeyError, tomllib.TOMLDecodeError):
                name, category = p.stem.replace("_", " "), ""
            if d == private:
                groups["own"][name] = p
            elif category.lower() == "clone":
                groups["clone"][f"{name} (clone)"] = p
            else:
                groups["sample"][f"{name} (sample)"] = p
    return {**groups["own"], **groups["clone"], **groups["sample"]}


def start_batch_panel(recipe, key: str) -> None:
    """'Log this as a new batch' panel: brew date + Start batch, on Brew day and Recipes."""
    from datetime import date

    import streamlit as st

    from brewday import logbook
    from brewday.reference import load_styles

    seeds, writable = data_dir()
    with st.expander("Start a batch from this recipe"):
        st.caption("Adds the batch to your log with this recipe's grain bill, hops and targets. Then log "
                   "volumes, OG and readings on the Log entry screen.")
        brew_date = st.date_input("Brew date", value=date.today(), key=f"{key}_date")
        if st.button("Start batch", type="primary", width="stretch", key=f"{key}_start",
                     disabled=not recipe.fermentables):
            if not writable:
                st.info("Demo mode on sample data: batches aren't saved.")
                return
            family = next((fam for fam, styles in load_styles().items() if recipe.style in styles), "Other")
            try:
                result = logbook.start_batch(recipe, seeds, brew_date, family)
            except ValueError as err:
                st.warning(str(err))
                return
            st.session_state["preselect_batch"] = int(result.row["batch_id"])
            st.session_state["flash"] = "  \n".join(result.changes)
            st.switch_page("views/log.py")
