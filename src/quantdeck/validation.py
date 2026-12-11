"""Overfitting checks: out-of-sample splits, walk-forward analysis, deflated Sharpe.

Trying many parameter settings and keeping the best one almost always produces a
backtest that looks better than the strategy really is. This module gives three
standard defences:

* :func:`train_test_split` - hold back the most recent data and look at it once.
* :func:`walk_forward_splits` / :func:`walk_forward` - repeatedly pick parameters
  on a past window and score them only on the window that follows.
* :func:`deflated_sharpe_ratio` - the probability that a Sharpe ratio is above
  zero *after* allowing for how many settings were tried (Bailey and Lopez de
  Prado, "The Deflated Sharpe Ratio", Journal of Portfolio Management, 2014).

Sharpe ratios in the statistical functions are **per period** (not annualized),
because the formulas depend on the number of observations.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from statistics import NormalDist
from typing import Any

import numpy as np

from quantdeck.data.base import DataFeed
from quantdeck.engine import BacktestEngine
from quantdeck.models import Bar
from quantdeck.strategy import Strategy

_N = NormalDist()
EULER_GAMMA = 0.5772156649015329


# ---------------------------------------------------------------- splits


@dataclass(frozen=True)
class Split:
    """Half-open index ranges ``[train_start, train_end)`` and ``[test_start, test_end)``."""

    train_start: int
    train_end: int
    test_start: int
    test_end: int

    @property
    def train(self) -> range:
        return range(self.train_start, self.train_end)

    @property
    def test(self) -> range:
        return range(self.test_start, self.test_end)


def train_test_split(n: int, test_fraction: float = 0.3) -> Split:
    """Chronological split: the first part trains, the last ``test_fraction`` tests.

    Never shuffles: in time series, shuffling leaks the future into training.
    """
    if not 0 < test_fraction < 1:
        raise ValueError("test_fraction must be between 0 and 1")
    n_test = int(round(n * test_fraction))
    if n_test < 1 or n - n_test < 1:
        raise ValueError(f"Cannot split {n} observations with test_fraction={test_fraction}")
    cut = n - n_test
    return Split(0, cut, cut, n)


def walk_forward_splits(
    n: int,
    train_size: int,
    test_size: int,
    step: int | None = None,
    anchored: bool = False,
) -> list[Split]:
    """Rolling (or anchored) train/test windows that never overlap and move forward.

    Each test window starts right where its train window ends. ``step`` defaults to
    ``test_size`` so the test windows tile the data without overlap. With
    ``anchored=True`` every train window starts at 0 and grows.
    """
    if train_size < 1 or test_size < 1:
        raise ValueError("train_size and test_size must be >= 1")
    step = test_size if step is None else step
    if step < 1:
        raise ValueError("step must be >= 1")
    splits = []
    start = 0
    while start + train_size + test_size <= n:
        train_end = start + train_size
        splits.append(Split(0 if anchored else start, train_end, train_end, train_end + test_size))
        start += step
    if not splits:
        raise ValueError(
            f"{n} observations is too few for train_size={train_size} + test_size={test_size}"
        )
    return splits


# ---------------------------------------------------------------- statistics


def _moments(returns: Sequence[float]) -> tuple[float, float, float, int]:
    r = np.asarray(returns, dtype=float)
    t = len(r)
    if t < 3:
        raise ValueError("Need at least 3 returns")
    sd = r.std(ddof=1)
    if sd == 0:
        raise ValueError("Returns have zero variance; Sharpe ratio is undefined")
    sr = float(r.mean() / sd)
    z = (r - r.mean()) / r.std(ddof=0)
    return sr, float(np.mean(z**3)), float(np.mean(z**4)), t


def sharpe_ratio(returns: Sequence[float]) -> float:
    """Per-period Sharpe ratio (mean over sample standard deviation, risk-free 0)."""
    return _moments(returns)[0]


def probabilistic_sharpe_ratio(
    sharpe: float,
    n_obs: int,
    skew: float = 0.0,
    kurtosis: float = 3.0,
    benchmark_sharpe: float = 0.0,
) -> float:
    """Probability that the true per-period Sharpe exceeds ``benchmark_sharpe``.

    ``kurtosis`` is the raw (non-excess) kurtosis: 3 for normal returns. Fat tails
    and negative skew both lower the result.
    """
    if n_obs < 2:
        raise ValueError("n_obs must be >= 2")
    denom = 1 - skew * sharpe + (kurtosis - 1) / 4 * sharpe**2
    if denom <= 0:
        raise ValueError("Moments give a non-positive variance; check skew and kurtosis")
    return _N.cdf((sharpe - benchmark_sharpe) * math.sqrt(n_obs - 1) / math.sqrt(denom))


def expected_max_sharpe(n_trials: int, sharpe_variance: float) -> float:
    """Sharpe ratio the best of ``n_trials`` skill-less strategies is expected to reach.

    ``sharpe_variance`` is the variance of the per-period Sharpe ratios across the
    trials. With one trial the answer is 0.
    """
    if n_trials < 1:
        raise ValueError("n_trials must be >= 1")
    if sharpe_variance < 0:
        raise ValueError("sharpe_variance must be >= 0")
    if n_trials == 1:
        return 0.0
    g = EULER_GAMMA
    return math.sqrt(sharpe_variance) * (
        (1 - g) * _N.inv_cdf(1 - 1 / n_trials) + g * _N.inv_cdf(1 - 1 / (n_trials * math.e))
    )


def deflated_sharpe_ratio(
    returns: Sequence[float],
    n_trials: int,
    sharpe_variance: float,
) -> float:
    """Deflated Sharpe ratio of the selected strategy's per-period ``returns``.

    It is the probabilistic Sharpe ratio measured against the Sharpe the luckiest
    of ``n_trials`` worthless strategies would be expected to show. Read it as a
    probability: above 0.95 is the usual bar; near 0.5 or below means the result
    is consistent with luck from searching.
    """
    sr, skew, kurt, t = _moments(returns)
    sr0 = expected_max_sharpe(n_trials, sharpe_variance)
    return probabilistic_sharpe_ratio(sr, t, skew, kurt, benchmark_sharpe=sr0)


# ---------------------------------------------------------------- walk-forward runner


class _ListFeed(DataFeed):
    def __init__(self, bars: list[Bar]) -> None:
        self._bars = bars

    def get_bars(self, symbol: str, start: Any, end: Any, timeframe: str = "1d") -> list[Bar]:
        return self._bars


def param_grid(**options: Iterable[Any]) -> list[dict[str, Any]]:
    """Every combination: ``param_grid(fast=[5, 10], slow=[30, 50])`` gives 4 dicts."""
    keys = list(options)
    return [dict(zip(keys, combo, strict=True)) for combo in itertools.product(*options.values())]


def _returns(equity: Sequence[float]) -> list[float]:
    e = np.asarray(equity, dtype=float)
    if len(e) < 2:
        return []
    return list(e[1:] / e[:-1] - 1)


def _safe_sharpe(returns: Sequence[float]) -> float:
    try:
        return sharpe_ratio(returns)
    except ValueError:
        return 0.0


@dataclass
class WindowResult:
    split: Split
    best_params: dict[str, Any]
    train_sharpe: float
    test_sharpe: float
    test_returns: list[float]


@dataclass
class WalkForwardResult:
    windows: list[WindowResult]
    n_trials: int
    trial_sharpes: list[float] = field(repr=False)

    @property
    def oos_returns(self) -> list[float]:
        """All out-of-sample per-period returns, stitched in time order."""
        return [r for w in self.windows for r in w.test_returns]

    @property
    def mean_train_sharpe(self) -> float:
        return float(np.mean([w.train_sharpe for w in self.windows]))

    @property
    def oos_sharpe(self) -> float:
        return _safe_sharpe(self.oos_returns)

    @property
    def deflated_sharpe(self) -> float:
        """Deflated Sharpe of the stitched out-of-sample returns.

        Uses the number of parameter sets tried per window and the variance of
        their in-sample Sharpe ratios (averaged over windows, so differences
        between market regimes are not counted as search noise), so it charges
        for the search.
        """
        return deflated_sharpe_ratio(self.oos_returns, self.n_trials, self.trial_sharpe_variance)

    @property
    def trial_sharpe_variance(self) -> float:
        if self.n_trials < 2:
            return 0.0
        per_window = np.reshape(self.trial_sharpes, (len(self.windows), self.n_trials))
        return float(np.mean(np.var(per_window, axis=1, ddof=1)))


def walk_forward(
    bars: list[Bar],
    strategy_factory: Callable[..., Strategy],
    grid: Sequence[Mapping[str, Any]],
    train_size: int,
    test_size: int,
    warmup: int = 0,
    anchored: bool = False,
    **engine_kwargs: Any,
) -> WalkForwardResult:
    """Pick the best parameters (by in-sample Sharpe) on each train window, score on the next.

    ``strategy_factory(**params)`` must return a fresh strategy. ``warmup`` extra
    bars before each test window are fed to the strategy so indicators are ready;
    they only contain past prices (no look-ahead) and are not scored, but a
    position opened during warm-up is carried into the test window, as it would
    be in live trading. ``engine_kwargs`` go to :class:`BacktestEngine`
    (``starting_cash``, ``slippage_model``, ...).
    """
    if not grid:
        raise ValueError("grid must contain at least one parameter set")
    if warmup < 0:
        raise ValueError("warmup must be >= 0")
    symbol = bars[0].symbol

    def run(params: Mapping[str, Any], segment: list[Bar]) -> list[float]:
        engine = BacktestEngine(
            strategy=strategy_factory(**params),
            data_feed=_ListFeed(segment),
            symbol=symbol,
            start=segment[0].timestamp,
            end=segment[-1].timestamp,
            **engine_kwargs,
        )
        return [p.equity for p in engine.run()]

    splits = walk_forward_splits(len(bars) - warmup, train_size, test_size, anchored=anchored)
    windows: list[WindowResult] = []
    trial_sharpes: list[float] = []
    for s in splits:
        tr0, tr1 = s.train_start + warmup, s.train_end + warmup
        te0, te1 = s.test_start + warmup, s.test_end + warmup
        scored = []
        for params in grid:
            sr = _safe_sharpe(_returns(run(params, bars[tr0 - warmup : tr1])[warmup:]))
            scored.append((sr, dict(params)))
            trial_sharpes.append(sr)
        best_sr, best = max(scored, key=lambda x: x[0])
        test_eq = run(best, bars[te0 - warmup : te1])[warmup:]
        test_ret = _returns(test_eq)
        windows.append(
            WindowResult(
                split=Split(tr0, tr1, te0, te1),
                best_params=best,
                train_sharpe=best_sr,
                test_sharpe=_safe_sharpe(test_ret),
                test_returns=test_ret,
            )
        )
    return WalkForwardResult(windows=windows, n_trials=len(grid), trial_sharpes=trial_sharpes)
