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
    REF[warehouse/seeds_reference<br/>yeast + hop specs] --> STG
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
| `src/brewday/reference.py` | Yeast and hop reference specs: attenuation and temperature ranges per strain, alpha range and flavor families per hop variety |
| `src/brewday/logbook.py` | Saves log entries: validates them like the warehouse tests, appends to `batch_log.csv`, and (when you tick the box) updates the batch's OG/FG, keg date or hop schedule |
| `src/brewday/kegging.py` | After fermentation: ready and best-by dates by style, the stage after packaging, and the carbonation plan (psi at your fridge temperature, burst schedule, priming sugar) |
| `src/brewday/rebuild.py` | The app's Rebuild warehouse button: runs `dbt build` with the seed folder passed relative to `warehouse/` (an absolute path makes dbt write its SQL over your CSVs), and snapshots the CSVs and puts them back if anything changed them |
| `src/brewday/summary.py` | Home screen summary: your brewery's name (from `brewery.toml` next to your data, so it stays private) and the beers brewed / rated / average rating |
| `src/brewday/ratings.py` | Brewer and guest ratings: saves a rating (scores 1-5, one per person per beer) and blends the brewer's and guests' averages into a beer's score with your guest weight (same rule as the warehouse) |
| `src/brewday/builder.py` | Recipe builder: style targets and process values, ingredient recommendations ranked with your history, a first draft that hits the style on your measured efficiency, TOML writer |
| `app/` | Phone-friendly Streamlit app: Home, Log entry, Brew day (timer over `plan.build_plan`), Recipes (builder), Rate (brewer and guest ratings, guest QR code), on top of `logbook`, `history`, `builder` and `ratings` |
| `src/brewday/history.py` | Loads your batch log; fermentation timeline per batch (days numbered from brew day, attenuation so far, stable-gravity check) |
| `src/brewday/recommend.py` | Rebrew picks, new styles in your best-rated family, best-performing hops plus an untried hop with a similar flavor profile, yeast that finished short of spec, process fixes mined from tasting notes, efficiency drift |
| `warehouse/` | dbt project on DuckDB: seeds → staging → intermediate → marts, 80 data tests, semantic models + 12 metrics |

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
make install          # pip install -e ".[dev,warehouse,app]"
make test             # 205 pytest tests
make build            # dbt build: seeds, models, data tests
make validate         # MetricFlow semantic-layer validation
make demo             # plan + keg + recommend on the sample data
make app              # log-entry app in the browser (sample data = read-only demo)
```

Add `DATA=private` to `build`, `validate`, `demo` or `app` to run on your own batches instead (see [Sample data vs. your own data](#sample-data-vs-your-own-data)).

### Brew day plan

```
$ brewday plan recipes/citra_pale_ale.toml
Citra Pale Ale (American Pale Ale) on Clawhammer 10.5 gal BIAB (120V)
Targets: OG 1.055 | FG 1.012 | ABV 5.6% | IBU 32 | SRM 7.7
Water:   8.03 gal total (8.03 mash, no sparge) -> 6.85 pre-boil -> 5.5 into fermenter
Kettle:  mash fills 8.96 of 10.5 gal
Style:   vs BA American-Style Pale Ale: heads-up, OG above 1.044-1.050; ABV above 4.4-5.4; SRM above 4-7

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

### Clone recipes

`recipes/clones/` holds homebrew clones of well-known commercial beers, each crediting its published source:

| Recipe | Source |
|---|---|
| Russian River Pliny the Elder Clone (Double IPA) | [Brew Your Own (BYO) magazine](https://byo.com/recipes/russian-river-brewing-co-s-pliny-the-elder-clone/) |

The ingredient amounts, timings and stats come from the source; the notes are our own wording. A clone sets `category = "Clone"`, `source` and `source_url` under `[recipe]`, and the efficiency is set so the recipe reproduces the published OG (open it in **Recipes** and change the efficiency to yours before brewing). Clones are homebrew recipes, not affiliated with or endorsed by the breweries that own the beers' names.

The whirlpool runs at 170°F unless the recipe sets `whirlpool_temp_f` under `[recipe]` (e.g. `whirlpool_temp_f = 185`; a hotter stand pulls more bitterness).

### Style guides

```
$ brewday style "American Stout"
BA American-Style Stout
  OG   1.050-1.075
  FG   1.010-1.022
  ABV  5.7-8%
  IBU  35-60
  SRM  40+

Based on Brewers Association 2026 Beer Style Guidelines with changes. Used with permission of Brewers Association.
```

`brewday about` prints the version and the credits for whichever style data is loaded.

### Hops

```
$ brewday hop Cascade --alpha 6.5 --months 8 --storage room --packaging open
Cascade  (United States)
  Usage:       aroma
  Alpha:       4.5-7% typical, 4-9% published
  Beta:        4.5-9%   Cohumulone: 29-40%   Oil: 0.5-2 ml/100g
  Profile:     Grapefruit and floral; the signature American pale ale hop.
  Lineage:     USDA-bred in Oregon from an open-pollinated seedling of Fuggle x (Serebrianka x Fuggle seedling); ...
  Substitutes: Centennial, Amarillo, Ahtanum (curated)
  Similar:     Cashmere, CTZ, Hallertau Blanc (by aroma)
  Storage:     USDA: poor storage, retained 40% of alpha after 6 months at room temperature
  After 8 months (room, open): about 1.6% alpha (from 6.5%; 40% kept after 6 months at room temperature (USDA))
```

`--storage` takes `freezer`, `fridge`, `room` or a temperature in °F; `--packaging` is `barrier` (vacuum or nitrogen-flushed foil, the default) or `open`. `brewday plan` also lists substitutes for the recipe's hops.

### Keg metrics

```
$ brewday keg --og 1.054 --fg 1.011 --cost 58
ABV:              5.6%
Attenuation:      80%
Pints (16 oz):    38
Carb PSI @ 38°F: 10.2 for 2.4 vols CO2
Cost per pint:    $1.45
```

### Fermentation log

Log only the days something happens: gravity readings, dry hops, additions like coffee or fruit, temperature changes, transfers, packaging. `brewday log` turns them into a timeline numbered from brew day and tells you when gravity has settled (two readings that match):

```
$ brewday log "mosaic haze"
#9 Mosaic Haze (Hazy IPA), brewed 2025-08-16
  Day  0  08/16  Gravity 1.055 (OG)
  Day  2  08/18  Dry hop 3 oz Mosaic
  Day  7  08/23  Gravity 1.017  [69% attenuated, down 38 pts]
  Day 14  08/30  Gravity 1.013  [76% attenuated, down 4 pts]
  Day 16  09/01  Gravity 1.013 (FG)  [76% attenuated, stable]
  Day 17  09/02  Packaged (keg)
On tap since 2025-09-07; best by 2025-10-14.
```

With no argument it shows your latest batch; pass a batch id or part of its name. A batch that's packaged but not on tap yet gets its carbonation plan instead: target volumes and regulator psi at the fridge temperature you logged, set-and-forget and burst dates, ready and best-by dates, and the style's tip. The same timeline is `mart_batch_timeline` in the warehouse, and `fct_batches` carries `latest_gravity` and `gravity_stable`.

### Log from your phone

```bash
make app DATA=private
```

Streamlit prints a **Network URL**; open it on your phone (same Wi-Fi) and add it to your home screen. The screens:

- **Home:** your brewery's name and headline numbers (beers brewed, beers rated, average rating; same as `mart_brewery_summary`), then what's fermenting (day, OG, latest gravity, attenuation, ready-to-keg status); what's packaged and conditioning, with the style's CO₂ target, the regulator psi at your fridge temperature, ready and best-by dates, the style's tip and an **On tap today** button; what's on tap, with its best-by date (flagged once it's past); and what to brew next from `recommend`.
- **Brewery name:** put it in `brewery.toml` next to your batch CSVs (`warehouse/seeds_private/`, git-ignored): `[brewery]` then `name = "Your Brewery"`. Without it the app says Brew Day.
- **Stages:** fermenting → FG logged → ready to keg → **conditioning** (packaged, until the ready date: package date + the style's conditioning days, at least 14 for bottle conditioning) → **ready to tap** → **on tap** (you log an On tap entry, which sets the batch's tapped date). Best-by = package date + the style's freshness window (`seeds_reference/style_conditioning.csv`: e.g. Hazy IPA 5 days / 6 weeks, Imperial Stout 45 days / 2 years). `fct_batches.batch_stage`, `ready_date` and `drink_by_date` follow the same rules.
- **Log entry** (below).
- **Brew day:** pick a recipe from `recipes/` (or your own in `recipes_private/`, git-ignored), tap Start, and follow a running clock with the current step, a countdown to the next hop addition or alert, and the full checklist in real clock times. The start time is kept in the page URL and the session, so locking the phone, reloading or switching screens doesn't lose it; ±5 min nudges it if you started late. Under **Today's adjustments** you can change the whirlpool time and temperature for this brew day only; the plan and clock shift to match and the recipe file stays as it is.
- **Start a batch** from Brew day or Recipes: pick the brew date and the app adds the batch with the recipe's grain bill, hop schedule and targets, then opens Log entry on it. On brew day, log **Volume** entries (water in, pre-boil, post-boil, into fermenter) alongside your gravity readings; "into fermenter" fills in the batch's volume, so efficiency calculates as soon as you have an OG, and the volumes build up the data for calibrating your equipment profile.
- **Fix a mistake** (on Log entry): pick an entry, confirm, delete it, then log the corrected one.
- **Recipes:** build a recipe from a style, or open one of yours to edit. The Fermentables, Yeast and Hops tabs show the style's suggestions, with each hop tagged by its traditional role (bittering, flavor / aroma, or both). The draft form lets you pick the fermentables, yeast, bittering hops and flavor / aroma hops: the style's grain bill comes pre-selected, malts you add get a typical starting share (crystal or specialty ~5%, roast ~3%, adjunct ~10%), and the base malt scales to hit the style's OG. The multiselects have no clear-all button, so one mis-tap can't wipe the list; remove picks one at a time with each chip's own x.
- **Rate:** score a beer 1-5 for aroma, flavor, mouthfeel and overall, plus would you brew (or drink) it again, as the **brewer** or for a **guest**. Below the form: every beer's score, your rating, the guests' average and count, and each rating's comments.
  - **Guests at the tap:** print the **QR code** from the Rate screen and tape it to the tap or keezer. It opens `/rate?guest=1` on your Wi-Fi: the rating form only (no log, recipes or brew day), saved as a guest rating, with a fresh form for the next person. Guests need to be on your Wi-Fi with the app running. One rating per person per beer.
  - **Weighting:** a beer's score = (1 - w) × your rating + w × the guests' average when both have rated; whichever side rated if only one did. w is the guest weight, 0.25 by default, so your palate drives recommendations and guests nudge them. Change it with `make app DATA=private GUEST_WEIGHT=0.5` (and the same on `make build` for the warehouse); `fct_batches` keeps `brewer_avg_overall`, `guest_avg_overall` and the counts alongside the blended `avg_overall`.
  - Pick a style and you get its ranges (BJCP when you have it locally, else Brewers Association) with a target for each, the style's process values (mash temperature, boil, fermentation temperature, carbonation) and a brewing tip.
  - Recommended fermentables, yeasts and hops, each labeled **Proven for you** (brewed in this style and rated 4+), **Traditional** or **Worth a try**, with a reason. Things you've already brewed in the style come first.
  - **Build draft** scales the style's typical grain bill to the target OG on your *measured* efficiency, adjusts the color malts toward the style's SRM, sizes the bittering hops (one or several, sharing the bitterness evenly) to the target IBU and adds late, whirlpool and dry hops by the style's amounts per gallon. It also flags an expected FG outside the style.
  - Everything stays editable (grain and hop tables, yeast, mash, boil, whirlpool temp), and OG, FG, ABV, IBU and SRM update live against the style's ranges, along with the water you'll need.
  - **Save** writes the recipe to `recipes_private/` (it shows up in Brew day right away); **Download** gives you the `.toml`. On the sample data it's download-only.

On **Log entry**, pick the batch, tap what happened (Gravity, Volume, Dry hop, Addition, Temp, Transfer, Package, On tap, Note), fill in a field or two and save. The form:

- checks the entry the same way the warehouse tests do (plausible gravity, nothing before brew day, an item for dry hops and additions);
- stamps the time, so same-day entries stay in order;
- logs a dry hop of several varieties in one go: pick each hop, give each its own ounces, and it saves one line per hop at the same time (nothing is saved if any hop is missing an amount or picked twice);
- shows attenuation so far and whether the reading matches the last one (ready to keg);
- can set the batch's measured OG/FG from a reading labeled OG or FG, set the package date, type (keg, bottle or can) and gallons when you package, set the tapped date when it goes on tap, and add a dry hop to the hop schedule (each is a checkbox);
- on **Package**, shows the style's carbonation and serving plan for the fridge temperature you enter: psi to set and forget (about a week) or burst for 24 hours, priming sugar for bottles, carbonating in the keg before canning, plus ready and best-by dates.

Everything is written to your CSVs, so `brewday log` and the next `make build` see it. The app runs on your machine and your data stays there. Run without `DATA=private` and it's a read-only demo on the sample data.

### Recommendations

```
$ brewday recommend
1. [rebrew] Rebrew Citra Pale Ale v2
   Scored 4.7/5 and tasters want it again, but you haven't brewed an American Pale Ale since Feb 2026.
4. [new_style] Try a Schwarzbier
   Your Dark beers average 4.3/5 across 3 batches, and you haven't brewed a Schwarzbier yet. Fits: SafLager W-34/70 yeast, Magnum and Hallertau hops.
9. [ingredient] Try Bru-1 next to Mosaic
   Bru-1 (United States; citrus, eucalyptus, fennel) shares tropical and pine character with Mosaic, and you haven't brewed with it yet.
10. [process] Raise mash temp on beers that came out thin
   2 batches called thin or watery (First Light Blonde, Mosaic Haze); they mashed at 152°F on average.
13. [process] Help SafAle US-05 finish drier
   SafAle US-05 finished below its 78-82% attenuation spec on 4 of 7 batches (avg 75%, mashed at 153°F).
14. [equipment] Set your recipe efficiency to about 66%
   Your last 5 batches came in 6.1 points under target, so your OGs are consistently off.
```

### Semantic layer

```
$ cd warehouse && mf query --metrics avg_overall_score,brew_again_rate --group-by batch__style_family
$ mf query --metrics batches_brewed,pints_poured,cost_per_pint --group-by metric_time__year
```

```
$ mf query --metrics avg_attenuation,avg_overall_score --group-by batch__yeast_family
batch__yeast_family      avg_attenuation    avg_overall_score
American ale                     76.7                 4.01
British ale                      71.7                 4.17
Lager                            82.9                 4.25
```

Metrics: `batches_brewed`, `pints_poured`, `avg_abv`, `avg_attenuation`, `avg_efficiency_delta`, `avg_overall_score`, `cost_per_pint` (ratio, packaged batches only), `brew_again_rate` (ratio), and supporting totals.

## Hop data

Hop data comes from open sources plus our own curation, and every row records where it came from:

| Layer | Source | License | What it gives |
|---|---|---|---|
| `hop_specs.csv` (220 hops) | [HopDatabase](https://github.com/kasperg3/HopDatabase) by Kasper Andreas Rømer Grøntved, compiled from Yakima Chief Hops, BarthHaas, Hopsteiner and Crosby Hops specs | MIT | Country, alpha/beta/oil/cohumulone ranges, aroma tags and 9-axis aroma scores, source link |
| | [common-beer-data](https://github.com/Wall-Brew-Co/common-beer-data) by Wall Brew Co | MIT | Substitute lists (uneven, so curated lists override them) |
| `hop_varieties.csv` (19 curated hops) | [USDA-ARS hop cultivar descriptions](https://www.ars.usda.gov/research/docs.htm?docid=14772) | US government work | Lineage and alpha retained after 6 months at room temperature, for cultivars USDA describes |
| | Written for this project | MIT (this repo) | Profile, usage notes, substitutes, pairings, styles, lineage for non-USDA hops |

`scripts/import_hop_specs.py` rebuilds `hop_specs.csv` from both MIT datasets at pinned commits; their license texts are in `warehouse/seeds_reference/LICENSES/`. `stg_hop_varieties` (and `reference.load_hop_varieties` in Python) merges the two files: curated values win, specs fill the rest, and hops without curated flavor families get them from aroma scores of 3 or more. HopDatabase's own purpose label is chemistry-based, so it's kept as `chem_purpose`, separate from the curated brewing `purpose`.

What it adds:

- **Typical vs. published alpha:** curated hops keep a narrower typical range (used to fill blank alphas); `published_alpha_*` is the full range growers publish.
- **Hop age:** `calcs.alpha_after_storage` uses Mark Garetz's storage model: exponential loss set by the share of alpha a variety keeps after 6 months at 68°F, halving for every 27°F colder, and halved again in oxygen-barrier packaging. Varieties with no published storage figure assume 60% and say so.
- **Similar hops by aroma:** `similar_hops` ranks by cosine similarity of the 9-axis aroma scores when both hops have them.
- **Your pairings:** `mart_hop_pairings` (and `recommend.hop_pairings`) shows which hops you've used together and how those beers scored, flagged when the pair is also a curated pairing.

## Style guides (educational)

Style guidelines describe classic examples of each style. Here they're a learning aid: they show where a recipe or a finished beer sits relative to the style, they're never pass/fail, and brewing outside them is fine.

| Source | Where | In Git? | What's used |
|---|---|---|---|
| **Brewers Association** 2026 Beer Style Guidelines | `warehouse/seeds_reference/style_guide_ba.csv` | Yes | OG, FG, ABV (by volume), IBU and SRM ranges for 168 styles |
| **BJCP** 2021 Beer Style Guidelines | `warehouse/seeds_bjcp/style_guide_bjcp.csv` | **No** (git-ignored) | Same five ranges plus BJCP style tags (roasty, hoppy, malty, dark-color …) for 123 styles |

Only names, numbers and tags are stored, none of the guidelines' descriptive text. `styles.csv` links each of our styles to its BA entry (`ba_style`) and BJCP entry (`bjcp_style_id`).

**Licensing.** The Brewers Association allows free use of its guidelines with credit, which the CLI prints (`brewday about`, and under `brewday plan` and `brewday style`). The BJCP guidelines are copyrighted and need BJCP's permission to republish, so this repo ships only a header-only stand-in (`warehouse/seeds_bjcp_empty/`), and everything runs without BJCP data. To use BJCP data on your own machine for personal, educational use:

```bash
python scripts/fetch_style_guides.py --bjcp   # numbers, names and tags only, into the git-ignored folder
make build                                    # picks up warehouse/seeds_bjcp/ automatically
```

`scripts/fetch_style_guides.py --ba` refreshes the BA file when a new edition comes out (then bump `ba_guide_year` in `dbt_project.yml` and `BA_YEAR` in `reference.py`).

What it adds:

- **Batch vs. style:** `fct_batches` gets `style_guide_source` (BJCP when you have it, else BA), `style_stats_in_range` out of `style_stats_checked`, and `style_guide_notes` such as `IBU above 35-60`. `mart_style_guide_comparison` has every batch against every guide you have, stat by stat.
- **Recipe vs. style:** `brewday plan` adds a `Style:` line comparing the recipe's targets with the style's ranges.
- **Taste profile by attribute (needs BJCP tags):** `mart_style_attribute_preferences` averages your scores by style tag. `recommend` suggests an unbrewed style that shares the tags of your best-scoring beers, e.g. *"Try an American Stout. It's roasty and dark-color, like your best-scoring beers."*

The same rules run in Python (`calcs.range_status`, `reference.style_summary`) and in dbt (`range_status` and `fmt_range` macros), and the tests check they produce identical notes. A missing upper bound is open-ended (BA's `SRM 40+`), and specialty categories whose ranges "vary with base style" are left blank and skipped.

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
| `batches` | one row per batch | style, family, brew / package (`keg_date`) / tapped dates, target vs. actual OG/FG, mash temp, yeast, volumes, package type (keg, bottle, can), cost |
| `batch_fermentables` | one row per grain/sugar | lbs, ppg, °L, mashed? |
| `batch_hops` | one row per addition | oz, alpha %, use (boil / whirlpool / dry_hop), minutes or day |
| `tastings` | one row per taster per batch | rater_type (`brewer` or `guest`), aroma, flavor, mouthfeel, overall (1-5), brew again?, notes |
| `batch_log` | one row per log entry, only on days something happened | date, time (optional, orders same-day entries), entry type (gravity / volume / temperature / dry_hop / addition / transfer / package / tapped / note), item, amount + unit, gravity, temp °F, notes |

How to fill in `batch_log`:

| You did | entry_type | item | amount, unit | gravity / temp_f |
|---|---|---|---|---|
| Took a reading | `gravity` | optional label: `OG`, `FG`, `pre-boil` | | gravity (temp optional) |
| Measured a brew-day volume | `volume` | `water in`, `pre-boil`, `post-boil` or `into fermenter` | `5.1`, `gal` (gal is the default) | |
| Dry hopped | `dry_hop` | hop name (as in `batch_hops`); several varieties = one row each, same date and time | `1`, `oz` (oz is the default) | |
| Added coffee, fruit, finings… | `addition` | what you added | `3.5`, `oz` | temp optional |
| Changed temperature | `temperature` | | | temp_f |
| Racked to secondary | `transfer` | `secondary` | | |
| Kegged, bottled or canned | `package` | `keg` / `bottle` / `can` | gallons packaged (optional), `gal` | fridge temp °F (sets the carbonation psi) |
| Put on tap / out for sharing | `tapped` | | | |
| Anything else | `note` | | | (text goes in `notes`) |

Pre-boil readings show in the timeline but don't count as fermentation readings. A dry hop should also be in `batch_hops` (that's the schedule the hop marts use); a warning flags any that aren't. Several entries on one day are fine.

These reference tables in `warehouse/seeds_reference/` are public and load with either dataset:

| Seed | Grain | Key columns |
|---|---|---|
| `yeasts` | one row per strain | lab, dry/liquid, family, attenuation range, temperature range, flocculation, alcohol tolerance (manufacturer data sheets), recommended styles, also-try styles |
| `hop_varieties` | one row per curated variety (19) | purpose, typical alpha range, flavor families, recommended and also-try styles, lineage, profile, usage notes, substitutes, pairings, storage (alpha kept after 6 months) and sources |
| `hop_specs` | one row per variety (220) | country, alpha/beta/oil/cohumulone ranges as published by growers, aroma tags, 9-axis aroma scores (0-5), Wall Brew substitutes, source link |
| `fermentables` | one row per malt, adjunct or sugar (33) | category, extract (ppg), color (°L), mashed?, typical max share of the grist, flavor note |
| `style_grists` | one row per style and fermentable | typical starting grain bill, % by weight (sums to 100 per style) |
| `style_profiles` | one row per style | mash temp, boil, fermentation temp, carbonation, late / whirlpool / dry-hop oz per gallon, dry-hop day, brewing tip |
| `styles` | one row per style | style family. The shared style vocabulary for `batches.style`, the recommender's style catalog, and every `recommended_styles` list |

They add four things downstream:

- **Yeast check:** `fct_batches.attenuation_status` says whether each beer finished below, within or above its yeast's published attenuation range; `mart_yeast_performance` rolls that up per strain with average scores.
- **Alpha fallback and IBUs:** leave `alpha_pct` blank when you don't have the package and the variety's typical alpha fills in (flagged `ibu_uses_estimated_alpha`). `fct_batches.estimated_ibu` is Tinseth IBUs from what you actually added, at measured OG (null until OG and fermenter volume are logged).
- **Batches still fermenting:** log a batch on brew day and leave `actual_fg`, `keg_date` and anything you haven't measured yet (`actual_og`, `volume_into_fermenter_gal`, `ingredient_cost_usd`) blank. ABV, attenuation, efficiency and IBUs stay null until the numbers are in, and the recommendations skip the batch where it would skew them; fill in the cells when you keg and rebuild.
- **Style pairings:** `mart_style_pairings` has one row per style and yeast or hop that's either matched in the reference data or that you've actually brewed in that style, with your record for it. When `recommend` suggests a style it names the fitting yeast and hops, best first. This is the base layer for recipe ideas built on your history (details below).
- **Flavor profiles:** `hop_flavors` per batch and in `mart_hop_performance`, and `recommend` suggests an untried hop that shares flavor families with your best-performing one.

### Style pairings: convention, your track record, and your ideas

Published style matches are a starting point, but plenty of good beers use ingredients off the usual list. Each pairing gets a `fit_source`:

| fit_source | Meaning |
|---|---|
| `traditional` | In the ingredient's `recommended_styles` (published convention); you haven't brewed it in this style yet |
| `traditional_and_proven` | On the list, and you've brewed it in this style |
| `proven_off_list` | Not on the list, but you've brewed it in this style. Found from your history automatically, no data entry |
| `experimental` | A crossover idea you put in the ingredient's `also_try_styles`, not brewed yet |

and a `suggestion_tier` that decides the order of suggestions:

| Tier | Rule |
|---|---|
| 1 proven | Brewed in this style with an average score ≥ 4.0 (`proven_min_score`), on the list or not |
| 2 traditional | On the published list, not proven |
| 3 explore | An `also_try_styles` idea, or brewed off-list but unrated or scoring 3.5-4.0 |
| 4 skip | Brewed off-list and scored below 3.5 (`skip_below_score`); left out of suggestions |

So an off-list pairing that worked for you outranks an untried traditional one, one that didn't work drops out, and an `also_try_styles` idea becomes `proven_off_list` (with a score) as soon as you brew it. The thresholds are dbt vars in `dbt_project.yml` and constants in `src/brewday/reference.py`; a test keeps them equal, and Python's `pairings_for_style` returns the same rows and tiers as the mart.

Style, yeast and hop names in your log must match the reference spelling. A name that isn't there raises a dbt **warning** (not an error); add a row to the reference CSV to fix it.

Brewhouse efficiency isn't typed in. It's **recalculated from the grain bill and measured OG**, in both the dbt model and the Python package, so the "your efficiency is drifting" recommendation rests on the raw measurements.

### Sample data vs. your own data

`warehouse/seeds/` holds 14 synthetic but internally consistent batches from `scripts/generate_sample_data.py`. They're what CI, the tests and the examples above run on, and they're the only brewing data committed to Git.

Your real batches go in `warehouse/seeds_private/` (same five CSVs, same columns). That folder is git-ignored, so your recipes stay on your machine while the code stays public. One switch points dbt, MetricFlow and `brewday recommend` at it, and builds into a separate `warehouse/brewday_private.duckdb`:

```bash
make build DATA=private      # or: DATA=private make build
make validate DATA=private
make demo DATA=private       # recommend reads seeds_private too
```

Under the hood, `DATA=private` sets `BREWDAY_SEEDS=seeds_private` (dbt `seed-paths`, and the `recommend` default) and `BREWDAY_DB=brewday_private.duckdb` (the DuckDB file in `profiles.yml`). For `mf query` outside `make`, run `make build` (or `make validate`) with the same `DATA` first so MetricFlow points at the right database, then export both:

```bash
export BREWDAY_SEEDS=seeds_private BREWDAY_DB=brewday_private.duckdb
cd warehouse && mf query --metrics avg_overall_score,cost_per_pint --group-by batch__style_family
```

## Roadmap

- [x] Phone-friendly log entry (`make app`)
- [x] Brew-day mode in the app: running clock, current step, next-alert countdown
- [x] Recipe builder with style targets and recommendations
- [ ] Create a new batch from the app on brew day (then log actuals straight into it)
- [ ] Import BeerXML recipes (Brewfather, BeerSmith, Brewer's Friend)
- [ ] Import from BeerXML / Brewfather / BeerSmith exports
- [ ] LLM layer: turn the rules-based findings + semantic-layer metrics into a full recipe suggestion
- [ ] Water chemistry (mash pH, salt additions)
- [ ] Ask BJCP for permission to publish their style data (then commit it and add the "used with permission" credit)
- [ ] Fermentation tracking from a Tilt/iSpindel hydrometer

## License

MIT
