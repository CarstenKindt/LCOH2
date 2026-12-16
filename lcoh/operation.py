"""Betriebsrechnung: Wirkungsgrad, Stack-Tauschintervall, Wasserstoffmenge und Kennzahlen.

Die Excel löst den Kreisbezug (Wirkungsgrad <-> Stack-Intervall <-> Auslastung) von Hand über die
gelbe Hilfszelle F129. Das Tool iteriert automatisch, bis das Intervall sich nicht mehr ändert.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from lcoh import constants as k
from lcoh.battery_opt import simulate_dispatch_optimized
from lcoh.dispatch import simulate_dispatch
from lcoh.inputs import Inputs
from lcoh.prices import MarketSeries, build_market_series
from lcoh.system import SystemPower, system_power


def stack_replacements(inp: Inputs, full_load_hours: float) -> int:
    """Anzahl Stacktausche in der Projektlaufzeit (Blatt 6, C4)."""
    total_hours = inp.project_lifetime_years * full_load_hours
    if total_hours > inp.stack_lifetime_h:
        return math.floor(total_hours / inp.stack_lifetime_h)
    return 0


def stack_interval_years(inp: Inputs, replacements: int) -> float:
    """Jahre zwischen zwei Stacktauschen (Blatt 6, C5)."""
    return 0.0 if replacements == 0 else inp.project_lifetime_years / (replacements + 1)


def average_efficiency(inp: Inputs, interval_years: float) -> float:
    """Mittlerer Wirkungsgrad über die Laufzeit (Blatt 3, C24 bis C29).

    Hinweis: Ohne Stacktausch zieht die Excel die Degradation der vollen Laufzeit ab
    (nicht die halbe, wie bei einem Tausch). Das Tool übernimmt das.
    """
    eff0 = inp.electrolyzer_efficiency
    deg = inp.stack_degradation_per_year
    if interval_years == 0:
        return eff0 - deg * inp.project_lifetime_years
    end = max(eff0 - deg * interval_years, 0.0)
    return (eff0 + end) / 2.0


@dataclass(frozen=True)
class OperationResult:
    inputs: Inputs
    power: SystemPower
    hourly: pd.DataFrame
    market: MarketSeries
    avg_efficiency: float
    stack_interval_years: float
    stack_replacements: int
    ely_consumption_kwh: float        # Blatt 4, Y4
    full_load_hours: float            # Blatt 2, F13
    h2_energy_kwh: float              # Blatt 2, F7
    h2_kg_per_year: float             # Blatt 2, F8
    section7_hours: int
    section13k_hours: int
    battery_cycles: int
    iterations: int
    steps_per_hour: int = 1
    thg_eligible_share: float = 1.0   # Anteil des Elektrolysestroms aus PPA, §7 und §13k (nicht „Spotmarkt generell“)


def thg_eligible_share(hourly: pd.DataFrame, battery_efficiency: float = 1.0) -> float:
    """Anteil des verbrauchten Stroms, der nicht aus „Spotmarkt generell“ stammt (je Zeitschritt bilanziert).

    Spotmarkt-Strom deckt im Zeitschritt zuerst den Verbrauch, ein Rest wird geladen. Der Speicher führt Buch, welcher
    Anteil seines Inhalts aus dem Spotmarkt stammt; Entladungen tragen diesen Anteil in den Verbrauch."""
    cons = hourly["consumption_kwh"].to_numpy(dtype=float)
    total = float(cons.sum())
    spot = hourly["spot_kwh"].to_numpy(dtype=float)
    if total <= 0 or float(spot.sum()) <= 0:
        return 1.0
    ch = hourly["battery_charge_kwh"].to_numpy(dtype=float)
    dis = hourly["battery_discharge_kwh"].to_numpy(dtype=float)
    eta = float(np.sqrt(min(max(battery_efficiency, 1e-6), 1.0)))
    soc = soc_spot = 0.0
    spot_used = 0.0
    for t in range(len(cons)):
        frac = soc_spot / soc if soc > 1e-9 else 0.0
        out = dis[t] / eta
        soc_spot -= out * frac
        soc -= out
        from_dis = min(dis[t], cons[t])
        direct = min(spot[t], max(cons[t] - from_dis, 0.0))
        spot_used += direct + from_dis * frac
        charged = min(max(spot[t] - direct, 0.0), ch[t])
        soc += ch[t] * eta
        soc_spot += charged * eta
        soc, soc_spot = max(soc, 0.0), min(max(soc_spot, 0.0), max(soc, 0.0))
    return max(0.0, 1.0 - spot_used / total)


def _dispatch(inp, ts, market, power, steps_per_hour, excel_shift):
    if inp.battery_enabled and inp.battery_optimize:
        return simulate_dispatch_optimized(inp, ts, market, power, steps_per_hour)
    return simulate_dispatch(inp, ts, market, power, steps_per_hour, excel_shift)


def run_operation(inp: Inputs, ts: pd.DataFrame, max_iter: int = 20,
                  fixed_interval_years: float | None = None, steps_per_hour: int = 1,
                  excel_shift: bool = False) -> OperationResult:
    """fixed_interval_years: nur für Vergleiche mit Excel-Dateien, deren Hilfszelle F129 nicht nachgeführt wurde."""
    market = build_market_series(inp, ts)
    interval = 0.0 if fixed_interval_years is None else fixed_interval_years
    seen: list[float] = []
    for i in range(1, max_iter + 1):
        eff = average_efficiency(inp, interval)
        power = system_power(inp, eff)
        hourly = _dispatch(inp, ts, market, power, steps_per_hour, excel_shift)
        ely_kwh = float(hourly["consumption_kwh"].sum() * power.ely_kw / power.total_kw)
        flh = ely_kwh / power.ely_kw
        new_interval = stack_interval_years(inp, stack_replacements(inp, flh))
        if fixed_interval_years is not None or new_interval == interval:
            break
        if new_interval in seen:  # Zyklus: den größeren (vorsichtigeren) Wert nehmen und beenden
            interval = max(interval, new_interval)
            eff = average_efficiency(inp, interval)
            power = system_power(inp, eff)
            hourly = _dispatch(inp, ts, market, power, steps_per_hour, excel_shift)
            ely_kwh = float(hourly["consumption_kwh"].sum() * power.ely_kw / power.total_kw)
            flh = ely_kwh / power.ely_kw
            break
        seen.append(interval)
        interval = new_interval

    h2_energy = ely_kwh * eff
    cycles = 0
    if inp.battery_enabled and power.battery_capacity_kwh > 0:
        soc_end = hourly["battery_soc_kwh"].iloc[-1]
        cycles = math.ceil((hourly["battery_charge_kwh"].sum() - soc_end) / power.battery_capacity_kwh - 1e-12)
    return OperationResult(
        inputs=inp, power=power, hourly=hourly, market=market, avg_efficiency=eff,
        stack_interval_years=new_interval if fixed_interval_years is not None else interval, stack_replacements=stack_replacements(inp, flh),
        ely_consumption_kwh=ely_kwh, full_load_hours=flh, h2_energy_kwh=h2_energy,
        h2_kg_per_year=h2_energy / k.HHV_KWH_PER_KG_H2,
        section7_hours=int((hourly["s7_kwh"] > 0).sum()) / steps_per_hour,
        section13k_hours=int((hourly["s13k_kwh"] > 0).sum()) / steps_per_hour,
        battery_cycles=cycles, iterations=i, steps_per_hour=steps_per_hour,
        thg_eligible_share=thg_eligible_share(hourly, inp.battery_efficiency if inp.battery_enabled else 1.0))
