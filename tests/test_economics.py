import pytest

from lcoh.constants import HHV_KWH_PER_KG_H2
from lcoh.economics import (THG_BASE_VALUE, THG_KG_CO2_PER_KG_H2_FACTOR, THG_PRICE_CAP_EUR_PER_T, compute_economics,
                             thg_revenue_by_year, thg_values)


def thg_wie_excel(inp, h2_kg):
    """THG-Erlöse je Projektjahr wie in der Excel: Preissteigerung ab 2026 statt ab Inbetriebnahme."""
    out = [0.0] * int(inp.project_lifetime_years)
    price = inp.thg_price_eur_per_t
    for year in range(2026, inp.commissioning_year + len(out)):
        if year > 2026:
            price = min(price * (1 + inp.thg_price_escalation), THG_PRICE_CAP_EUR_PER_T)
        t = year - inp.commissioning_year
        if t < 0:
            continue
        quota, credit = thg_values(year)
        adj = 0.4 if inp.thg_adjustment_factor == 0.4 else 1.0
        per_kg = ((1 - quota) * THG_BASE_VALUE - inp.thg_h2_intensity_kgco2_per_gj * adj) * credit * THG_KG_CO2_PER_KG_H2_FACTOR
        out[t] = inp.thg_mobility_share * h2_kg * per_kg / 1000.0 * price * inp.thg_producer_share
    return out
from tests.helpers import run_operation
from lcoh.zeitreihen import load_default_timeseries
from tests.test_power_costs import FAELLE, lade


@pytest.mark.parametrize("name", FAELLE)
def test_lcoh_und_zwischenwerte(name):
    inp, ref = lade(name)
    # In "klein" und "s13k" wurde die Excel-Hilfszelle F129 nicht nachgeführt: Excel rechnet mit ihrem Wert.
    fix = ref["B2!F129"] if name in ("klein", "s13k") else None
    r = run_operation(inp, load_default_timeseries(), fixed_interval_years=fix)
    e = compute_economics(r)
    ref = dict(ref)
    if inp.thg_enabled:
        # Bewusste Abweichungen von der Excel (16.12.2026): THG nur für Wasserstoff ohne Strom aus „Spotmarkt generell“,
        # THG-Preis gilt im Jahr der Inbetriebnahme (Excel: im Jahr 2026). Der Excel-Wert wird dafür umgerechnet.
        faktor = r.thg_eligible_share * sum(thg_revenue_by_year(inp, 1.0)) / sum(thg_wie_excel(inp, 1.0))
        delta = ref["B2!F198"] * (1 - faktor)
        ref["B2!F198"] -= delta
        ref["B2!G196"] -= delta
        ref["B2!F3"] += delta / e.h2_kg_per_year
        ref["B2!F4"] += delta / e.h2_kg_per_year / HHV_KWH_PER_KG_H2 * 100
    pc = e.power
    if pc.total_procurement_kwh - pc.consumption_total_kwh > pc.surplus_kwh + 1e-6 and ref["B2!F208"]:
        # Bewusste Abweichung (16.12.2026): verkauft wird nur der tatsächliche Überschuss, die Excel zählt
        # Batterieverluste mit (Bezug - Verbrauch). Der Excel-Wert wird dafür umgerechnet.
        delta = ref["B2!F208"] * (1 - pc.surplus_kwh / (pc.total_procurement_kwh - pc.consumption_total_kwh))
        ref["B2!F208"] -= delta
        ref["B2!G196"] -= delta
        ref["B2!F3"] += delta / e.h2_kg_per_year
        ref["B2!F4"] += delta / e.h2_kg_per_year / HHV_KWH_PER_KG_H2 * 100
    if inp.opex_lump_sum_enabled and e.capex_subsidy:
        # Bewusste Abweichung (16.12.2026): OPEX-Pauschale auf CAPEX vor Förderung (Excel: nach Förderung).
        delta = (e.opex_total + e.opex_subsidy) * e.capex_subsidy / e.capex_gross
        ref["B2!G131"] += delta
        ref["B2!F3"] += delta / e.h2_kg_per_year
        ref["B2!F4"] += delta / e.h2_kg_per_year / HHV_KWH_PER_KG_H2 * 100
    ziele = {
        "B3!G5": e.capex_gross, "B2!F169": e.capex_subsidy, "B2!G19": e.capex_net, "B2!G20": e.capex_specific_eur_per_kw,
        "B2!F174": e.opex_subsidy, "B2!G131": e.opex_total, "B2!G159": e.financing_total,
        "B2!F198": e.revenue_thg, "B2!F208": e.revenue_power_spot, "B2!F209": e.revenue_power_ppa,
        "B2!F213": e.revenue_oxygen, "B2!F217": e.revenue_heat, "B2!F222": e.revenue_balancing,
        "B2!F227": e.revenue_other, "B2!G196": e.revenue_total,
        "B2!F3": e.lcoh_eur_per_kg, "B2!F4": e.lcoh_ct_per_kwh,
    }
    for zelle, wert in ziele.items():
        assert wert == pytest.approx(ref[zelle], rel=1e-9, abs=1e-6), zelle
