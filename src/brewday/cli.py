"""Command-line interface: `brewday plan | keg | recommend`."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from . import calcs
from .history import load_history
from .plan import render_plan
from .recipe import load_recipe
from .recommend import favorite_families, recommend
from .reference import (CREDITS, guides_for_style, load_hop_varieties, load_style_guides, load_style_links,
                        load_yeasts)

WAREHOUSE = Path(__file__).resolve().parents[2] / "warehouse"
DEFAULT_SEEDS = WAREHOUSE / "seeds"


def default_history_dir() -> Path:
    """Folder `recommend` reads by default.

    Uses the public sample data in warehouse/seeds unless BREWDAY_SEEDS names
    another folder (relative to warehouse/, or absolute), e.g. seeds_private.
    The same variable switches dbt's seed-paths, so both read the same data.
    """
    return WAREHOUSE / os.environ.get("BREWDAY_SEEDS", "seeds")


def cmd_plan(args: argparse.Namespace) -> None:
    guides = load_style_guides()
    print(render_plan(load_recipe(args.recipe), guides=guides))
    print("\n" + "\n".join(CREDITS[s] for s in _sources_in_use(guides)))


def cmd_keg(args: argparse.Namespace) -> None:
    print(f"ABV:              {calcs.abv(args.og, args.fg):.1f}%")
    print(f"Attenuation:      {calcs.apparent_attenuation(args.og, args.fg) * 100:.0f}%")
    print(f"Pints (16 oz):    {calcs.keg_pints(args.volume, args.loss)}")
    print(f"12 oz pours:      {calcs.keg_pints(args.volume, args.loss, 12)}")
    print(f"Carb PSI @ {args.temp:.0f}°F: {calcs.keg_psi(args.vols, args.temp)} for {args.vols} vols CO2")
    if args.cost:
        print(f"Cost per pint:    ${calcs.cost_per_pint(args.cost, args.volume)}")


def _style_tags(guides: dict, links: dict) -> dict[str, tuple[str, ...]]:
    return {style: e.tags for style in links for e in guides_for_style(style, guides, links)
            if e.source == "BJCP" and e.tags}


def _sources_in_use(guides: dict) -> list[str]:
    return sorted({src for src, _ in guides}, key=lambda s: {"BJCP": 1, "BA": 2}[s])


def cmd_about(args: argparse.Namespace) -> None:
    from . import __version__
    guides = load_style_guides()
    print(f"Brew Day Assistant {__version__}")
    print("Style data (educational reference; style guides describe classic examples, not rules):")
    for src in _sources_in_use(guides):
        print(f"  - {CREDITS[src]}")
    if "BJCP" not in _sources_in_use(guides):
        print("  - BJCP data not present. Fetch it locally with: python scripts/fetch_style_guides.py --bjcp")


def cmd_style(args: argparse.Namespace) -> None:
    guides, links = load_style_guides(), load_style_links()
    entries = guides_for_style(args.style, guides, links)
    if not entries:
        known = ", ".join(sorted(links))
        raise SystemExit(f"No style guide entry for {args.style!r}. Styles: {known}")
    for e in entries:
        print(e.label)
        for st, (lo, hi) in e.ranges.items():
            if lo is None and hi is None:
                print(f"  {st:<4} varies with base style")
            else:
                print(f"  {st:<4} {calcs.format_range(st, lo, hi)}{'%' if st == 'ABV' else ''}")
        if e.tags:
            print(f"  Tags: {', '.join(e.tags)}")
        if e.url:
            print(f"  More: {e.url}")
        print()
    for src in sorted({e.source for e in entries}, key=lambda s: {"BJCP": 1, "BA": 2}[s]):
        print(CREDITS[src])


def cmd_recommend(args: argparse.Namespace) -> None:
    batches = load_history(args.history or default_history_dir())
    print(f"{len(batches)} batches in history\n")
    print("Favorite style families:")
    for fam, score, n in favorite_families(batches):
        print(f"  {fam:<10} {score:.1f}/5  ({n} batch{'es' if n != 1 else ''})")
    print("\nRecommendations:")
    for i, r in enumerate(recommend(batches, hop_varieties=load_hop_varieties(), yeasts=load_yeasts(),
                                         style_tags=_style_tags(load_style_guides(), load_style_links())), 1):
        print(f"{i}. [{r.kind}] {r.title}\n   {r.reason}")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="brewday", description="Brew day assistant")
    sub = p.add_subparsers(dest="command", required=True)

    sp = sub.add_parser("plan", help="Step-by-step brew day plan for a recipe")
    sp.add_argument("recipe", help="Path to a recipe .toml file")
    sp.set_defaults(func=cmd_plan)

    sk = sub.add_parser("keg", help="Keg metrics: ABV, pints, carbonation PSI")
    sk.add_argument("--og", type=float, required=True)
    sk.add_argument("--fg", type=float, required=True)
    sk.add_argument("--volume", type=float, default=5.0, help="Gallons in the keg")
    sk.add_argument("--loss", type=float, default=0.25, help="Gallons lost to trub/dip tube")
    sk.add_argument("--vols", type=float, default=2.4, help="Target CO2 volumes")
    sk.add_argument("--temp", type=float, default=38, help="Keg temperature °F")
    sk.add_argument("--cost", type=float, help="Ingredient cost in dollars")
    sk.set_defaults(func=cmd_keg)

    sa = sub.add_parser("about", help="Version and data credits")
    sa.set_defaults(func=cmd_about)

    ss = sub.add_parser("style", help="Style guide ranges for a style (educational reference)")
    ss.add_argument("style", help='Style name as in styles.csv, e.g. "American Stout"')
    ss.set_defaults(func=cmd_style)

    sr = sub.add_parser("recommend", help="Recommendations from your batch history")
    sr.add_argument("--history", default=None, help="Folder with batch CSVs (default: $BREWDAY_SEEDS or warehouse/seeds)")
    sr.set_defaults(func=cmd_recommend)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
