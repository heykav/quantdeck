"""Is the SMA crossover real or just a lucky parameter pick? Walk-forward on REAL BTC prices.

Uses the committed Binance BTCUSDT daily candles (2021-2025, see data/PROVENANCE.md),
so it runs offline and gives the same numbers every time.

For each one-year training window it tries every (fast, slow) pair in a grid, keeps
the one with the best in-sample Sharpe, then trades it - untouched - on the next
six months. The six-month out-of-sample pieces are stitched together and scored,
and the deflated Sharpe ratio charges for how many pairs were tried.

Costs: Binance's standard 0.1% taker fee (PercentCommission(bps=10)) plus slippage
of 2 bps half-spread and square-root market impact on the bar's volume.

    python examples/walk_forward_btc.py

The numbers printed are whatever the data gives. Backtest only.
"""

from __future__ import annotations

from pathlib import Path

from sma_crossover import SmaCrossoverStrategy

from quantdeck.costs import PercentCommission, SqrtImpactSlippage
from quantdeck.data.csv_feed import CSVDataFeed
from quantdeck.validation import WalkForwardResult, param_grid, walk_forward

DATA = Path(__file__).parent / "data" / "BTCUSDT_1d_2021-2025.csv"
PERIODS_PER_YEAR = 365
GRID = param_grid(fast=[5, 10, 20, 30], slow=[40, 60, 100, 150])  # 16 pairs


def make_strategy(fast: int, slow: int) -> SmaCrossoverStrategy:
    s = SmaCrossoverStrategy()
    s.fast_window, s.slow_window, s.fractional = fast, slow, True
    return s


def run() -> WalkForwardResult:
    bars = CSVDataFeed(DATA).get_bars("BTCUSDT", "2021-01-01", "2025-12-31")
    return walk_forward(
        bars,
        make_strategy,
        GRID,
        train_size=365,
        test_size=182,
        warmup=150,
        starting_cash=100_000.0,
        slippage_model=SqrtImpactSlippage(half_spread_bps=2.0, impact_coef=0.1),
        commission_model=PercentCommission(bps=10),
    )


def report(res: WalkForwardResult, bars_dates: list[str]) -> str:
    ann = PERIODS_PER_YEAR**0.5
    lines = [
        f"{'Test window':<25} {'Best (fast, slow)':>18} {'Train Sharpe':>13} {'Test Sharpe':>12}"
    ]
    for w in res.windows:
        span = f"{bars_dates[w.split.test_start]} to {bars_dates[w.split.test_end - 1]}"
        p = w.best_params
        lines.append(
            f"{span:<25} {str((p['fast'], p['slow'])):>18} "
            f"{w.train_sharpe * ann:>13.2f} {w.test_sharpe * ann:>12.2f}"
        )
    lines += [
        "",
        f"Parameter sets tried per window: {res.n_trials}",
        f"Mean in-sample Sharpe (annualized):   {res.mean_train_sharpe * ann:.2f}",
        f"Out-of-sample Sharpe (annualized):    {res.oos_sharpe * ann:.2f}",
        f"Deflated Sharpe ratio (probability):  {res.deflated_sharpe:.2f}  (0.95 is the usual bar)",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    bars = CSVDataFeed(DATA).get_bars("BTCUSDT", "2021-01-01", "2025-12-31")
    print("Walk-forward: SMA crossover on Binance BTCUSDT daily, 2021-2025")
    print(report(run(), [b.timestamp.date().isoformat() for b in bars]))
