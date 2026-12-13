import csv
from pathlib import Path

import pytest

from brewday import calcs
from brewday.history import load_history
from brewday.plan import style_guide_line
from brewday.recipe import load_recipe
from brewday.recommend import attribute_preferences, recommend
from brewday.reference import (REFERENCE_DIR, compare_to_guide, guides_for_style, load_style_guides,
                               load_style_links, style_notes, style_summary)
from brewday.style_sources import html_to_lines, parse_ba, parse_bjcp_listing, unique_bjcp_ids

ROOT = Path(__file__).resolve().parents[1]
SEEDS = ROOT / "warehouse" / "seeds"
NO_BJCP = ROOT / "warehouse" / "seeds_bjcp_empty"   # what CI and the public repo have

# Made-up entries with the same structure as the real pages (no guideline text).
BJCP_FIXTURE = """
<article><h1>99. Test Category</h1><p>category blurb</p></article>
<article><h1>99A. <a href="https://example.test/style/2021/99/99A/test-stout/">Test Stout</a></h1>
  <div class="row"><div class="cell"><h3>IBU</h3></div><div class="cell"><p>35 - 75</p></div></div>
  <div class="row"><div class="cell"><h3>SRM</h3></div><div class="cell"><p>30 - 40</p></div></div>
  <div class="row"><div class="cell"><h3>OG</h3></div><div class="cell"><p>1.050 - 1.075</p></div></div>
  <div class="row"><div class="cell"><h3>FG</h3></div><div class="cell"><p>1.010 - 1.022</p></div></div>
  <div class="row"><div class="cell"><h3>ABV</h3></div><div class="cell"><p>5% - 7%</p></div></div>
  <p><a href="https://example.test/style-tags/roasty/">roasty</a>, <a href="https://example.test/style-tags/dark-color/">dark-color</a></p>
</article>
<article><h1>99B. <a href="https://example.test/style/2021/99/99B/test-specialty/">Test Specialty</a></h1></article>
"""
BA_FIXTURE = """<div><h3>Test Pale Ale</h3><p>Color: Gold</p><p>Body: Medium</p>
<p>Original Gravity (°Plato) 1.044-1.05 (11-12.4 °Plato) Apparent Extract/Final Gravity (°Plato) 1.008-1.014
(2.1-3.6 °Plato) Alcohol by Weight (Volume) 3.50%-4.30% (4.40%-5.40%) Bitterness (IBU) 30-50 Color SRM (EBC) 4-7(8-14 EBC)</p>
<h3>Test Dark Stout</h3><p>Color: Black</p>
<p>Original Gravity (°Plato) 1.05-1.075 (12.4-18.2 °Plato) Apparent Extract/Final Gravity (°Plato) 1.01-1.022
(2.6-5.6 °Plato) Alcohol by Weight (Volume) 4.50%-6.40% (5.70%-8.00%) Bitterness (IBU) 35-60 Color SRM (EBC) 40+(80+ EBC)</p>
<h3>Test Varies</h3><p>Color: Varies</p><p>Original Gravity (°Plato) Varies with style Bitterness (IBU) Varies with style</p></div>"""


@pytest.mark.parametrize("actual,low,high,expected", [
    (1.040, 1.045, 1.054, "below"), (1.050, 1.045, 1.054, "within"), (60.1, 35, 60, "above"),
    (38.6, 40, None, "below"), (45, 40, None, "within"), (None, 1, 2, None), (5, None, None, None)])
def test_range_status(actual, low, high, expected):
    assert calcs.range_status(actual, low, high) == expected


def test_format_range_matches_dbt_text():
    assert calcs.format_range("OG", 1.05, 1.075) == "1.050-1.075"
    assert calcs.format_range("IBU", 35, 60) == "35-60"
    assert calcs.format_range("ABV", 5.7, 8.0) == "5.7-8"
    assert calcs.format_range("SRM", 40, None) == "40+"


def test_parse_bjcp_listing_fixture():
    rows = parse_bjcp_listing(BJCP_FIXTURE)
    assert [r["guide_style_id"] for r in rows] == ["99A", "99B"]
    stout = rows[0]
    assert (stout["og_low"], stout["og_high"], stout["abv_low"], stout["abv_high"]) == ("1.050", "1.075", "5", "7")
    assert stout["tags"] == "roasty;dark-color" and stout["category"] == "99"
    assert rows[1]["ibu_low"] == "" and rows[1]["tags"] == ""


def test_unique_bjcp_ids_for_shared_codes():
    rows = unique_bjcp_ids([{"bjcp_code": "21B", "guide_style_id": "21B", "url": "x/21b/specialty-ipa-black-ipa/"},
                            {"bjcp_code": "21B", "guide_style_id": "21B", "url": "x/21b/specialty-ipa-red-ipa/"},
                            {"bjcp_code": "20B", "guide_style_id": "20B", "url": "x/20b/american-stout/"}])
    assert [r["guide_style_id"] for r in rows] == ["21B:specialty-ipa-black-ipa", "21B:specialty-ipa-red-ipa", "20B"]


def test_parse_ba_fixture():
    rows = {r["guide_style"]: r for r in parse_ba(html_to_lines(BA_FIXTURE))}
    assert (rows["Test Pale Ale"]["abv_low"], rows["Test Pale Ale"]["abv_high"]) == ("4.40", "5.40")  # by volume
    assert (rows["Test Dark Stout"]["srm_low"], rows["Test Dark Stout"]["srm_high"]) == ("40", "")
    assert rows["Test Varies"]["og_low"] == ""


def test_ba_guide_and_style_links_are_consistent():
    guides = load_style_guides(REFERENCE_DIR, NO_BJCP)
    links = load_style_links()
    assert all(src == "BA" for src, _ in guides)
    for style, link in links.items():
        if "BA" in link:
            assert ("BA", link["BA"]) in guides, (style, link["BA"])
    stout = guides_for_style("American Stout", guides, links)[0]
    assert stout.ranges["OG"] == (1.05, 1.075) and stout.ranges["SRM"] == (40.0, None)


def test_batch_style_notes_match_dbt():
    # fct_batches.style_guide_notes after `make build` without local BJCP data (BA only).
    guides, links = load_style_guides(REFERENCE_DIR, NO_BJCP), load_style_links()
    batches = {b.batch_id: b for b in load_history(SEEDS)}
    expected = {1: "OG below 1.045-1.054; ABV below 4.1-5.1; IBU above 15-25",
                13: "ABV below 6.3-7.5; IBU below 50-75"}
    for bid, notes in expected.items():
        entry, checks = style_summary(batches[bid].style, batches[bid].style_values(), guides, links)
        assert entry.source == "BA" and style_notes(checks) == notes


def _bjcp_dir(tmp_path: Path) -> Path:
    fields = ["guide_style_id", "bjcp_code", "guide_style", "category", "og_low", "og_high", "fg_low", "fg_high",
              "abv_low", "abv_high", "ibu_low", "ibu_high", "srm_low", "srm_high", "tags", "url"]
    rows = [  # made-up ranges keyed to real style ids; only the links and tags matter here
        ["20A", "20A", "Porter X", "20", "1.050", "1.070", "1.012", "1.018", "4.8", "6.5", "25", "50", "22", "40", "roasty;dark-color;hoppy", ""],
        ["15B", "15B", "Stout X", "15", "1.036", "1.044", "1.007", "1.011", "3.8", "5", "25", "45", "25", "40", "roasty;dark-color;bitter", ""],
        ["16B", "16B", "Oat X", "16", "1.045", "1.065", "1.010", "1.018", "4.2", "5.9", "25", "40", "22", "40", "roasty;dark-color", ""],
        ["20B", "20B", "Am Stout X", "20", "1.050", "1.075", "1.010", "1.022", "5", "7", "35", "75", "30", "40", "roasty;dark-color;hoppy", ""],
        ["13C", "13C", "Eng Porter X", "13", "1.040", "1.052", "1.008", "1.014", "4", "5.4", "18", "35", "20", "30", "roasty;dark-color;malty", ""],
        ["18A", "18A", "Blonde X", "18", "1.038", "1.054", "1.008", "1.013", "3.8", "5.5", "15", "28", "3", "6", "pale-color;balanced", ""],
    ]
    with open(tmp_path / "style_guide_bjcp.csv", "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(fields)
        w.writerows(rows)
    return tmp_path


def test_bjcp_preferred_when_present(tmp_path):
    guides, links = load_style_guides(REFERENCE_DIR, _bjcp_dir(tmp_path)), load_style_links()
    assert [e.source for e in guides_for_style("American Stout", guides, links)] == ["BJCP", "BA"]
    entry, checks = style_summary("American Stout", {"OG": 1.062, "FG": 1.020, "ABV": 5.51, "IBU": 58.5, "SRM": 38.6},
                                  guides, links)
    assert entry.label == "BJCP 20B Am Stout X" and style_notes(checks) is None
    ba = guides_for_style("American Stout", guides, links)[1]
    assert style_notes(compare_to_guide(ba, {"OG": 1.062, "FG": 1.020, "ABV": 5.51, "IBU": 58.5, "SRM": 38.6})) \
        == "ABV below 5.7-8; SRM below 40+"


def test_tag_based_style_recommendation(tmp_path):
    guides, links = load_style_guides(REFERENCE_DIR, _bjcp_dir(tmp_path)), load_style_links()
    tags = {s: e.tags for s in links for e in guides_for_style(s, guides, links) if e.source == "BJCP"}
    batches = load_history(SEEDS)
    prefs = attribute_preferences(batches, tags)
    assert prefs[0][0] in {"roasty", "dark-color"} and prefs[0][2] >= 2
    recs = recommend(batches, today=None, style_tags=tags)
    shared = [r for r in recs if "like your best-scoring beers" in r.reason]
    assert shared and shared[0].title in {"Try an American Stout", "Try an English Porter"}


def test_plan_shows_style_guide_line():
    guides, links = load_style_guides(REFERENCE_DIR, NO_BJCP), load_style_links()
    line = style_guide_line(load_recipe(ROOT / "recipes" / "citra_pale_ale.toml"), guides, links)
    assert line.startswith("Style:   vs BA American-Style Pale Ale: ")
