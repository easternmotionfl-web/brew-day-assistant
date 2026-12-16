"""Brew Day Assistant: log fermentation entries from your phone.

    make app DATA=private      # your real batches, saved to warehouse/seeds_private/
    make app                   # sample data, read-only demo

Open the "Network URL" Streamlit prints on your phone (same Wi-Fi). All saving goes through
brewday.logbook, so entries pass the same checks as the warehouse tests.
"""

from __future__ import annotations

import os
import subprocess
from collections import defaultdict
from datetime import date, datetime

import streamlit as st

from brewday import logbook
from brewday.cli import DEFAULT_SEEDS, WAREHOUSE, default_history_dir
from brewday.history import LogEntry, load_history
from brewday.reference import load_hop_varieties

SEEDS = default_history_dir()
WRITABLE = SEEDS.resolve() != DEFAULT_SEEDS.resolve() or os.environ.get("BREWDAY_APP_WRITE") == "1"
TYPES = {"Gravity": "gravity", "Dry hop": "dry_hop", "Addition": "addition", "Temp": "temperature",
         "Transfer": "transfer", "Package": "package", "Note": "note"}

st.set_page_config(page_title="Brew Day: log", layout="centered")
st.markdown("<style>.block-container{padding-top:1.5rem;max-width:560px}</style>", unsafe_allow_html=True)


def status_line(b) -> str:
    """Where fermentation stands, from the log (same rules as `brewday log`)."""
    days = [d for d in b.timeline() if d.gravity is not None]
    if not days:
        return "No gravity readings yet."
    last = days[-1]
    att = f", {last.attenuation_so_far_pct:.0f}% attenuated" if last.attenuation_so_far_pct is not None else ""
    if b.actual_fg is not None:
        return f"Finished at {b.actual_fg:.3f}."
    if last.is_stable:
        return f"Stable at {last.gravity:.3f}{att}: ready to keg."
    return f"Latest {last.gravity:.3f} on {last.log_date:%m/%d}{att}. Package once two readings match."


batches = load_history(SEEDS)
if not batches:
    st.error(f"No batches found in {SEEDS}.")
    st.stop()
hop_varieties = load_hop_varieties()
hop_names = set(hop_varieties)

in_progress = [b for b in batches if b.volume_packaged_gal is None]
default_batch = (in_progress or batches)[-1]
labels = {f"#{b.batch_id} {b.name}": b for b in reversed(batches)}

st.title("Log entry")
if not WRITABLE:
    st.info("Demo mode on sample data: entries are checked but not saved.")
if msg := st.session_state.pop("flash", None):
    st.success(msg)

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

elif entry_type == "dry_hop":
    batch_hops = list(dict.fromkeys(h.hop for h in batch.hop_additions))
    names = batch_hops + sorted(hop_names - set(batch_hops))
    item = st.selectbox("Hop", names, key="hop", accept_new_options=True)
    amount = st.number_input("Amount (oz)", min_value=0.0, value=1.0, step=0.25, format="%g", key="hop_oz")
    temp_f = st.number_input("Temp °F (optional)", value=None, step=1.0, format="%g", key="temp_d")
    scheduled = any(h.hop == item and h.use == "dry_hop" for h in batch.hop_additions)
    if scheduled:
        st.caption("Already in this batch's hop schedule.")
    elif st.checkbox("Add to the hop schedule (used for hop stats)", value=True):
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
    item = st.pills("Packaged into", ["keg", "bottle"], default="keg", key="package_into")
    options["set_keg_date"] = st.checkbox("Set this as the batch's keg date", value=True)

notes = st.text_area("Note" if entry_type == "note" else "Notes (optional)",
                     placeholder="Krausen falling, smells like mango…", key="notes", height=90)

entry = logbook.NewEntry(batch_id=batch.batch_id, log_date=log_date, entry_type=entry_type,
                         log_time=log_time.strftime("%H:%M") if log_time else None, item=item,
                         amount=amount, unit=unit, gravity=gravity, temp_f=temp_f, notes=notes)
errors, warnings = logbook.validate(entry, SEEDS, hop_names)
for w in warnings:
    st.warning(w)

if st.button("Save entry", type="primary", use_container_width=True, key="save"):
    if errors:
        for e in errors:
            st.error(e)
    elif not WRITABLE:
        st.info("Demo mode, not saved. This row would be added:\n\n"
                + ",".join(str(v) for v in logbook.entry_row(entry).values()))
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
