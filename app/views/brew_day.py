"""Brew day: the recipe's timed plan with a running clock, current step and next alert.

The start time lives in the page URL (?start=...), so locking the phone or reloading keeps the timer.
"""

import time
from datetime import datetime, timedelta

import streamlit as st
from common import recipe_files, start_batch_panel

from brewday.plan import after_brew_day, build_plan, progress
from brewday.recipe import load_recipe

files = recipe_files()
if not files:
    st.error("No recipes found in recipes/ or recipes_private/.")
    st.stop()

qp = st.query_params
# Switching screens drops the URL parameters; put the running timer back from this session.
if "start" not in qp and "brew_timer" in st.session_state:
    qp.update(st.session_state["brew_timer"])
labels = list(files)
default = next((i for i, k in enumerate(labels) if files[k].stem == qp.get("recipe")), 0)
choice = st.selectbox("Recipe", labels, index=default, key="recipe")
recipe = load_recipe(files[choice])
stem = files[choice].stem
ours = qp.get("recipe") == stem   # URL settings belong to this recipe

if recipe.whirlpool_min is not None:
    with st.expander("Today's adjustments"):
        c1, c2 = st.columns(2)
        wp_min = c1.number_input("Whirlpool (min)", min_value=0, max_value=180, step=5,
                                 value=int(float(qp["wp_min"])) if ours and "wp_min" in qp else int(recipe.whirlpool_min),
                                 key=f"wp_min_{stem}")
        wp_temp = c2.number_input("Whirlpool temp (°F)", min_value=100, max_value=212, step=1,
                                  value=int(float(qp["wp_temp"])) if ours and "wp_temp" in qp
                                  else int(recipe.whirlpool_temp_f),
                                  key=f"wp_temp_{stem}")
        st.caption(f"Recipe: {recipe.whirlpool_min:g} min at {recipe.whirlpool_temp_f:g}°F. "
                   "Changes apply to today's plan only; the recipe file stays as it is.")
    changed = wp_min != recipe.whirlpool_min or wp_temp != recipe.whirlpool_temp_f
    if changed:
        qp["recipe"] = stem
        qp["wp_min"], qp["wp_temp"] = str(wp_min), str(wp_temp)
    else:
        for k in ("wp_min", "wp_temp"):
            if k in qp:
                del qp[k]
    if "brew_timer" in st.session_state and ours:
        st.session_state["brew_timer"] = dict(qp)
    recipe = recipe.with_whirlpool(minutes=wp_min, temp_f=wp_temp)

steps = build_plan(recipe)
w = recipe.water()

st.title(recipe.name)
st.caption(f"{recipe.style} on {recipe.equipment.name} · OG {recipe.target_og:.3f} · FG {recipe.target_fg:.3f} · "
           f"ABV {recipe.target_abv:.1f}% · IBU {recipe.target_ibu:.0f} · {w['total_water_gal']} gal water")
if recipe.source:
    st.caption(f"Recipe from [{recipe.source}]({recipe.source_url})" if recipe.source_url
               else f"Recipe from {recipe.source}")

start_ts = float(qp["start"]) if "start" in qp and qp.get("recipe") == files[choice].stem else None

if start_ts is None:
    total = max(s.start_min + s.duration_min for s in steps)
    st.write(f"About {total // 60} h {total % 60:02d} min from heating water to pitching yeast.")
    st.markdown("\n".join(f"- `+{s.clock}` {s.title}{' ⏰' if s.alert else ''}" for s in steps))
    if st.button("Start brew day", type="primary", width="stretch", key="start"):
        qp["recipe"] = files[choice].stem
        qp["start"] = str(int(time.time()))
        st.session_state["brew_timer"] = dict(qp)
        st.rerun()
else:
    c1, c2, c3 = st.columns(3)
    if c1.button("−5 min", width="stretch", key="back5"):
        qp["start"] = str(int(start_ts + 300))
        st.session_state["brew_timer"] = dict(qp)
        st.rerun()
    if c2.button("+5 min", width="stretch", key="fwd5"):
        qp["start"] = str(int(start_ts - 300))
        st.session_state["brew_timer"] = dict(qp)
        st.rerun()
    if c3.button("Reset", width="stretch", key="reset"):
        del qp["start"]
        st.session_state.pop("brew_timer", None)
        st.rerun()

    @st.fragment(run_every=1)
    def clock():
        elapsed_s = max(0.0, time.time() - start_ts)
        p = progress(steps, elapsed_s / 60)
        h, rem = divmod(int(elapsed_s), 3600)
        m, s = divmod(rem, 60)
        with st.container(border=True):
            st.markdown(f"<div style='font-size:64px;font-weight:600;text-align:center;line-height:1.1'>"
                        f"{h}:{m:02d}:{s:02d}</div>"
                        f"<div style='text-align:center;opacity:.75'>since start</div>", unsafe_allow_html=True)
            if p.finished:
                st.success("All steps done. Log your OG and volume, then pitch.")
            elif p.current:
                left = p.current.start_min + p.current.duration_min - elapsed_s / 60
                st.markdown(f"**Now: {p.current.title}** ({int(left)} min left)")
                if p.current.detail:
                    st.caption(p.current.detail)
            if p.next_alert:
                hrs, rem = divmod(int(p.next_alert_in_min * 60), 3600)
                mins, secs = divmod(rem, 60)
                wait = f"{hrs}:{mins:02d}:{secs:02d}" if hrs else f"{mins}:{secs:02d}"
                st.warning(f"Next in {wait}: {p.next_alert.title}", icon=":material/alarm:")
        started = datetime.fromtimestamp(start_ts)
        lines = []
        for step, done in zip(steps, p.done):
            at = (started + timedelta(minutes=step.start_min)).strftime("%-I:%M%p").lower()
            mark = "~~" if done else ("**" if step is p.current else "")
            alarm = " ⏰" if step.alert else ""
            lines.append(f"- `{at}` {mark}{step.title}{mark}{alarm}")
        st.markdown("\n".join(lines))

    clock()

start_batch_panel(recipe, "bd_batch")

with st.expander("After brew day"):
    st.markdown("\n".join(f"- {line}" for line in after_brew_day(recipe)))
    st.caption("The app can't create a new batch yet: add its row to batches.csv (or send the recipe "
               "sheet in chat), then log OG, pre-boil and volume in Log entry.")
