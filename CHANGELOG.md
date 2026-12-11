# Changelog

## 0.2.0 (2026-12-11)

- New `quantdeck.costs`: `FixedSlippage`, `SqrtImpactSlippage`, `FlatCommission`,
  `PercentCommission`, `PerShareCommission`. `BacktestEngine` and `PaperBroker` accept
  `slippage_model` and `commission_model`; old `slippage_bps` / `commission` arguments still
  work and give identical results.
- `Fill` now records `slippage_cost`; `PaperBroker` keeps `total_commission` and `total_slippage`.
- New `quantdeck.validation`: chronological train/test split, rolling and anchored
  walk-forward splits, a walk-forward parameter-selection runner, probabilistic Sharpe,
  expected maximum Sharpe, and the deflated Sharpe ratio.
- New example `examples/walk_forward_btc.py` on real Binance BTCUSDT daily candles.
- New `quantdeck.report`: self-contained HTML tear sheet (equity vs benchmark, drawdown,
  monthly returns, costs, fills); `quantdeck backtest --report file.html`;
  `examples/tearsheet_btc.py`.
- Packaging: PyPI classifiers, keywords and project links; explicit sdist file list.

## 0.1.0

- Event-driven backtest engine, paper broker, CSV / Yahoo / Binance data feeds, metrics,
  SQLite storage and CLI.
