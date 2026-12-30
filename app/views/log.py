"""Log entry: gravity readings, brew-day volumes, dry hops, additions, temps, transfers, packaging, notes."""

import csv
import os
import subprocess
from collections import defaultdict
from datetime import date, datetime

import streamlit as st
from common import data_dir, status_line

from brewday.kegging import PACKAGE_TYPES, carb_plan

from brewday import calcs, logbook
from brewday.cli import WAREHOUSE
from brewday.history import LogEntry, load_history
from brewday.reference import load_hop_varieties

TYPES = {"Gravity": "gravity", "Volume": "volume", "Dry hop": "dry_hop", "Addition": "addition", "Temp": "temperature",
         "Transfer": "transfer", "Package": "package", "On tap": "tapped", "Note": "note"}

SEEDS, WRITABLE = data_dir()
batches = load_history(SEEDS)
if not batches:
    st.error(f"No batches found in {SEEDS}.")
    st.stop()
hop_varieties = load_hop_varieties()
hop_names = set(hop_varieties)

in_progress = [b for b in batches if b.tapped_date is None]
default_batch = (in_progress or batches)[-1]
preselect = st.session_state.pop("preselect_batch", None)
default_batch = next((b for b in batches if b.batch_id == preselect), default_batch)
labels = {f"#{b.batch_id} {b.name}": b for b in reversed(batches)}

st.title("Log entry")
if not WRITABLE:
    st.info("Demo mode on sample data: entries are checked but not saved.")
if msg := st.session_state.pop("flash", None):
    st.success(msg)

if preselect is not None:
    st.session_state["batch"] = next(k for k, v in labels.items() if v is default_batch)
choice = st.selectbox("Batch", list(labels), index=list(labels.values()).index(default_batch), key="batch")
batch = labels[choice]
st.caption(f"{batch.style} · brewed {batch.brew_date:%a %m/%d} · {status_line(batch)}")

c1, c2 = st.columns(2)
log_date = c1.date_input("Date", value=max(date.today(), batch.brew_date), min_value=batch.brew_date,
                         key="log_date")
log_time = c2.time_input("Time", value=datetime.now().time().replace(second=0, microsecond=0),
                         step=60, key="log_time")
st.caption(f"Day {(log_date - batch.brew_date).days}")

type_label = st.pills("What happened?", list(TYPES), default="Gravity", key="entry_type") or "Gravity"
entry_type = TYPES[type_label]

item = amount = unit = gravity = temp_f = None
options: dict = {}
readings = [d for d in batch.timeline() if d.gravity is not None]

if entry_type == "gravity":
    gravity = st.number_input("Gravity", min_value=0.990, max_value=1.200, step=0.001, format="%.3f",
                              value=readings[-1].gravity if readings else 1.050, key="gravity")
    label = st.pills("Label (optional)", ["OG", "FG", "pre-boil"], key="gravity_label")
    item = label
    temp_f = st.number_input("Temp °F (optional)", value=None, step=1.0, format="%g", key="temp_g")
    if label in ("OG", "FG"):
        options["sync_gravity"] = st.checkbox(f"Also set as the batch's measured {label}", value=True)
    og = gravity if label == "OG" else batch.actual_og
    if og and label != "pre-boil" and og > 1.0:
        att = 100 * (og - gravity) / (og - 1.0)
        prev = [d for d in readings if d.log_date < log_date]
        note = ""
        if prev and abs(prev[-1].gravity - gravity) < 0.0005:
            note = f" Same as {prev[-1].log_date:%m/%d}: ready to keg."
        elif prev:
            note = f" Down {round((prev[-1].gravity - gravity) * 1000)} pts since {prev[-1].log_date:%m/%d}."
        st.caption(f"{att:.0f}% attenuated from OG {og:.3f}.{note}")

elif entry_type == "volume":
    item = st.pills("Which volume?", list(logbook.VOLUME_POINTS), default="into fermenter", key="vol_point") \
        or "into fermenter"
    amount = st.number_input("Gallons", min_value=0.0, max_value=20.0, value=None, step=0.05, format="%.2f",
                             key="vol_gal")
    if item == "into fermenter":
        options["sync_volume"] = st.checkbox("Also set as the batch's volume into the fermenter", value=True)
        if amount and batch.actual_og and batch.fermentables:
            eff = 100 * calcs.brewhouse_efficiency(batch.fermentables, batch.actual_og, amount)
            st.caption(f"With OG {batch.actual_og:.3f} that's {eff:.0f}% brewhouse efficiency.")
    st.caption("Log water in, pre-boil, post-boil and into fermenter on brew day: they calibrate your "
               "equipment's losses and efficiency.")

elif entry_type == "dry_hop":
    batch_hops = list(dict.fromkeys(h.hop for h in batch.hop_additions))
    names = batch_hops + sorted(hop_names - set(batch_hops))
    planned = [h.hop for h in batch.hop_additions if h.use == "dry_hop"]
    picked = st.multiselect("Hops", names, default=list(dict.fromkeys(planned)) or None, key="hops",
                            accept_new_options=True,
                            help="Pick every variety going in together; each gets its own amount.")
    oz_default = {h.hop: h.oz for h in batch.hop_additions if h.use == "dry_hop"}
    dry_hops = []
    cols = st.columns(min(len(picked), 3) or 1)
    for i, hop in enumerate(picked):
        oz = cols[i % len(cols)].number_input(f"{hop} (oz)", min_value=0.0, value=float(oz_default.get(hop, 1.0)),
                                              step=0.25, format="%g", key=f"hop_oz_{hop}")
        dry_hops.append((hop, oz))
    if len(dry_hops) > 1:
        st.caption(f"Total {sum(oz or 0 for _, oz in dry_hops):g} oz across {len(dry_hops)} hops, "
                   "saved as one line per hop at the same time.")
    temp_f = st.number_input("Temp °F (optional)", value=None, step=1.0, format="%g", key="temp_d")
    unscheduled = [h for h in picked if h not in planned]
    if picked and not unscheduled:
        st.caption("Already in this batch's hop schedule.")
    elif unscheduled and st.checkbox(f"Add {', '.join(unscheduled)} to the hop schedule (used for hop stats)",
                                     value=True):
        options["schedule_days"] = st.number_input("Days in contact", min_value=1.0, value=4.0, step=1.0,
                                                   format="%g")

elif entry_type == "addition":
    item = st.text_input("What did you add?", placeholder="Coffee beans, fruit, gelatin…", key="add_item")
    c1, c2 = st.columns(2)
    amount = c1.number_input("Amount", value=None, min_value=0.0, step=0.5, format="%g", key="add_amount")
    unit = c2.text_input("Unit", value="oz", key="add_unit")
    temp_f = st.number_input("Temp °F (optional)", value=None, step=1.0, format="%g", key="temp_a")

elif entry_type == "temperature":
    temp_f = st.number_input("New temperature °F", value=None, step=1.0, format="%g", key="temp_t")

elif entry_type == "transfer":
    item = st.text_input("Transferred to", value="secondary", key="transfer_to")

elif entry_type == "package":
    item = st.pills("Packaged into", list(PACKAGE_TYPES), default="keg", key="package_into") or "keg"
    c1, c2 = st.columns(2)
    temp_f = c1.number_input("Fridge / keezer °F", value=float(batch.fridge_temp_f or 38), step=1.0, format="%g",
                             key="package_temp", help="Where it's carbonating; sets the regulator pressure.")
    amount = c2.number_input("Gallons packaged (optional)", value=None, min_value=0.0, max_value=20.0, step=0.25,
                             format="%g", key="package_gal")
    options["set_keg_date"] = st.checkbox("Set the batch's package date, type and gallons", value=True)
    plan = carb_plan(batch.style, log_date, item, temp_f, amount or batch.volume_into_fermenter_gal)
    with st.container(border=True):
        st.markdown(f"**{batch.style}: carbonation and serving**")
        st.markdown("\n".join(f"- {line}" for line in plan.lines()))
        if plan.tip:
            st.caption(f"Tip: {plan.tip}")

elif entry_type == "tapped":
    st.caption("Out for sharing: on tap, or opened for friends and family. Home lists it under On tap and "
               "guests can rate it from the QR code.")
    options["set_tapped_date"] = st.checkbox("Set this as the batch's tapped date", value=True)

notes = st.text_area("Note" if entry_type == "note" else "Notes (optional)",
                     placeholder="Krausen falling, smells like mango…", key="notes", height=90)

entry = logbook.NewEntry(batch_id=batch.batch_id, log_date=log_date, entry_type=entry_type,
                         log_time=log_time.strftime("%H:%M") if log_time else None, item=item,
                         amount=amount, unit=unit, gravity=gravity, temp_f=temp_f, notes=notes)
if entry_type == "dry_hop":
    hop_entries, errors = logbook.dry_hop_entries(batch.batch_id, log_date, dry_hops, SEEDS, log_time=entry.log_time,
                                                  temp_f=temp_f, notes=notes, hop_names=hop_names)
    warnings = list(dict.fromkeys(w for e in hop_entries for w in logbook.validate(e, SEEDS, hop_names)[1]))
else:
    errors, warnings = logbook.validate(entry, SEEDS, hop_names)
for w in warnings:
    st.warning(w)

if st.button("Save entry", type="primary", width="stretch", key="save"):
    if errors:
        for e in errors:
            st.error(e)
    elif not WRITABLE:
        rows = [logbook.entry_row(e) for e in hop_entries] if entry_type == "dry_hop" else [logbook.entry_row(entry)]
        st.info("Demo mode, not saved. " + ("These rows" if len(rows) > 1 else "This row") + " would be added:\n\n"
                + "\n\n".join(",".join(str(v) for v in r.values()) for r in rows))
    elif entry_type == "dry_hop":
        result = logbook.save_dry_hops(batch.batch_id, log_date, dry_hops, SEEDS, log_time=entry.log_time,
                                       temp_f=temp_f, notes=notes, hop_names=hop_names, **options)
        st.session_state["flash"] = "  \n".join(result.changes)
        st.rerun()
    else:
        result = logbook.save_entry(entry, SEEDS, hop_names=hop_names, **options)
        st.session_state["flash"] = "  \n".join(result.changes)
        st.rerun()

st.divider()
st.subheader("Timeline")
by_day = defaultdict(list)
for e in batch.log:
    by_day[e.log_date].append(e)
for d in reversed(batch.timeline()):
    stats = []
    if d.attenuation_so_far_pct is not None and d.points_dropped is not None:
        stats.append(f"{d.attenuation_so_far_pct:.0f}% attenuated")
        stats.append("stable" if d.is_stable else f"down {d.points_dropped:.0f} pts")
    header = f"**Day {d.day_number}** · {d.log_date:%a %m/%d}" + (f" · {', '.join(stats)}" if stats else "")
    lines = [f"- {(e.log_time + ' ') if e.log_time else ''}{e.text}"
             for e in sorted(by_day[d.log_date], key=LogEntry.sort_key)]
    st.markdown(header + "\n" + "\n".join(lines))
if not batch.log:
    st.caption("Nothing logged yet.")

if WRITABLE and batch.log:
    with st.expander("Fix a mistake"):
        with open(SEEDS / "batch_log.csv", newline="") as fh:
            raw = [r for r in csv.DictReader(fh) if r["batch_id"] == str(batch.batch_id)]
        by_label = {}
        for r in reversed(raw):
            e = LogEntry(date.fromisoformat(r["log_date"]), r["entry_type"], r["item"] or None,
                         float(r["amount"]) if r["amount"] else None, r["unit"] or None,
                         float(r["gravity"]) if r["gravity"] else None,
                         float(r["temp_f"]) if r["temp_f"] else None, r["notes"] or None, r.get("log_time") or None)
            label = f"{e.log_date:%m/%d} {(e.log_time or '').strip()} · {e.text}".replace("  ", " ")
            while label in by_label:
                label += " "
            by_label[label] = r
        # Keys change whenever the entries do, so the picker starts on the newest entry and a stale
        # selection (or a ticked confirmation) never carries over to a different entry.
        version = f"{batch.batch_id}_{len(raw)}_{hash(tuple(tuple(r.values()) for r in raw)) & 0xffffff}"
        pick = st.selectbox("Entry (newest first)", list(by_label), index=0, key=f"fix_pick_{version}")
        sure = st.checkbox("Yes, delete this entry", key=f"fix_sure_{version}_{hash(pick) & 0xffffff}")
        st.caption("Deleting removes the log entry only; anything it set on the batch (OG, keg date, volume) "
                   "stays. Log the corrected entry afterwards.")
        if st.button("Delete entry", disabled=not sure, key="fix_delete"):
            logbook.delete_entry(SEEDS, by_label[pick])
            st.session_state["flash"] = f"Deleted: {pick.strip()}"
            st.rerun()

if WRITABLE:
    with st.expander("Warehouse"):
        st.caption("The app reads the CSVs directly. Rebuild to update the DuckDB marts and dashboards.")
        if st.button("Rebuild warehouse", key="rebuild"):
            env = dict(os.environ, BREWDAY_SEEDS=str(SEEDS))
            env.setdefault("BREWDAY_DB", "brewday_private.duckdb" if SEEDS.name == "seeds_private"
                           else "brewday.duckdb")
            with st.spinner("Running dbt build…"):
                run = subprocess.run(["dbt", "build", "--profiles-dir", ".", "--full-refresh"],
                                     cwd=WAREHOUSE, env=env, capture_output=True, text=True)
            done = [ln for ln in run.stdout.splitlines() if "Done." in ln]
            (st.success if run.returncode == 0 else st.error)(done[-1] if done else run.stdout[-2000:])
