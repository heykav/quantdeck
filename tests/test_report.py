from datetime import datetime, timedelta
from pathlib import Path

import pytest
from helpers import FixedFeed, gapless_random_walk

from quantdeck.costs import PercentCommission
from quantdeck.engine import BacktestEngine, EquityPoint
from quantdeck.report import drawdown_series, monthly_returns, render_tearsheet, write_tearsheet
from quantdeck.strategy import Strategy


def test_drawdown_series():
    assert drawdown_series([100, 120, 90, 130]) == pytest.approx([0, 0, -0.25, 0])


def test_monthly_returns_chain_from_previous_month_end():
    t0 = datetime(2024, 1, 30)
    curve = [EquityPoint(t0 + timedelta(days=i), v) for i, v in enumerate([100, 110, 121, 99])]
    # Jan 30, Jan 31 -> Jan; Feb 1, Feb 2 -> Feb
    m = monthly_returns(curve)
    assert m[(2024, 1)] == pytest.approx(0.10)
    assert m[(2024, 2)] == pytest.approx(99 / 110 - 1)


class Flip(Strategy):
    def on_bar(self, bar):
        if self.position == 0:
            self.buy(int(self.cash * 0.5 // bar.close))
        else:
            self.sell(self.position)


def _run():
    bars = gapless_random_walk(120)
    eng = BacktestEngine(
        Flip(),
        FixedFeed(bars),
        "TEST",
        "x",
        "y",
        starting_cash=10_000,
        commission_model=PercentCommission(bps=10),
    )
    return eng.run(), eng.fills


def test_tearsheet_contains_core_sections_and_is_self_contained():
    curve, fills = _run()
    page = render_tearsheet(curve, fills, title="T <&>", benchmark=[p.equity for p in curve])
    assert page.startswith("<!DOCTYPE html>")
    for s in ("Equity", "Drawdown", "Monthly returns", "Costs", "Fills", "Benchmark return"):
        assert s in page
    assert "T &lt;&amp;&gt;" in page  # title is escaped
    assert "<script" not in page and "http://" not in page and "https://" not in page
    commission = sum(f.commission for f in fills)
    assert f"{commission:,.2f}" in page


def test_benchmark_length_checked(tmp_path: Path):
    curve, fills = _run()
    with pytest.raises(ValueError):
        render_tearsheet(curve, fills, benchmark=[1.0])
    out = write_tearsheet(tmp_path / "r.html", curve, fills)
    assert out.read_text().count("<svg") == 2


EXAMPLE_DATA = Path(__file__).resolve().parent.parent / "examples/data/BTCUSDT_1d_2021-2025.csv"


@pytest.mark.skipif(not EXAMPLE_DATA.exists(), reason="real-data sample not shipped in sdist")
def test_btc_tearsheet_example(tmp_path: Path):
    import sys

    sys.path.insert(0, str(EXAMPLE_DATA.parent.parent))
    from tearsheet_btc import main

    page = main(str(tmp_path / "btc.html")).read_text()
    assert "Buy and hold" in page and "2021-01-01" in page
