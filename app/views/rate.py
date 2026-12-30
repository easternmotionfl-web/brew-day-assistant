"""Rate: brewer and guest ratings, scored 1-5.

Guests scan a QR code at the tap. It opens this screen in guest mode (?guest=1): the rating form and
nothing else from the app. You see the same form with a Brewer / Guest choice, every beer's brewer,
guest and blended scores, and the QR code to print.
"""

import io
import socket

import streamlit as st
from common import data_dir

from brewday.history import load_history
from brewday.ratings import Rating, guest_weight, save_rating, validate_rating

SEEDS, WRITABLE = data_dir()
batches = load_history(SEEDS)
ss = st.session_state
guest = bool(ss.get("guest_mode"))
ss.setdefault("rate_ver", 0)
SCORES = [x / 2 for x in range(2, 11)]          # 1, 1.5, ... 5


def score(label: str, help_text: str, key: str) -> float:
    return st.select_slider(label, SCORES, value=4.0, help=help_text, key=key,
                            format_func=lambda v: f"{v:g}")


def guest_url() -> str:
    """This Mac's address on the home network, for the QR code (no packets are sent)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
    except OSError:
        ip = "localhost"
    return f"http://{ip}:{st.get_option('server.port') or 8501}/rate?guest=1"


on_tap = [b for b in reversed(batches) if b.stage == "on tap"]
ready = [b for b in reversed(batches) if b.stage in ("ready to tap", "conditioning")]
brewer_names = [s.get("taster") for b in batches for s in b.scores if s.get("rater_type") == "brewer"]
brewer_name = max(set(brewer_names), key=brewer_names.count) if brewer_names else ""
choices = (on_tap or ready) if guest else on_tap + ready + [b for b in reversed(batches)
                                                          if b not in on_tap and b not in ready]

st.title("Rate a beer" if guest else "Rate")
if msg := ss.pop("rate_flash", None):
    st.success(msg)
if guest:
    st.caption("Thanks for tasting! Score each part from 1 (not for me) to 5 (excellent).")
if not WRITABLE:
    st.info("Demo mode on sample data: ratings are checked but not saved.")
if not choices:
    st.info("Nothing on tap right now. Check back soon!")
    st.stop()

ver = ss["rate_ver"]
# Outside the form so switching it updates the name and the wording straight away.
rater = "guest" if guest else (st.pills("Rated by", ["Brewer", "Guest"], default="Brewer", key="rate_type")
                               or "Brewer").lower()
with st.form(f"rate_{ver}"):
    beer = st.selectbox("Beer", choices, format_func=lambda b: f"{b.name} · {b.style}", key=f"rate_beer_{ver}")
    if guest:
        name = st.text_input("Your name", key=f"rate_name_{ver}", placeholder="First name is fine")
    else:
        name = st.text_input("Name", value=brewer_name if rater == "brewer" else "", key=f"rate_name_{ver}_{rater}",
                             help="For a guest rating you enter for someone, use their name.")
    aroma = score("Aroma", "How it smells", f"rate_aroma_{ver}")
    flavor = score("Flavor", "How it tastes: malt, hops, bitterness, balance", f"rate_flavor_{ver}")
    mouthfeel = score("Mouthfeel", "Body, carbonation, smoothness", f"rate_mouthfeel_{ver}")
    overall = score("Overall", "How much you like it, all in", f"rate_overall_{ver}")
    again = st.radio("Would you drink it again?" if rater == "guest" else "Would you brew it again?",
                     ["Yes", "No"], index=None, horizontal=True, key=f"rate_again_{ver}")
    notes = st.text_area("Comments (optional)", height=80, key=f"rate_notes_{ver}",
                         placeholder="Juicy, too bitter, would love it a little sweeter…")
    submitted = st.form_submit_button("Submit rating", type="primary", width="stretch")

if submitted:
    rating = Rating(beer.batch_id, name, rater, aroma, flavor, mouthfeel, overall,
                    None if again is None else again == "Yes", notes)
    errors = validate_rating(rating, SEEDS)
    if errors:
        for e in errors:
            st.error(e)
    elif not WRITABLE:
        st.info(f"Demo mode, not saved. {name.strip()} rated {beer.name} {overall:g}/5.")
    else:
        save_rating(rating, SEEDS)
        ss["rate_flash"] = (f"Thanks, {name.strip()}! Your rating for {beer.name} is in." if rater == "guest"
                            else f"Saved: {name.strip()} ({rater}) rated {beer.name} {overall:g}/5.")
        ss["rate_ver"] += 1          # fresh, empty form for the next person
        st.rerun()

if guest:
    st.stop()

# ---------------------------------------------------------------- brewer only
st.divider()
w = guest_weight()
st.subheader("Ratings")
st.caption(f"Score = {1 - w:.0%} your rating + {w:.0%} the guests' average when both have rated "
           "(set with GUEST_WEIGHT, e.g. `make app DATA=private GUEST_WEIGHT=0.5`). Recommendations use it.")
rated = [b for b in reversed(batches) if b.scores]
for b in rated:
    parts = [f"you {b.brewer_overall:g}" if b.brewer_overall is not None else "you: not yet",
             f"guests {b.guest_overall:g} ({b.guest_count})" if b.guest_count else "guests: none yet"]
    with st.expander(f"**{b.name}** · {b.overall:g}/5  ·  " + " · ".join(parts)):
        for s in b.scores:
            who = s.get("taster") or "?"
            tag = "brewer" if s.get("rater_type", "brewer") == "brewer" else "guest"
            st.markdown(f"**{who}** ({tag}) · {s['overall']:g}/5" + (f"  \n{s['notes']}" if s["notes"] else ""))
if not rated:
    st.caption("No ratings yet.")

st.subheader("Guest QR code")
url = st.text_input("Guest link", value=guest_url(), key="rate_qr_url",
                    help="Your Mac's address on your Wi-Fi. If it changes, reserve it in your router "
                         "(DHCP reservation) or use your Mac's .local name, then reprint.")
try:
    import segno
except ImportError:
    st.caption("Install the QR library to show the code: `pip install -e \".[app]\"`")
else:
    qr = segno.make(url, error="m")
    png = io.BytesIO()
    qr.save(png, kind="png", scale=10, border=2)
    st.image(png.getvalue(), width=260)
    st.download_button("Download QR (PNG) to print", png.getvalue(), file_name="rate_a_beer_qr.png",
                       mime="image/png", width="stretch")
st.caption("Guests need to be on your Wi-Fi with the app running (`make app DATA=private`). The link opens "
           "only the rating form: no log, recipes or brew day. Ratings save as guest ratings.")
