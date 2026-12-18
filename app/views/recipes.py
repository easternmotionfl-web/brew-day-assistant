"""Recipes: build one from a style (with recommendations), or open and edit one of yours.

The draft hits the style's target gravity and bitterness on your measured efficiency; everything stays
editable, and the targets and style check update as you change the grain bill, hops or yeast.
"""

import tomllib
from pathlib import Path

import pandas as pd
import streamlit as st
from common import EQUIPMENT_DIR, data_dir, private_recipe_dir, recipe_files, start_batch_panel

from brewday import calcs
from brewday.builder import (draft_recipe, hop_role, load_fermentables, measured_efficiency, recipe_to_toml,
                             slugify, style_brief)
from brewday.history import load_history
from brewday.recipe import Fermentable, HopAddition, Recipe, Yeast, load_equipment, load_recipe
from brewday.reference import (compare_to_guide, load_hop_varieties, load_style_guides, load_style_links,
                               load_styles, load_yeasts)

SEEDS, WRITABLE = data_dir()
batches = load_history(SEEDS)
yeasts, hops, ferm_specs = load_yeasts(), load_hop_varieties(), load_fermentables()
guides, links = load_style_guides(), load_style_links()
families = load_styles()
style_family = {s: fam for fam, styles in families.items() for s in styles}
profiles = sorted(p.stem for p in EQUIPMENT_DIR.glob("*.toml"))
eff_measured = measured_efficiency(batches)
measured = [b for b in batches if b.actual_efficiency_pct]
last_volume = next((b.volume_into_fermenter_gal for b in reversed(batches) if b.volume_into_fermenter_gal), 5.0)
TIER_BADGE = {1: ":green[Proven for you]", 2: ":blue[Traditional]", 3: ":orange[Worth a try]"}
ROLE_BADGE = {"Bittering": ":red-badge[Bittering]", "Flavor / aroma": ":violet-badge[Flavor / aroma]",
              "Both": ":gray-badge[Bittering and flavor / aroma]"}


def hop_label(name: str) -> str:
    """A hop name with its traditional role, for pick lists."""
    role = hop_role(hops.get(name))
    return f"{name}  ·  {role}" if role else name


def ferm_label(name: str) -> str:
    spec = ferm_specs.get(name)
    return f"{name}  ·  {spec.category}" if spec else name

st.title("Recipes")
mode = st.segmented_control("Start from", ["A style", "One of my recipes"], default="A style", key="rb_mode") \
    or "A style"
ss = st.session_state
ss.setdefault("rb_ver", 0)


def load_into_editor(recipe: Recipe, profile: str, overrides: dict, source: Path | None = None):
    ss["rb"] = {"recipe": recipe, "profile": profile, "overrides": overrides, "source": source}
    ss["rb_ver"] += 1


if mode == "A style":
    style = st.selectbox("Style", [s for styles in families.values() for s in styles],
                         format_func=lambda s: f"{s}  ·  {style_family.get(s, '')}", key="rb_style")
    brief = style_brief(style, yeasts, hops, batches, ferm_specs, guides, links)

    with st.container(border=True):
        g = brief.guide
        st.markdown(f"**{g.label if g else style}**" + ("" if g else " (no published ranges)"))
        if g:
            rows = [{"": stat, "Range": compare_to_guide(g, {})[i].range_text,
                     "Target": "" if brief.targets[stat] is None else
                     (f"{brief.targets[stat]:.3f}" if stat in ("OG", "FG") else f"{brief.targets[stat]:.1f}")}
                    for i, stat in enumerate(("OG", "FG", "ABV", "IBU", "SRM"))]
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        p = brief.profile
        if p:
            st.caption(f"Mash {p.mash_temp_f:g}°F · boil {p.boil_min:g} min · ferment {p.ferment_temp_f:g}°F · "
                       f"{p.carb_volumes:g} vol CO₂")
            st.write(p.notes)
        if g and g.url:
            st.caption(f"[More about the style]({g.url})")

    t1, t2, t3 = st.tabs(["Fermentables", "Yeast", "Hops"])
    for tab, items, empty in ((t1, brief.fermentables, "No grain bill on file for this style."),
                              (t2, brief.yeasts, "No yeast in your reference list fits this style yet."),
                              (t3, brief.hops, "No hops in your reference list are matched to this style.")):
        with tab:
            if not items:
                st.caption(empty)
            if tab is t3 and items:
                st.caption("Role is how each hop is traditionally used: for bitterness (high alpha, added at "
                           "60 min), for flavor and aroma (late boil, whirlpool, dry hop), or both.")
            for s in items[:8]:
                role = ROLE_BADGE.get(hop_role(hops.get(s.name)), "") if tab is t3 else ""
                st.markdown(f"**{s.name}** · {TIER_BADGE.get(s.tier, '')} {role}  \n{s.reason}")

    with st.form("rb_draft"):
        st.markdown("**Draft a recipe**")
        c1, c2 = st.columns(2)
        name = c1.text_input("Name", value=f"My {style}")
        batch = c2.number_input("Into fermenter (gal)", min_value=1.0, max_value=15.0, value=float(last_volume),
                                step=0.1, format="%.2f")
        c3, c4 = st.columns(2)
        eff_default = eff_measured or load_equipment({"profile": profiles[0]}).efficiency if profiles else 0.7
        eff = c3.number_input("Efficiency (%)", min_value=30.0, max_value=95.0, value=round(eff_default * 100, 1),
                              step=0.5, help=f"Measured across your last {len(measured)} batches"
                              if eff_measured else "From the equipment profile")
        profile = c4.selectbox("Equipment", profiles,
                               index=profiles.index("clawhammer_biab_120v") if "clawhammer_biab_120v" in profiles else 0)
        style_malts = [n for n, _ in brief.grist if n in ferm_specs]
        ferm_opts = list(dict.fromkeys([s.name for s in brief.fermentables if s.name in ferm_specs]
                                       + sorted(ferm_specs)))
        malts = st.multiselect("Fermentables", ferm_opts, default=style_malts, format_func=ferm_label,
                               help="Starts with the style's typical grain bill. Malts you add get a typical "
                                    "starting share (crystal or specialty ~5%, roast ~3%, adjunct ~10%) and "
                                    "the base malt takes up the rest; you can fine-tune the pounds below.")
        yeast_opts = [s.name for s in brief.yeasts] + sorted(set(yeasts) - {s.name for s in brief.yeasts})
        yeast = st.selectbox("Yeast", yeast_opts)
        hop_opts = [s.name for s in brief.hops] + sorted(set(hops) - {s.name for s in brief.hops})
        c5, c6 = st.columns(2)
        bitter_default = draft_recipe(brief, name=name, batch_size_gal=batch, equipment=load_equipment(
            {"profile": profile}), efficiency=eff / 100, fermentables=ferm_specs, hops=hops, yeasts=yeasts).recipe
        bh = [h.name for h in bitter_default.hops if h.use == "boil" and h.minutes >= 60] or (
            hop_opts[:1] or ["Magnum"])
        bitter_opts = hop_opts + [b for b in bh if b not in hop_opts]
        bitter = c5.multiselect("Bittering hops", bitter_opts, default=bh, format_func=hop_label,
                                help="Two or more share the 60-minute bitterness evenly")
        aroma_default = list(dict.fromkeys(h.name for h in bitter_default.hops if h.use != "boil" or h.minutes < 60))
        aroma = c6.multiselect("Flavor / aroma hops", hop_opts, default=[a for a in aroma_default if a in hop_opts],
                               format_func=hop_label)
        if st.form_submit_button("Build draft", type="primary", width="stretch"):
            d = draft_recipe(brief, name=name, batch_size_gal=batch, equipment=load_equipment({"profile": profile}),
                             efficiency=eff / 100, fermentables=ferm_specs, hops=hops, yeasts=yeasts, yeast=yeast,
                             bittering_hops=bitter or None, aroma_hops=aroma or None,
                             fermentable_names=malts if malts != style_malts else None)
            load_into_editor(d.recipe, profile, {})
            ss["rb_notes"] = d.notes
else:
    files = {k: v for k, v in recipe_files().items()}
    if not files:
        st.info("No recipes yet.")
    else:
        pick = st.selectbox("Recipe", list(files), key="rb_pick")
        if st.button("Open", type="primary", key="rb_open"):
            path = files[pick]
            with open(path, "rb") as fh:
                eq = tomllib.load(fh).get("equipment", {})
            load_into_editor(load_recipe(path), eq.get("profile", profiles[0] if profiles else ""), eq, path)
            ss["rb_notes"] = []

# ---------------------------------------------------------------- editor
if "rb" in ss:
    rb, ver = ss["rb"], ss["rb_ver"]
    r: Recipe = rb["recipe"]
    st.divider()
    for n in ss.get("rb_notes", []):
        st.caption(n)

    c1, c2 = st.columns(2)
    name = c1.text_input("Recipe name", value=r.name, key=f"e_name_{ver}")
    all_styles = [s for styles in families.values() for s in styles]
    style = c2.selectbox("Style", all_styles if r.style in all_styles else [r.style] + all_styles,
                         index=(all_styles if r.style in all_styles else [r.style] + all_styles).index(r.style),
                         key=f"e_style_{ver}")
    c3, c4, c5 = st.columns(3)
    batch = c3.number_input("Into fermenter (gal)", 1.0, 15.0, float(r.batch_size_gal), 0.1, "%.2f", key=f"e_b_{ver}")
    eff = c4.number_input("Efficiency (%)", 30.0, 95.0, round(r.equipment.efficiency * 100, 1), 0.5,
                          key=f"e_eff_{ver}")
    carb = c5.number_input("CO₂ (vol)", 1.5, 4.5, float(r.carb_volumes), 0.1, key=f"e_carb_{ver}")
    c6, c7, c8, c9 = st.columns(4)
    mash_t = c6.number_input("Mash °F", 140.0, 165.0, float(r.mash_temp_f), 1.0, key=f"e_mt_{ver}")
    mash_m = c7.number_input("Mash min", 20.0, 120.0, float(r.mash_min), 5.0, key=f"e_mm_{ver}")
    boil = c8.number_input("Boil min", 15.0, 120.0, float(r.boil_min), 5.0, key=f"e_boil_{ver}")
    wp_t = c9.number_input("Whirlpool °F", 100.0, 212.0, float(r.whirlpool_temp_f), 1.0, key=f"e_wp_{ver}")

    st.markdown("**Fermentables**")
    ferm_df = st.data_editor(
        pd.DataFrame([{"name": f.name, "lbs": f.lbs, "ppg": f.ppg, "lovibond": f.lovibond, "mashed": f.mashed}
                      for f in r.fermentables]),
        num_rows="dynamic", width="stretch", key=f"e_ferm_{ver}", hide_index=True,
        column_config={
            "name": st.column_config.SelectboxColumn("Fermentable", options=sorted(
                set(ferm_specs) | {f.name for f in r.fermentables}), required=True),
            "lbs": st.column_config.NumberColumn("lb", min_value=0.0, step=0.05, format="%.2f"),
            "ppg": st.column_config.NumberColumn("PPG", help="Left blank: filled from the malt list"),
            "lovibond": st.column_config.NumberColumn("°L", help="Left blank: filled from the malt list"),
            "mashed": st.column_config.CheckboxColumn("Mashed", default=True)})
    st.markdown("**Hops**")
    hop_df = st.data_editor(
        pd.DataFrame([{"name": h.name, "oz": h.oz, "alpha_pct": h.alpha_pct, "use": h.use, "minutes": h.minutes}
                      for h in r.hops]),
        num_rows="dynamic", width="stretch", key=f"e_hops_{ver}", hide_index=True,
        column_config={
            "name": st.column_config.SelectboxColumn("Hop", options=sorted(set(hops) | {h.name for h in r.hops}),
                                                     required=True),
            "oz": st.column_config.NumberColumn("oz", min_value=0.0, step=0.05, format="%.2f"),
            "alpha_pct": st.column_config.NumberColumn("Alpha %", help="Blank: the hop's typical alpha"),
            "use": st.column_config.SelectboxColumn("Use", options=["boil", "whirlpool", "dry_hop"], default="boil"),
            "minutes": st.column_config.NumberColumn("Min / day", help="Boil or whirlpool minutes; dry hop: day")})
    yopts = sorted(set(yeasts) | {r.yeast.name})
    c10, c11 = st.columns([2, 1])
    yname = c10.selectbox("Yeast", yopts, index=yopts.index(r.yeast.name), key=f"e_y_{ver}")
    yspec = yeasts.get(yname)
    att_default = r.yeast.attenuation if yname == r.yeast.name else (
        (yspec.attenuation_low_pct + yspec.attenuation_high_pct) / 200 if yspec else 0.75)
    att = c11.number_input("Attenuation (%)", 50.0, 95.0, round(att_default * 100, 1), 0.5,
                           key=f"e_att_{ver}_{yname}")
    notes = st.text_area("Notes", value=r.notes, key=f"e_notes_{ver}", height=80)

    def num(v, default=None):
        return default if v is None or pd.isna(v) else float(v)

    ferms = []
    for row in ferm_df.to_dict("records"):
        if not row.get("name") or num(row.get("lbs"), 0) <= 0:
            continue
        spec = ferm_specs.get(row["name"])
        ferms.append(Fermentable(row["name"], num(row["lbs"]), num(row.get("ppg"), spec.ppg if spec else 36),
                                 num(row.get("lovibond"), spec.lovibond if spec else 2),
                                 bool(row.get("mashed")) if row.get("mashed") is not None
                                 else (spec.is_mashed if spec else True)))
    hop_adds = []
    for row in hop_df.to_dict("records"):
        if not row.get("name") or num(row.get("oz"), 0) <= 0:
            continue
        v = hops.get(row["name"])
        hop_adds.append(HopAddition(row["name"], num(row["oz"]),
                                    num(row.get("alpha_pct"), (v.alpha_typical_pct if v else None) or 10.0),
                                    row.get("use") or "boil", num(row.get("minutes"), 60)))
    overrides = {k: v for k, v in rb["overrides"].items() if k not in ("profile", "efficiency")}
    equipment = load_equipment({"profile": rb["profile"], **overrides, "efficiency": eff / 100}) if rb["profile"] \
        else r.equipment
    pitch = r.yeast.pitch_temp_f if yname == r.yeast.name else (
        min(max(66, yspec.temp_low_f), yspec.temp_high_f) if yspec else 66)
    recipe = Recipe(name=name, style=style, batch_size_gal=batch, boil_min=boil, mash_temp_f=mash_t,
                    mash_min=mash_m, fermentables=ferms, hops=hop_adds,
                    yeast=Yeast(yname, att / 100, pitch, r.yeast.ferment_temp_f if yname == r.yeast.name else pitch),
                    equipment=equipment, carb_volumes=carb, notes=notes, whirlpool_temp_f=wp_t)

    # Live targets vs. the style
    st.markdown("**Targets**")
    if ferms:
        values = {"OG": recipe.target_og, "FG": recipe.target_fg, "ABV": recipe.target_abv,
                  "IBU": recipe.target_ibu, "SRM": recipe.target_srm}
        entries = [e for e in (guides.get((src, gid)) for src, gid in links.get(style, {}).items()) if e]
        entry = sorted(entries, key=lambda e: e.source != "BJCP")[0] if entries else None
        checks = {c.stat: c for c in compare_to_guide(entry, {k: round(v, 3) for k, v in values.items()})} \
            if entry else {}
        cols = st.columns(5)
        for col, (stat, v) in zip(cols, values.items()):
            c = checks.get(stat)
            shown = f"{v:.3f}" if stat in ("OG", "FG") else (f"{v:.1f}%" if stat == "ABV" else f"{v:.0f}")
            col.metric(stat, shown)
            if c and c.status:
                col.caption({"within": ":green[in range]", "below": ":orange[below]",
                             "above": ":orange[above]"}[c.status] + f"  \n{c.range_text}")
        w = recipe.water()
        st.caption(f"Water {w['total_water_gal']} gal → pre-boil {w['pre_boil_gal']} gal → "
                   f"{w['into_fermenter_gal']} gal into the fermenter"
                   + (f" · mash fills {w['mash_volume_gal']} of {w['kettle_capacity_gal']} gal"
                      if 'mash_volume_gal' in w else "")
                   + (f" · vs {entry.label}" if entry else ""))
    else:
        st.caption("Add fermentables to see the targets.")

    if ferms:
        start_batch_panel(recipe, f"rb_batch_{ver}")

    # Save / download
    toml_text = recipe_to_toml(recipe, rb["profile"] or None, overrides)
    source = rb.get("source")
    # An opened recipe of yours saves back to its own file unless you rename it; samples save as a new copy.
    if source and source.parent == private_recipe_dir() and name == r.name:
        target = source
    else:
        target = private_recipe_dir() / f"{slugify(name)}.toml"
    st.download_button("Download .toml", toml_text, file_name=target.name, width="stretch",
                       key=f"e_dl_{ver}")
    if not WRITABLE:
        st.info("Demo mode on sample data: download the recipe instead of saving it.")
    else:
        exists = target.exists()
        replace = st.checkbox(f"Replace {target.name} (its comments won't be kept)", key=f"e_rep_{ver}") \
            if exists else True
        if st.button("Save to my recipes", type="primary", width="stretch", key="rb_save",
                     disabled=not ferms):
            if exists and not replace:
                st.warning(f"{target.name} already exists. Rename the recipe, or tick Replace.")
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(toml_text)
                st.success(f"Saved {target.name}. It's in Brew day now.")
