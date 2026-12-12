# 🍺 Brew Day Assistant

A homebrewing assistant that does three jobs:

1. **Logs every batch** (recipe, brew-day actuals, fermentation, packaging, and tasting feedback) in a small analytics warehouse.
2. **Walks you through brew day** with a timed, step-by-step plan built from a recipe: strike water, mash, sparge volumes, hop-addition alarms, chilling, and pitching.
3. **Learns from your history.** It recommends what to brew next and what to fix, and explains why for each suggestion.

It's built like a production analytics project: a tested Python package for the brewing math, and a **dbt + DuckDB** warehouse with a **MetricFlow semantic layer**, so "average score by style family" or "cost per pint by year" are governed metrics, not one-off SQL.

[![CI](https://github.com/easternmotionfl-web/brew-day-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/easternmotionfl-web/brew-day-assistant/actions/workflows/ci.yml)

## Architecture

```mermaid
flowchart LR
    R[recipes/*.toml] --> P[brewday plan<br/>step-by-step brew day]
    S[warehouse/seeds<br/>batches, grain bill,<br/>hops, tastings] --> STG[staging views]
    STG --> INT[intermediate<br/>efficiency, SRM,<br/>hop + tasting rollups]
    INT --> M[marts<br/>fct_batches, fct_tastings,<br/>style scorecard, hop performance]
    M --> SL[semantic layer<br/>MetricFlow metrics]
    S --> REC[brewday recommend<br/>rules over history]
    C[src/brewday/calcs.py] -.same formulas.-> MAC[dbt macros]
```

| Layer | What's in it |
|---|---|
| `src/brewday/calcs.py` | ABV, attenuation, OG from grain bill, brewhouse efficiency, Tinseth IBU, Morey SRM, strike temp, mash/sparge water, keg pints, carbonation PSI, priming sugar, cost per pint |
| `src/brewday/plan.py` | Recipe + equipment profile → timed brew-day checklist with ⏰ alerts. Separate flows for single-vessel BIAB (full-volume mash, basket lift) and three-vessel (mash tun + sparge) |
| `equipment/*.toml` | Reusable equipment profiles: volumes, losses, heat-up times, chiller type, pump, hop basket |
| `src/brewday/recommend.py` | Rebrew picks, new styles in your best-rated family, best-performing hops, process fixes mined from tasting notes, efficiency drift |
| `warehouse/` | dbt project on DuckDB: seeds → staging → intermediate → marts, 24 data tests, semantic models + 12 metrics |

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
make install          # pip install -e ".[dev,warehouse]"
make test             # 38 pytest tests
make build            # dbt build: seeds, models, data tests
make validate         # MetricFlow semantic-layer validation
make demo             # plan + keg + recommend on the sample data
```

Add `DATA=private` to `build`, `validate` or `demo` to run on your own batches instead (see [Sample data vs. your own data](#sample-data-vs-your-own-data)).

### Brew day plan

```
$ brewday plan recipes/citra_pale_ale.toml
Citra Pale Ale (American Pale Ale) on Clawhammer 10.5 gal BIAB (120V)
Targets: OG 1.055 | FG 1.012 | ABV 5.6% | IBU 32 | SRM 7.7
Water:   8.03 gal total (8.03 mash, no sparge) -> 6.85 pre-boil -> 5.5 into fermenter
Kettle:  mash fills 8.96 of 10.5 gal

== Prep ==
 0:00    Fill 8.03 gal and heat to 158°F strike [60 min]
          Basket in. Run the pump so the probe reads the whole kettle. Mill 11.75 lb grain and sanitize the fermenter while it heats.
== Mash ==
 1:00    Mash in, set controller to 152°F [10 min]
 1:10    Mash 60 min at 152°F [60 min]
          Recirculate gently with the pump so the grain bed doesn't compact. Check pH (5.2-5.6) about 10 min in.
== Lift ==
 2:10    Pump off. Lift the basket onto the drain clips [15 min]
 2:25 ⏰ Remove the basket. Check pre-boil: 6.85 gal at 1.050
 3:45 ⏰ Add 1.0 oz Citra to the hop basket (10 min)
 3:45 ⏰ Sanitize the plate chiller (10 min)
...
 4:15    Chill to 64°F [20 min]
          Cooling water on, then pump wort through the chiller straight into the fermenter. Throttle the wort valve to hit temp on the way out. 72°F water only gets you to ~76°F: finish by recirculating ice water through the chiller, or let the fermenter drop to 64°F in your fermentation chamber before pitching.
```

### Keg metrics

```
$ brewday keg --og 1.054 --fg 1.011 --cost 58
ABV:              5.6%
Attenuation:      80%
Pints (16 oz):    38
Carb PSI @ 38°F: 10.2 for 2.4 vols CO2
Cost per pint:    $1.45
```

### Recommendations

```
$ brewday recommend
1. [rebrew] Rebrew Citra Pale Ale v2
   Scored 4.6/5 and tasters want it again, but you haven't brewed an American Pale Ale since Feb 2026.
4. [new_style] Try a Schwarzbier
   Your Dark beers average 4.3/5 across 3 batches, and you haven't brewed a Schwarzbier yet.
9. [process] Raise mash temp on beers that came out thin
   2 batches called thin or watery (First Light Blonde, Mosaic Haze); they mashed at 152°F on average.
12. [equipment] Set your recipe efficiency to about 66%
   Your last 5 batches came in 6.1 points under target, so your OGs are consistently off.
```

### Semantic layer

```
$ cd warehouse && mf query --metrics avg_overall_score,brew_again_rate --group-by batch__style_family
$ mf query --metrics batches_brewed,pints_poured,cost_per_pint --group-by metric_time__year
```

Metrics: `batches_brewed`, `pints_poured`, `avg_abv`, `avg_efficiency_delta`, `avg_overall_score`, `cost_per_pint` (ratio, packaged batches only), `brew_again_rate` (ratio), and supporting totals.

## Equipment profiles

A recipe points at a profile and can override any value:

```toml
[equipment]
profile = "clawhammer_biab_120v"
efficiency = 0.68   # override after measuring a few batches
```

`clawhammer_biab_120v` is my system: a Clawhammer 10.5 gal electric brew-in-a-basket with recirculation pump, hop basket and a 20-plate chiller. It runs a **full-volume mash** (no sparge) and checks the mash fits in the kettle. If a big grain bill won't fit, it holds the extra back as sparge water to pour over the lifted basket. Heat-up times (60 min to strike, 45 min to boil on 120V) come from the manufacturer. The plan also knows the chiller can only get wort to about 4°F above the cooling water (72°F well water → ~76°F), so it tells you how to cover the last few degrees to pitch temperature.

## Data model

| Seed | Grain | Key columns |
|---|---|---|
| `batches` | one row per batch | style, family, dates, target vs. actual OG/FG, mash temp, yeast, volumes, cost |
| `batch_fermentables` | one row per grain/sugar | lbs, ppg, °L, mashed? |
| `batch_hops` | one row per addition | oz, alpha %, use (boil / whirlpool / dry_hop), minutes or day |
| `tastings` | one row per taster per batch | aroma, flavor, mouthfeel, overall (1-5), brew again?, notes |

Brewhouse efficiency isn't typed in. It's **recalculated from the grain bill and measured OG**, in both the dbt model and the Python package, so the "your efficiency is drifting" recommendation rests on the raw measurements.

### Sample data vs. your own data

`warehouse/seeds/` holds 14 synthetic but internally consistent batches from `scripts/generate_sample_data.py`. They're what CI, the tests and the examples above run on, and they're the only brewing data committed to Git.

Your real batches go in `warehouse/seeds_private/` (same four CSVs, same columns). That folder is git-ignored, so your recipes stay on your machine while the code stays public. One switch points dbt, MetricFlow and `brewday recommend` at it, and builds into a separate `warehouse/brewday_private.duckdb`:

```bash
make build DATA=private      # or: DATA=private make build
make validate DATA=private
make demo DATA=private       # recommend reads seeds_private too
```

Under the hood, `DATA=private` sets `BREWDAY_SEEDS=seeds_private` (dbt `seed-paths`, and the `recommend` default) and `BREWDAY_DB=brewday_private.duckdb` (the DuckDB file in `profiles.yml`). For `mf query` outside `make`, export both first:

```bash
export BREWDAY_SEEDS=seeds_private BREWDAY_DB=brewday_private.duckdb
cd warehouse && mf query --metrics avg_overall_score,cost_per_pint --group-by batch__style_family
```

## Roadmap

- [ ] Mobile-friendly brew-day web UI with live timers and one-tap logging of actuals
- [ ] Import from BeerXML / Brewfather / BeerSmith exports
- [ ] LLM layer: turn the rules-based findings + semantic-layer metrics into a full recipe suggestion
- [ ] Water chemistry (mash pH, salt additions)
- [ ] Fermentation tracking from a Tilt/iSpindel hydrometer

## License

MIT
