"""Generate the synthetic sample batch history in warehouse/seeds/.

The data is made up but internally consistent: OGs are computed from each
grain bill at the batch's efficiency, so every downstream metric checks out.
Replace these CSVs with your own batches (same columns) when you're ready.

    python scripts/generate_sample_data.py
"""

from __future__ import annotations

import csv
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from brewday import calcs, kegging  # noqa: E402

SEEDS = ROOT / "warehouse" / "seeds"

GRAIN = {  # name: (ppg, lovibond, mashed)
    "2-Row Pale Malt": (37, 2, True),
    "Pilsner Malt": (37, 1.6, True),
    "Maris Otter": (38, 3, True),
    "Munich Malt": (35, 10, True),
    "White Wheat Malt": (40, 2.4, True),
    "Crystal 40": (34, 40, True),
    "Crystal 60": (34, 60, True),
    "Chocolate Malt": (28, 350, True),
    "Roasted Barley": (25, 300, True),
    "Flaked Barley": (32, 2, True),
    "Flaked Oats": (33, 1, True),
    "Flaked Corn": (37, 1, True),
    "Biscuit Malt": (35, 23, True),
    "Corn Sugar": (46, 0, False),
}

YEAST = {  # name: typical attenuation
    "SafAle US-05": 0.78,
    "WLP300 Hefeweizen": 0.74,
    "Wyeast 1084 Irish Ale": 0.73,
    "Belle Saison": 0.88,
    "Lallemand Verdant IPA": 0.76,
    "Wyeast 1968 London ESB": 0.70,
    "SafLager W-34/70": 0.82,
}

# batch_id, name, style, family, brew_date, keg_date, mash_f, target_eff, actual_eff,
# yeast, fg_delta (points vs. expected), cost, grain bill, hops, tastings
BATCHES = [
    (1, "First Light Blonde", "Blonde Ale", "Light", "2024-03-09", "2024-03-30", 150, 72, 64,
     "SafAle US-05", 0, 38.50,
     [("2-Row Pale Malt", 8.5), ("Crystal 40", 0.25)],
     [("Cascade", 1.0, 6.5, "boil", 60), ("Cascade", 1.0, 6.5, "boil", 10)],
     [("Brandon", 3, 3, 2, 3, "Thin and a bit watery but clean.", False),
      ("Brew club", 3.5, 3.5, 3, 3.5, "Clean, light body.", False)]),
    (2, "Porch Pounder Pale", "American Pale Ale", "Hoppy", "2024-05-18", "2024-06-08", 152, 72, 68,
     "SafAle US-05", 1, 46.00,
     [("2-Row Pale Malt", 10), ("Crystal 40", 0.75)],
     [("Centennial", 0.75, 10.0, "boil", 60), ("Cascade", 1.5, 6.5, "boil", 10),
      ("Cascade", 1.5, 6.5, "dry_hop", 4)],
     [("Brandon", 4, 4, 3.5, 4, "Nice citrus, could use more aroma.", True),
      ("Neighbors", 4, 4, 4, 3.8, "Easy drinker.", True)]),
    (3, "Hefe Summer", "Hefeweizen", "Wheat", "2024-07-27", "2024-08-10", 152, 72, 70,
     "WLP300 Hefeweizen", 0, 41.00,
     [("White Wheat Malt", 5.5), ("Pilsner Malt", 4.5)],
     [("Hallertau", 1.0, 4.0, "boil", 60)],
     [("Brandon", 3.5, 3.5, 3.5, 3.5, "Banana forward, pretty good.", False),
      ("Neighbors", 4, 3.5, 4, 3.7, "Refreshing on a hot day.", True)]),
    (4, "Red Clay Amber", "Amber Ale", "Malty", "2024-09-14", "2024-10-05", 154, 72, 69,
     "SafAle US-05", 4, 44.00,
     [("2-Row Pale Malt", 9), ("Munich Malt", 1), ("Crystal 60", 1)],
     [("Cascade", 1.0, 6.5, "boil", 60), ("Cascade", 1.0, 6.5, "boil", 15)],
     [("Brandon", 3.5, 3.5, 3.5, 3.6, "Good malt but a sweet finish.", False),
      ("Brew club", 3.5, 4, 3.5, 3.8, "Bit sweet, otherwise solid.", False)]),
    (5, "Black Creek Porter", "American Porter", "Dark", "2024-11-02", "2024-11-30", 154, 72, 68,
     "SafAle US-05", 1, 49.00,
     [("2-Row Pale Malt", 9), ("Crystal 60", 1), ("Chocolate Malt", 0.75), ("Munich Malt", 1)],
     [("East Kent Goldings", 1.5, 5.5, "boil", 60)],
     [("Brandon", 4.5, 4.5, 4.5, 4.5, "Rich chocolate, smooth.", True),
      ("Brew club", 4, 4.5, 4, 4.3, "Great roast balance.", True)]),
    (6, "Citra Pale Ale v1", "American Pale Ale", "Hoppy", "2025-01-25", "2025-02-15", 152, 72, 67,
     "SafAle US-05", 0, 58.00,
     [("2-Row Pale Malt", 10), ("Munich Malt", 1), ("Crystal 40", 0.75)],
     [("Magnum", 0.5, 12.0, "boil", 60), ("Citra", 1.0, 12.5, "boil", 10),
      ("Citra", 2.0, 12.5, "whirlpool", 20), ("Citra", 2.0, 12.5, "dry_hop", 4)],
     [("Brandon", 4.5, 4.5, 4, 4.3, "Juicy, great aroma.", True),
      ("Neighbors", 4.5, 4, 4, 4.3, "Asked for a refill twice.", True)]),
    (7, "St. Johns Stout", "Irish Stout", "Dark", "2025-03-22", "2025-04-12", 150, 72, 66,
     "Wyeast 1084 Irish Ale", 0, 39.00,
     [("Maris Otter", 7), ("Flaked Barley", 1.5), ("Roasted Barley", 0.75)],
     [("East Kent Goldings", 1.75, 5.5, "boil", 60)],
     [("Brandon", 4.5, 4.5, 4.5, 4.6, "Dry and roasty, perfect on nitro.", True),
      ("Brew club", 4, 4.5, 4.5, 4.4, "Textbook dry stout.", True)]),
    (8, "Saison du Porch", "Saison", "Belgian", "2025-05-31", "2025-06-28", 148, 72, 68,
     "Belle Saison", 0, 43.00,
     [("Pilsner Malt", 9), ("White Wheat Malt", 1), ("Corn Sugar", 0.5)],
     [("Saaz", 1.5, 3.5, "boil", 60), ("Saaz", 1.0, 3.5, "boil", 5)],
     [("Brandon", 3.5, 3, 3, 3.3, "Bone dry and a little harsh on the peppery side.", False),
      ("Neighbors", 3.5, 3.5, 3, 3.5, "Interesting, not my favorite.", False)]),
    (9, "Mosaic Haze", "Hazy IPA", "Hoppy", "2025-08-16", "2025-09-02", 154, 72, 63,
     "Lallemand Verdant IPA", 0, 72.00,
     [("2-Row Pale Malt", 10), ("White Wheat Malt", 1.5), ("Flaked Oats", 1.5)],
     [("Citra", 0.5, 12.5, "boil", 15), ("Mosaic", 3.0, 12.0, "whirlpool", 20),
      ("Citra", 2.0, 12.5, "whirlpool", 20), ("Mosaic", 3.0, 12.0, "dry_hop", 3)],
     [("Brandon", 4.5, 4, 3.5, 4.1, "Soft and juicy, a little thin in the middle.", True),
      ("Brew club", 4.5, 4, 3.5, 4.0, "Great aroma, body a touch light.", True)]),
    (10, "Sweater Weather Brown", "Brown Ale", "Dark", "2025-10-11", "2025-11-01", 154, 72, 65,
     "Wyeast 1968 London ESB", 0, 45.00,
     [("Maris Otter", 8.5), ("Crystal 60", 0.75), ("Chocolate Malt", 0.5), ("Biscuit Malt", 0.5)],
     [("East Kent Goldings", 1.25, 5.5, "boil", 60), ("Fuggle", 0.75, 4.5, "boil", 15)],
     [("Brandon", 4, 4, 4, 4.0, "Nutty, nice for fall.", True),
      ("Neighbors", 4, 4, 4, 3.9, "Easy and malty.", False)]),
    (11, "Citra Pale Ale v2", "American Pale Ale", "Hoppy", "2026-02-14", "2026-03-07", 152, 72, 66,
     "SafAle US-05", 0, 61.00,
     [("2-Row Pale Malt", 10.5), ("Munich Malt", 1), ("Crystal 40", 0.5)],
     [("Magnum", 0.5, 12.0, "boil", 60), ("Citra", 1.0, 12.5, "boil", 10),
      ("Citra", 2.5, 12.5, "whirlpool", 20), ("Mosaic", 1.0, 12.0, "dry_hop", 4),
      ("Citra", 1.5, 12.5, "dry_hop", 4)],
     [("Brandon", 5, 4.5, 4.5, 4.7, "Best one yet, bright citrus.", True),
      ("Brew club", 4.5, 4.5, 4.5, 4.5, "Would buy this.", True)]),
    (12, "Lawnmower Lager", "Mexican Lager", "Lager", "2026-05-09", "2026-06-20", 148, 72, 67,
     "SafLager W-34/70", 0, 40.00,
     [("Pilsner Malt", 7.5), ("Flaked Corn", 1.5)],
     [("Magnum", 0.35, 12.0, "boil", 60), ("Saaz", 1.0, 3.5, "boil", 10)],
     [("Brandon", 4, 4, 4, 4.2, "Crisp and crushable.", True),
      ("Neighbors", 4, 4.5, 4, 4.3, "Gone in two weekends.", True)]),
    (13, "Coastline West Coast IPA", "West Coast IPA", "Hoppy", "2026-08-22", "2026-09-12", 150, 72, 66,
     "SafAle US-05", -1, 66.00,
     [("2-Row Pale Malt", 12), ("Crystal 40", 0.25), ("Corn Sugar", 0.5)],
     [("Magnum", 1.0, 12.0, "boil", 60), ("Simcoe", 1.0, 13.0, "boil", 10),
      ("Citra", 2.0, 12.5, "whirlpool", 20), ("Simcoe", 2.0, 13.0, "dry_hop", 4)],
     [("Brandon", 4, 4, 4, 4.0, "Clean and piney but a touch too bitter.", True),
      ("Brew club", 4, 3.5, 4, 3.9, "Bitterness lingers a bit.", False)]),
    (14, "Oatmeal Stout", "Oatmeal Stout", "Dark", "2026-11-07", "", 156, 72, 65,
     "Wyeast 1968 London ESB", 0, 47.00,
     [("Maris Otter", 8), ("Flaked Oats", 1), ("Chocolate Malt", 0.5), ("Roasted Barley", 0.5),
      ("Crystal 60", 0.5)],
     [("East Kent Goldings", 1.5, 5.5, "boil", 60)],
     []),  # still conditioning, no tastings yet
]

BATCH_SIZE = 5.5   # gallons into the fermenter
DRY_HOP_DAY = {"Hazy IPA": 2}   # day after brew day the dry hop goes in (default 5)


def _day(brew: str, n: int) -> str:
    return (date.fromisoformat(brew) + timedelta(days=n)).isoformat()


def log_rows(bid, style, brew, keg, yeast, actual_og, actual_fg, hop_bill) -> list[dict]:
    """Fermentation log: one row per entry, only on days something happened."""
    rows = []

    def add(day, entry_type, item="", amount="", unit="", gravity="", temp_f="", notes=""):
        rows.append({"batch_id": bid, "log_date": day if isinstance(day, str) else _day(brew, day),
                     "log_time": "", "entry_type": entry_type, "item": item, "amount": amount, "unit": unit,
                     "gravity": gravity, "temp_f": temp_f, "notes": notes})

    add(0, "gravity", "OG", gravity=actual_og)
    lager = yeast.startswith("SafLager")
    if lager:
        add(0, "temperature", temp_f=50, notes="Pitched cold")
        add(10, "temperature", temp_f=65, notes="Diacetyl rest")
    for hop, oz, _alpha, use, _minutes in hop_bill:
        if use == "dry_hop":
            add(DRY_HOP_DAY.get(style, 5), "dry_hop", hop, oz, "oz")
    add(7, "gravity", gravity=round(actual_fg + 0.004, 3))
    if keg:
        keg_day = date.fromisoformat(keg)
        add((keg_day - timedelta(days=3)).isoformat(), "gravity", gravity=actual_fg)
        add((keg_day - timedelta(days=1)).isoformat(), "gravity", "FG", gravity=actual_fg)
        add(keg, "package", "keg")
    else:
        add(10, "gravity", gravity=round(actual_fg + 0.002, 3), notes="Still dropping")
    rows.sort(key=lambda r: r["log_date"])   # stable: same-day entries keep their order
    return rows

PACKAGED = 5.0     # gallons into the keg


def main() -> None:
    SEEDS.mkdir(parents=True, exist_ok=True)
    global COND
    COND = kegging.load_style_conditioning()
    batches, ferms, hops, tastings, log = [], [], [], [], []
    tasting_id = 0
    for (bid, name, style, family, brew, keg, mash, t_eff, a_eff, yeast, fg_delta, cost,
         grain_bill, hop_bill, notes) in BATCHES:
        bill = [(lbs, GRAIN[g][0], GRAIN[g][2]) for g, lbs in grain_bill]
        target_og = calcs.estimate_og(bill, t_eff / 100, BATCH_SIZE)
        actual_og = round(calcs.estimate_og(bill, a_eff / 100, BATCH_SIZE), 3)
        target_fg = calcs.estimate_fg(target_og, YEAST[yeast])
        actual_fg = round(calcs.estimate_fg(actual_og, YEAST[yeast]) + fg_delta / 1000, 3)
        boil = [(a, oz, m) for _, oz, a, use, m in hop_bill if use == "boil"]
        target_ibu = calcs.total_ibu(boil, BATCH_SIZE, target_og)
        batches.append({
            "batch_id": bid, "batch_name": name, "style": style, "style_family": family,
            "brew_date": brew, "keg_date": keg,
            # sample beers went on tap the day they were ready (style conditioning time)
            "tapped_date": kegging.ready_date(date.fromisoformat(keg), COND[style].condition_days, "keg").isoformat()
            if keg else "",
            "batch_size_gal": BATCH_SIZE,
            "target_og": round(target_og, 3), "actual_og": actual_og,
            "target_fg": round(target_fg, 3), "actual_fg": actual_fg,
            "target_ibu": round(target_ibu), "mash_temp_f": mash,
            "target_efficiency_pct": t_eff, "yeast": yeast,
            "volume_into_fermenter_gal": BATCH_SIZE,
            "volume_packaged_gal": PACKAGED if keg else "",
            "package_type": "keg", "ingredient_cost_usd": cost,
        })
        log += log_rows(bid, style, brew, keg, yeast, actual_og, actual_fg, hop_bill)
        for g, lbs in grain_bill:
            ppg, lov, mashed = GRAIN[g]
            ferms.append({"batch_id": bid, "fermentable": g, "lbs": lbs, "ppg": ppg,
                          "lovibond": lov, "is_mashed": str(mashed).lower()})
        for hop, oz, alpha, use, minutes in hop_bill:
            hops.append({"batch_id": bid, "hop": hop, "oz": oz, "alpha_pct": alpha,
                         "hop_use": use, "minutes": minutes})
        for taster, aroma, flavor, mouthfeel, overall, note, again in notes:
            tasting_id += 1
            tastings.append({"tasting_id": tasting_id, "batch_id": bid, "taster": taster,
                             "rater_type": "brewer" if taster == "Brandon" else "guest",
                             "aroma": aroma, "flavor": flavor, "mouthfeel": mouthfeel,
                             "overall": overall, "would_brew_again": str(again).lower(),
                             "notes": note})

    for filename, rows in [("batches.csv", batches), ("batch_fermentables.csv", ferms),
                           ("batch_hops.csv", hops), ("tastings.csv", tastings),
                           ("batch_log.csv", log)]:
        with open(SEEDS / filename, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        print(f"wrote {len(rows):>3} rows -> warehouse/seeds/{filename}")


if __name__ == "__main__":
    main()
