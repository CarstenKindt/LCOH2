import pytest

from tests.helpers import run_operation
from lcoh.stack import stack_costs
from lcoh.zeitreihen import load_default_timeseries
from tests.test_power_costs import FAELLE, lade


@pytest.mark.parametrize("name", FAELLE)
def test_stacktausch(name):
    inp, ref = lade(name)
    r = run_operation(inp, load_default_timeseries())
    s = stack_costs(inp, r.full_load_hours)
    assert s.replacements == ref["B6!C4"]
    assert s.interval_years == pytest.approx(ref["B6!C5"])
    assert s.learning_average == pytest.approx(ref["B6!C6"], rel=1e-12)
    assert s.cost_per_kw == pytest.approx(ref["B6!C7"], rel=1e-12)
    assert s.total_exchange_cost == pytest.approx(ref["B6!C8"], rel=1e-12, abs=1e-9)
    assert s.total_with_interest == pytest.approx(ref["B2!G120"], rel=1e-9, abs=1e-6)
    assert s.annual_cost == pytest.approx(ref["B2!G121"], rel=1e-9, abs=1e-6)


def test_kostendegression_ueber_projektlaufzeit():
    from lcoh.stack import learning_average
    # Mittel von 1 - 0,95^(t-1) über t = 1..n
    for n in (10, 20, 25):
        erwartet = sum(1 - 0.95 ** (t - 1) for t in range(1, n + 1)) / n
        assert learning_average(-0.05, n) == pytest.approx(erwartet, rel=1e-12)
    assert learning_average(-0.05, 25) > learning_average(-0.05, 20)
