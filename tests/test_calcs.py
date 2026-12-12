import pytest

from brewday import calcs


def test_abv():
    assert calcs.abv(1.050, 1.010) == pytest.approx(5.25)


def test_abv_rejects_fg_above_og():
    with pytest.raises(ValueError):
        calcs.abv(1.010, 1.050)


def test_attenuation():
    assert calcs.apparent_attenuation(1.050, 1.010) == pytest.approx(0.80)


def test_estimate_og_and_back_out_efficiency():
    bill = [(10, 37, True), (1, 46, False)]  # 10 lb 2-row + 1 lb corn sugar
    og = calcs.estimate_og(bill, 0.70, 5.5)
    assert og == pytest.approx(1 + (10 * 37 * 0.70 + 46) / 5.5 / 1000)
    assert calcs.brewhouse_efficiency(bill, og, 5.5) == pytest.approx(0.70)


def test_ibu_tinseth_reference_value():
    # 1 oz of 10% AA hops, 60 min, 5 gal at 1.050 works out to 34.6 IBU by hand with Tinseth (utilization 0.231 x 149.8 mg/L).
    assert calcs.ibu_tinseth(10, 1, 60, 5, 1.050) == pytest.approx(34.6, abs=0.1)


def test_flameout_has_no_ibu():
    assert calcs.ibu_tinseth(12, 2, 0, 5, 1.050) == 0


def test_srm_morey():
    # 10 lb of 2L malt in 5 gal -> MCU 4 -> ~3.9 SRM
    assert calcs.srm_morey([(10, 2)], 5) == pytest.approx(3.9, abs=0.1)


def test_strike_temp():
    # 1.5 qt/lb, 70°F grain, 152°F target -> ~163°F
    assert calcs.strike_temp_f(152, 70, 1.5) == pytest.approx(162.9, abs=0.1)


def test_water_volumes_balance():
    w = calcs.water_volumes(12, 5.5, 60, kettle_loss_gal=0.5, boil_off_gal_per_hr=1.0)
    assert w["post_boil_gal"] == 6.0
    assert w["pre_boil_gal"] == 7.0
    assert w["mash_water_gal"] + w["sparge_water_gal"] == pytest.approx(w["total_water_gal"])
    assert w["total_water_gal"] == pytest.approx(7.0 + 12 * 0.125)


@pytest.mark.parametrize("gal,loss,oz,expected", [
    (5.0, 0.25, 16, 38),
    (5.0, 0.0, 16, 40),
    (5.0, 0.25, 12, 50),
    (0.1, 0.25, 16, 0),
])
def test_keg_pints(gal, loss, oz, expected):
    assert calcs.keg_pints(gal, loss, oz) == expected


def test_keg_psi_reference():
    # Common carbonation charts: 2.5 vols at 38°F is ~11 PSI.
    assert calcs.keg_psi(2.5, 38) == pytest.approx(11, abs=1)


def test_priming_sugar():
    # ~4 oz corn sugar for 5 gal at 2.4 vols, 68°F
    assert calcs.priming_sugar_oz(5, 2.4, 68) == pytest.approx(4.0, abs=0.5)


def test_biab_full_volume_fits():
    w = calcs.biab_water_volumes(12, 5.5, 60, kettle_capacity_gal=10.5,
                                 boil_off_gal_per_hr=0.6, kettle_loss_gal=0.75)
    assert w["pre_boil_gal"] == pytest.approx(6.85)
    assert w["total_water_gal"] == pytest.approx(6.85 + 1.2)
    assert w["sparge_water_gal"] == 0


def test_biab_holds_back_sparge_when_kettle_is_full():
    w = calcs.biab_water_volumes(22, 5.5, 90, kettle_capacity_gal=10.5)
    assert w["mash_water_gal"] + w["sparge_water_gal"] == pytest.approx(w["total_water_gal"], abs=0.01)
    assert w["mash_volume_gal"] == pytest.approx(10.0, abs=0.01)
