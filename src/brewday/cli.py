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
    print("Hop data:")
    print(f"  - {HOP_CREDITS}")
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


HOP_CREDITS = (
    "Hop specs: HopDatabase (c) 2024 Kasper Andreas Rømer Grøntved, MIT License, compiled from growers' published "
    "data; substitutes in part from common-beer-data (c) 2022-2026 Wall Brew Co., MIT License; storage and lineage "
    "for USDA cultivars from USDA-ARS hop cultivar descriptions."
)


def _rng(lo, hi, unit="") -> str:
    if lo is None and hi is None:
        return "n/a"
    return f"{lo:g}-{hi:g}{unit}" if lo is not None and hi is not None else f"{(lo if lo is not None else hi):g}{unit}"


def cmd_hop(args: argparse.Namespace) -> None:
    from .recommend import hop_pairings
    from .reference import aroma_similarity, similar_hops

    varieties = load_hop_varieties()
    v = varieties.get(args.hop) or next((x for k, x in varieties.items() if k.lower() == args.hop.lower()), None)
    if v is None:
        close = [k for k in varieties if args.hop.lower()[:4] in k.lower()]
        raise SystemExit(f"No hop named {args.hop!r}." + (f" Did you mean: {', '.join(close[:6])}?" if close else ""))
    usage = v.purpose or (f"{v.chem_purpose} (by chemistry)" if v.chem_purpose else "n/a")
    print(f"{v.name}" + (f"  ({v.country})" if v.country else ""))
    print(f"  Usage:       {usage}")
    print(f"  Alpha:       {_rng(v.alpha_low_pct, v.alpha_high_pct, '%')} typical"
          + (f", {_rng(*v.published_alpha, '%')} published" if v.published_alpha != (v.alpha_low_pct, v.alpha_high_pct)
             and v.published_alpha[0] is not None else ""))
    print(f"  Beta:        {_rng(*v.beta, '%')}   Cohumulone: {_rng(*v.cohumulone, '%')}   Oil: {_rng(*v.oil_ml, ' ml/100g')}")
    if v.profile:
        print(f"  Profile:     {v.profile}")
    aroma = ", ".join(v.aroma_tags) or v.aroma_notes
    if aroma:
        print(f"  Aroma:       {aroma}")
    if v.aroma_scores:
        top = sorted(v.aroma_scores, key=lambda x: -x[1])[:4]
        print("  Aroma scores: " + ", ".join(f"{a.replace('_', ' ')} {s:g}" for a, s in top if s > 0) + " (0-5)")
    if v.usage_details:
        print(f"  Usage notes: {v.usage_details}")
    if v.lineage:
        print(f"  Lineage:     {v.lineage}")
    if v.recommended_styles:
        print(f"  Styles:      {', '.join(v.recommended_styles)}")
    if v.substitutes:
        print(f"  Substitutes: {', '.join(v.substitutes)} ({v.substitutes_source})")
    similar = [(x, aroma_similarity(v, x)) for x, _ in similar_hops(v.name, varieties)[:3]]
    if similar:
        print("  Similar:     " + ", ".join(x.name for x, _ in similar) + " (by aroma)")
    if v.pairings:
        print(f"  Pairs with:  {', '.join(v.pairings)}")
    batches = load_history(args.history or default_history_dir())
    mine = [(a if b == v.name else b, sc, n) for a, b, sc, n in hop_pairings(batches) if v.name in (a, b)]
    if mine:
        print("  Your pairs:  " + ", ".join(f"{o} ({sc:.1f} avg, {n} batch{'es' if n != 1 else ''})" if sc is not None
                                          else f"{o} ({n} unrated)" for o, sc, n in mine[:4]))
    if v.storage_note:
        print(f"  Storage:     {v.storage_note}")
    if args.alpha is not None and args.months is not None:
        temp = calcs.STORAGE_TEMPS_F.get(args.storage, None)
        temp = float(args.storage) if temp is None else temp
        retained = v.alpha_retained_6mo_pct or calcs.DEFAULT_RETAINED_6MO_PCT
        now = calcs.alpha_after_storage(args.alpha, retained, args.months * 30.4, temp, args.packaging)
        basis = (f"{retained:g}% kept after 6 months at room temperature (USDA)" if v.alpha_retained_6mo_pct
                 else f"no published storage data; assumed {retained:g}% kept after 6 months")
        print(f"  After {args.months:g} months ({args.storage}, {args.packaging}): about {now:.1f}% alpha "
              f"(from {args.alpha:g}%; {basis})")
    sources = "; ".join(x for x in (v.spec_sources and f"specs: {v.spec_sources}", v.curation_sources) if x)
    if sources:
        print(f"  Sources:     {sources}")
    print("\n" + HOP_CREDITS)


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


def cmd_log(args: argparse.Namespace) -> None:
    batches = load_history(args.history or default_history_dir())
    if not batches:
        raise SystemExit("No batches found.")
    if args.batch is None:
        batch = batches[-1]
    else:
        key = args.batch.strip().lower()
        matches = [b for b in batches if str(b.batch_id) == key or key in b.name.lower()]
        if not matches:
            raise SystemExit(f"No batch matches {args.batch!r}.")
        batch = matches[-1]
    print(f"#{batch.batch_id} {batch.name} ({batch.style}), brewed {batch.brew_date:%Y-%m-%d}")
    days = batch.timeline()
    if not days:
        print("No log entries yet. Add rows to batch_log.csv on the days something happens.")
        return
    for d in days:
        extra = []
        if d.attenuation_so_far_pct is not None and d.points_dropped is not None:
            extra.append(f"{d.attenuation_so_far_pct:.0f}% attenuated")
        if d.points_dropped is not None:
            extra.append("stable" if d.is_stable else f"down {d.points_dropped:.0f} pts")
        tail = f"  [{', '.join(extra)}]" if extra else ""
        print(f"  Day {d.day_number:>2}  {d.log_date:%m/%d}  {d.entries}{tail}")
    if batch.stage == "on tap":
        print(f"On tap since {batch.tapped_date:%Y-%m-%d}"
              + (f"; best by {batch.drink_by_date:%Y-%m-%d}." if batch.drink_by_date else "."))
    elif batch.is_packaged and batch.keg_date:
        from .kegging import carb_plan
        print(f"Stage: {batch.stage}.")
        plan = carb_plan(batch.style, batch.keg_date, batch.package_type or "keg", batch.fridge_temp_f,
                         batch.volume_packaged_gal or batch.volume_into_fermenter_gal)
        for line in plan.lines():
            print(f"  {line}")
        if plan.tip:
            print(f"  Tip: {plan.tip}")
    elif batch.actual_fg is None:
        if batch.gravity_stable:
            print(f"Gravity is stable at {batch.latest_gravity:.3f}: ready to package.")
        elif batch.latest_gravity is not None:
            print(f"Latest gravity {batch.latest_gravity:.3f}. Take another reading in a day or two "
                  "and package once two readings match.")
        else:
            print("No fermentation gravity readings yet.")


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

    sh = sub.add_parser("hop", help="Hop profile: specs, aroma, lineage, substitutes, pairings, storage")
    sh.add_argument("hop", help='Hop variety, e.g. "Citra"')
    sh.add_argument("--alpha", type=float, help="Alpha %% on the package (for a storage estimate)")
    sh.add_argument("--months", type=float, help="Months since packaging (for a storage estimate)")
    sh.add_argument("--storage", default="freezer", help="freezer, fridge, room, or a temperature in °F")
    sh.add_argument("--packaging", default="barrier", choices=["barrier", "open"],
                    help="barrier = vacuum/nitrogen-flushed foil (default); open = loosely bagged")
    sh.add_argument("--history", default=None, help="Folder with batch CSVs (for your pairings)")
    sh.set_defaults(func=cmd_hop)

    sa = sub.add_parser("about", help="Version and data credits")
    sa.set_defaults(func=cmd_about)

    ss = sub.add_parser("style", help="Style guide ranges for a style (educational reference)")
    ss.add_argument("style", help='Style name as in styles.csv, e.g. "American Stout"')
    ss.set_defaults(func=cmd_style)

    sl = sub.add_parser("log", help="Fermentation timeline for a batch: gravity, dry hops, additions")
    sl.add_argument("batch", nargs="?", default=None, help="Batch id or part of its name (default: latest)")
    sl.add_argument("--history", default=None, help="Folder with batch CSVs (default: $BREWDAY_SEEDS or warehouse/seeds)")
    sl.set_defaults(func=cmd_log)

    sr = sub.add_parser("recommend", help="Recommendations from your batch history")
    sr.add_argument("--history", default=None, help="Folder with batch CSVs (default: $BREWDAY_SEEDS or warehouse/seeds)")
    sr.set_defaults(func=cmd_recommend)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
