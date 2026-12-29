"""Home: what's fermenting, what's on tap, what to brew next."""

from datetime import date

import streamlit as st
from common import STAGE_LABELS, data_dir, status_line

from brewday.cli import _style_tags
from brewday.history import load_history
from brewday.recommend import recommend
from brewday.reference import load_hop_varieties, load_style_guides, load_style_links, load_yeasts

SEEDS, WRITABLE = data_dir()
batches = load_history(SEEDS)
st.caption(f"{date.today():%A, %b %-d}" + ("" if WRITABLE else " · demo on sample data"))
st.title("Brew Day")

in_progress = [b for b in batches if b.stage != "packaged"]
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

on_tap = [b for b in batches if b.stage == "packaged"][-3:]
if on_tap:
    st.markdown("#### On tap")
    for b in reversed(on_tap):
        abv = f"{b.abv:.1f}%" if b.abv is not None else "ABV —"
        rating = f" · rated {b.overall:.1f}/5" if b.overall is not None else ""
        if b.guest_count:
            rating += f" ({b.guest_count} guest rating{'s' if b.guest_count > 1 else ''})"
        st.markdown(f"**{b.name}**  \n{b.style} · {abv}{rating}")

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
