"""Write an HTML tear sheet for the SMA 10/30 crossover on REAL BTCUSDT daily prices.

Same committed Binance data as real_data_backtest.py (see data/PROVENANCE.md), a 0.1%
fee (PercentCommission) and square-root impact slippage, with buy-and-hold run through
the same engine as the benchmark line.

    python examples/tearsheet_btc.py            # writes btc_tearsheet.html
"""

from __future__ import annotations

import sys
from pathlib import Path

from real_data_backtest import BuyAndHold
from sma_crossover import SmaCrossoverStrategy

from quantdeck.costs import PercentCommission, SqrtImpactSlippage
from quantdeck.data.csv_feed import CSVDataFeed
from quantdeck.engine import BacktestEngine
from quantdeck.report import write_tearsheet
from quantdeck.strategy import Strategy

DATA = Path(__file__).parent / "data" / "BTCUSDT_1d_2021-2025.csv"


def _engine(strategy: Strategy) -> BacktestEngine:
    return BacktestEngine(
        strategy=strategy,
        data_feed=CSVDataFeed(DATA),
        symbol="BTCUSDT",
        start="2021-01-01",
        end="2025-12-31",
        starting_cash=100_000.0,
        slippage_model=SqrtImpactSlippage(half_spread_bps=2.0, impact_coef=0.1),
        commission_model=PercentCommission(bps=10),
    )


def main(out: str = "btc_tearsheet.html") -> Path:
    sma = SmaCrossoverStrategy()
    sma.fractional = True
    strat, bench = _engine(sma), _engine(BuyAndHold())
    curve = strat.run()
    bench_curve = bench.run()
    return write_tearsheet(
        out,
        curve,
        strat.fills,
        title="SMA 10/30 crossover on BTCUSDT (daily, 2021-2025)",
        periods_per_year=365,
        benchmark=[p.equity for p in bench_curve],
        benchmark_name="Buy and hold",
        notes="Data: Binance spot BTCUSDT daily candles. Costs: 0.1% fee plus 2 bps "
        "half-spread and square-root impact slippage.",
    )


if __name__ == "__main__":
    print(f"Wrote {main(*sys.argv[1:])}")
