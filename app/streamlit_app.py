"""Brew Day Assistant app: Home, Log entry, Brew day, Recipes, Rate (guests get Rate only, via QR code).

    make app DATA=private      # your real batches (saved to warehouse/seeds_private/)
    make app                   # sample data, read-only demo

Open the "Network URL" Streamlit prints on your phone (same Wi-Fi). Saving goes through
brewday.logbook, so entries pass the same checks as the warehouse tests.
"""

import sys
from pathlib import Path

import streamlit as st

APP_DIR = Path(__file__).resolve().parent
# Screens import `common`; `brewday` comes from src/ so the app runs even if the package isn't installed.
for path in (APP_DIR.parent / "src", APP_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

st.set_page_config(page_title="Brew Day", layout="centered")
# Hide the multiselect "Clear all" x: it sits right next to the dropdown arrow, so one mis-tap wiped every
# pick. Each chip keeps its own x, so items are still removed one at a time, on purpose.
st.markdown("<style>.block-container{padding-top:2.5rem;max-width:600px}"
            '[data-testid="stMultiSelect"] [aria-label="Clear all"]{display:none}</style>',
            unsafe_allow_html=True)

# Guest mode: the QR code at the tap opens /rate?guest=1, which shows the rating form and nothing else
# (no navigation to the log, recipes or brew day). It lasts for that browser session.
if st.query_params.get("guest") == "1":
    st.session_state["guest_mode"] = True
rate = st.Page("views/rate.py", title="Rate", icon=":material/star:", url_path="rate")
if st.session_state.get("guest_mode"):
    page = st.navigation([rate], position="hidden")
else:
    page = st.navigation([
        st.Page("views/home.py", title="Home", icon=":material/home:", default=True),
        st.Page("views/log.py", title="Log entry", icon=":material/edit_note:"),
        st.Page("views/brew_day.py", title="Brew day", icon=":material/timer:"),
        st.Page("views/recipes.py", title="Recipes", icon=":material/menu_book:"),
        rate,
    ], position="top")
page.run()
