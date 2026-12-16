"""Standardwerte des Online-Tools. Sie weichen bewusst von der Excel ab (Excel-Werte stehen in `Inputs`).

Stand 12.12.2026: Die Standardwerte entsprechen dem neuen Szenario S3 der Veröffentlichung „Gestehungskosten grünen
Wasserstoffs – Strombezugsportfolios und Vermarktungsoptionen im Szenarienvergleich“ (⅔ Wind, ⅓ PV; Wasserstoff,
Abwärme, Sauerstoff und THG-Quote). Grundlage: S3_Wind30,5_PV15,25_H2AWO2THG_neu.json.

Stand 16.12.2026: THG-Intensität 7,6 statt 6,3 kg CO₂-Äq./GJ. Sie folgt aus dem PPA-Bezug der Standardwerte
(Wind 108.166 MWh × 4,9 + PV 20.883 MWh × 15,7) / 129.049 MWh + 1 = 7,65 (Doku, Tabelle A3).
"""
from __future__ import annotations

from lcoh.inputs import Inputs


def tool_defaults() -> dict:
    d = Inputs().to_dict()
    d.update({
        "battery_enabled": False, "ppa_baseload_enabled": False, "section7_enabled": True,
        "waste_heat_enabled": True, "oxygen_enabled": True, "spot_enabled": False, "ppa_wind_enabled": True, "ppa_pv_enabled": True,
        "balancing_enabled": False,
        "h2_processing_mode": "direkt",
        "capex_building_eur_per_kw": 500.0,
        "spot_max_price_eur_per_mwh": 100.0,
        "water_fresh_eur_per_m3": 2.0, "water_treatment_eur_per_m3": 2.0, "water_waste_eur_per_m3": 2.0,
        "equity_interest_rate": 0.12,
        # Szenario S3 (neu, 12.12.2026)
        "ppa_wind_kw": 30500.0, "ppa_wind_price_eur_per_mwh": 82.0,
        "ppa_pv_kw": 15250.0, "ppa_pv_price_eur_per_mwh": 50.0,
        "debt_share": 0.70,
        "debt_interest_rate": 0.06,
        "opex_lump_sum_enabled": True,
        "thg_enabled": True,
        "thg_mobility_share": 1.0, "thg_producer_share": 1.0,
        "thg_h2_intensity_kgco2_per_gj": 7.6, "thg_adjustment_factor": 1.0,
    })
    for k in d:
        if k.endswith("escalation"):
            d[k] = 0.0
    return d
