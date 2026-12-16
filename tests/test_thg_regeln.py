"""Regeln vom 16.12.2026: THG nur ohne „Spotmarkt generell“, Preis ab Inbetriebnahme, Werte nach 2050, Verkaufspreise."""
from dataclasses import replace

import pandas as pd
import pytest

from lcoh.economics import THG_PRICE_CAP_EUR_PER_T, thg_revenue_by_year, thg_values
from lcoh.inputs import Inputs
from lcoh.operation import thg_eligible_share
from lcoh.tool_defaults import tool_defaults


def _inp(**kw):
    return replace(Inputs.from_dict(tool_defaults()), **kw)


def test_werte_nach_2050_bleiben_wie_2050():
    assert thg_values(2051) == thg_values(2050) == (0.65, 1.0)
    assert thg_values(2070) == thg_values(2050)


def test_erloese_auch_nach_2050():
    inp = _inp(commissioning_year=2030, project_lifetime_years=30, thg_price_escalation=0.0)
    werte = thg_revenue_by_year(inp, 1000.0)
    assert len(werte) == 30
    assert werte[-1] == pytest.approx(werte[20]) and werte[-1] > 0      # 2059 wie 2050


def test_preis_gilt_im_jahr_der_inbetriebnahme():
    a = thg_revenue_by_year(_inp(commissioning_year=2026, thg_price_escalation=0.1), 1000.0)
    b = thg_revenue_by_year(_inp(commissioning_year=2029, thg_price_escalation=0.1), 1000.0)
    c = thg_revenue_by_year(_inp(commissioning_year=2029, thg_price_escalation=0.0), 1000.0)
    assert b[0] == pytest.approx(c[0])                 # 2029: eingegebener Preis, noch keine Steigerung
    assert b[1] == pytest.approx(c[1] * 1.1)
    assert a[3] == pytest.approx(c[0] * 1.1 ** 3)      # bei Inbetriebnahme 2026 ist 2029 schon dreimal gestiegen


def test_preisobergrenze():
    inp = _inp(thg_price_eur_per_t=550.0, thg_price_escalation=0.5)
    ref = _inp(thg_price_eur_per_t=THG_PRICE_CAP_EUR_PER_T, thg_price_escalation=0.0)
    assert thg_revenue_by_year(inp, 1.0)[5] == pytest.approx(thg_revenue_by_year(ref, 1.0)[5])


def _reihe(**spalten):
    n = len(next(iter(spalten.values())))
    df = pd.DataFrame({c: [0.0] * n for c in ("consumption_kwh", "spot_kwh", "battery_charge_kwh", "battery_discharge_kwh")})
    for c, v in spalten.items():
        df[c] = v
    return df


def test_anteil_ohne_spotmarkt():
    assert thg_eligible_share(_reihe(consumption_kwh=[100.0, 100.0])) == 1.0
    assert thg_eligible_share(_reihe(consumption_kwh=[100.0, 100.0], spot_kwh=[50.0, 0.0])) == pytest.approx(0.75)


def test_spotstrom_ueber_batterie_zaehlt_nicht():
    # Schritt 1: 100 kWh Spotmarkt laden, Schritt 2: entladen und verbrauchen (verlustfrei)
    df = _reihe(consumption_kwh=[0.0, 100.0], spot_kwh=[100.0, 0.0], battery_charge_kwh=[100.0, 0.0],
                battery_discharge_kwh=[0.0, 100.0])
    assert thg_eligible_share(df) == pytest.approx(0.0)


def test_thg_erloes_sinkt_mit_spotmarkt_anteil():
    from lcoh.economics import compute_economics
    from lcoh.operation import run_operation
    from lcoh.zeitreihen import build_timeseries
    ts = build_timeseries({}, 1)
    ohne = run_operation(_inp(), ts)
    mit = run_operation(_inp(spot_enabled=True, spot_max_price_eur_per_mwh=200.0), ts)
    assert ohne.thg_eligible_share == 1.0
    assert 0.0 < mit.thg_eligible_share < 1.0
    e = compute_economics(mit)
    voll = thg_revenue_by_year(mit.inputs, mit.h2_kg_per_year)
    assert e.revenue_thg == pytest.approx(sum(voll) / len(voll) * mit.thg_eligible_share)


def test_spotverkauf_ohne_ppa_preisentwicklung():
    from lcoh.economics import compute_economics
    from lcoh.operation import run_operation
    from lcoh.zeitreihen import build_timeseries
    ts = build_timeseries({}, 1)
    a = compute_economics(run_operation(_inp(power_sale_ppa_escalation=0.0), ts))
    b = compute_economics(run_operation(_inp(power_sale_ppa_escalation=0.05), ts))
    assert a.revenue_power_spot == pytest.approx(b.revenue_power_spot)
    c = compute_economics(run_operation(_inp(spot_price_escalation=0.03), ts))
    assert c.revenue_power_spot > a.revenue_power_spot


def test_ppa_verkauf_mit_eigener_preisentwicklung():
    from lcoh.economics import compute_economics
    from lcoh.operation import run_operation
    from lcoh.zeitreihen import build_timeseries
    ts = build_timeseries({}, 1)
    a = compute_economics(run_operation(_inp(power_sale_mode="PPA", power_sale_ppa_price_eur_per_mwh=50.0, power_sale_ppa_escalation=0.0), ts))
    b = compute_economics(run_operation(_inp(power_sale_mode="PPA", power_sale_ppa_price_eur_per_mwh=50.0, power_sale_ppa_escalation=0.05), ts))
    assert b.revenue_power_ppa > a.revenue_power_ppa
