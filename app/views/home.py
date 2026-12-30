"""Home: what's fermenting, what's on tap, what to brew next."""

from datetime import date

import streamlit as st
from common import PACKAGED_STAGES, STAGE_LABELS, carb_plan_for, data_dir, status_line

from brewday.cli import _style_tags
from brewday import logbook
from brewday.history import load_history
from brewday.summary import brewery_summary
from brewday.recommend import recommend
from brewday.reference import load_hop_varieties, load_style_guides, load_style_links, load_yeasts

SEEDS, WRITABLE = data_dir()
batches = load_history(SEEDS)
summary = brewery_summary(batches, SEEDS)
st.caption(f"{date.today():%A, %b %-d}" + ("" if WRITABLE else " · demo on sample data"))
st.title(summary.name)
with st.container(border=True):
    c1, c2, c3 = st.columns(3)
    c1.metric("Beers brewed", summary.beers_brewed)
    c2.metric("Beers rated", summary.beers_rated)
    c3.metric("Avg rating", f"{summary.average_rating:.1f}/5" if summary.average_rating is not None else "—")

in_progress = [b for b in batches if b.stage not in PACKAGED_STAGES]
for b in reversed(in_progress):
    with st.container(border=True):
        day = (date.today() - b.brew_date).days
        st.markdown(f":orange[**{STAGE_LABELS[b.stage].upper()} · DAY {day}**]")
        st.subheader(b.name, anchor=False)
        st.caption(f"{b.yeast} · brewed {b.brew_date:%m/%d}")
        c1, c2, c3 = st.columns(3)
        c1.metric("OG", f"{b.actual_og:.3f}" if b.actual_og else "—")
        c2.metric("Latest", f"{b.latest_gravity:.3f}" if b.latest_gravity else "—")
        readings = [d for d in b.timeline() if d.gravity is not None]
        att = readings[-1].attenuation_so_far_pct if readings else None
        c3.metric("Attenuation", f"{att:.0f}%" if att is not None else "—")
        st.write(status_line(b))
        if st.button("Log entry", key=f"log_{b.batch_id}", type="primary", width="stretch"):
            st.session_state["preselect_batch"] = b.batch_id
            st.switch_page("views/log.py")
if not in_progress:
    st.info("Nothing fermenting. Time to brew?")

if msg := st.session_state.pop("home_flash", None):
    st.success(msg)

# Packaged, not on tap yet: carbonation plan, ready and best-by dates, the style's tip.
for b in reversed([b for b in batches if b.stage in ("conditioning", "ready to tap")]):
    plan = carb_plan_for(b)
    with st.container(border=True):
        days_in = (date.today() - b.keg_date).days
        st.markdown(f":blue[**{STAGE_LABELS[b.stage].upper()} · DAY {days_in} IN THE {(b.package_type or 'keg').upper()}**]")
        st.subheader(b.name, anchor=False)
        c1, c2, c3 = st.columns(3)
        c1.metric("CO₂ target", f"{plan.volumes_co2:g} vol")
        c2.metric("Serve at" if plan.package_type != "bottle" else "Priming",
                  f"{plan.serve_psi:g} psi" if plan.package_type != "bottle"
                  else (f"{plan.priming_sugar_oz:g} oz" if plan.priming_sugar_oz else "—"))
        c3.metric("Ready", f"{plan.ready_on:%m/%d}")
        st.write(status_line(b))
        st.caption("  \n".join(plan.lines()[:-1] + ([f"Tip: {plan.tip}"] if plan.tip else [])))
        if WRITABLE and st.button("On tap today", key=f"tap_{b.batch_id}", type="primary", width="stretch",
                                  help="Logs an On tap entry and sets the batch's tapped date."):
            result = logbook.save_entry(logbook.NewEntry(b.batch_id, date.today(), "tapped"), SEEDS)
            st.session_state["home_flash"] = "  \n".join(result.changes)
            st.rerun()

on_tap = [b for b in batches if b.stage == "on tap"][-4:]
if on_tap:
    st.markdown("#### On tap")
    for b in reversed(on_tap):
        abv = f"{b.abv:.1f}%" if b.abv is not None else "ABV —"
        rating = f" · rated {b.overall:.1f}/5" if b.overall is not None else ""
        if b.guest_count:
            rating += f" ({b.guest_count} guest rating{'s' if b.guest_count > 1 else ''})"
        when = ""
        if b.drink_by_date:
            when = (f"  \n:orange[Past its best-by date ({b.drink_by_date:%m/%d})]" if b.drink_by_date < date.today()
                    else f"  \nBest by {b.drink_by_date:%a %m/%d}")
        st.markdown(f"**{b.name}**  \n{b.style} · {abv}{rating}{when}")

recs = recommend(batches, hop_varieties=load_hop_varieties(), yeasts=load_yeasts(),
                 style_tags=_style_tags(load_style_guides(), load_style_links()))
ideas = [r for r in recs if r.kind in ("rebrew", "new_style", "stretch")][:2]
tips = [r for r in recs if r.kind in ("equipment", "process")][:2]
if ideas:
    st.markdown("#### Brew next")
    for r in ideas:
        with st.container(border=True):
            st.markdown(f"**{r.title}**")
            st.caption(r.reason)
for r in tips:
    st.caption(f"Tip: {r.title}. {r.reason}")
