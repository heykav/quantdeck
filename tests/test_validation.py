import math
from pathlib import Path

import numpy as np
import pytest
from helpers import gapless_random_walk

from quantdeck.strategy import Strategy
from quantdeck.validation import (
    deflated_sharpe_ratio,
    expected_max_sharpe,
    param_grid,
    probabilistic_sharpe_ratio,
    sharpe_ratio,
    train_test_split,
    walk_forward,
    walk_forward_splits,
)


def test_train_test_split_is_chronological():
    s = train_test_split(100, 0.3)
    assert (s.train_start, s.train_end, s.test_start, s.test_end) == (0, 70, 70, 100)
    with pytest.raises(ValueError):
        train_test_split(1, 0.5)


def test_rolling_splits_never_leak_and_tile():
    splits = walk_forward_splits(100, train_size=40, test_size=20)
    assert [(s.train_start, s.test_start, s.test_end) for s in splits] == [
        (0, 40, 60),
        (20, 60, 80),
        (40, 80, 100),
    ]
    for s in splits:
        assert s.train_end == s.test_start
        assert max(s.train) < min(s.test)


def test_anchored_splits_start_at_zero():
    splits = walk_forward_splits(100, 40, 30, anchored=True)
    assert all(s.train_start == 0 for s in splits)
    assert [s.train_end for s in splits] == [40, 70]


def test_too_short_raises():
    with pytest.raises(ValueError):
        walk_forward_splits(10, 8, 5)


def test_psr_matches_hand_calculation():
    # normal returns: denominator = 1 + SR^2/2
    sr, n = 0.1, 252
    expected = 0.5 * (1 + math.erf(sr * math.sqrt(n - 1) / math.sqrt(1 + sr**2 / 2) / math.sqrt(2)))
    assert probabilistic_sharpe_ratio(sr, n) == pytest.approx(expected)
    assert probabilistic_sharpe_ratio(0.0, n) == pytest.approx(0.5)
    # negative skew and fat tails make the same Sharpe less convincing
    assert probabilistic_sharpe_ratio(sr, n, skew=-1, kurtosis=6) < expected


def test_expected_max_sharpe_reference_values():
    assert expected_max_sharpe(1, 0.5) == 0.0
    # grows with trials and with dispersion
    assert expected_max_sharpe(100, 1.0) > expected_max_sharpe(10, 1.0) > 0
    assert expected_max_sharpe(10, 4.0) == pytest.approx(2 * expected_max_sharpe(10, 1.0))
    # Bailey & Lopez de Prado (2014) approximation for N=1000, V=1 is about 3.26
    assert expected_max_sharpe(1000, 1.0) == pytest.approx(3.26, abs=0.01)


def test_deflated_sharpe_penalises_many_trials():
    rng = np.random.default_rng(0)
    r = rng.normal(0.001, 0.01, 1000)
    one = deflated_sharpe_ratio(r, n_trials=1, sharpe_variance=0.0)
    assert one == pytest.approx(probabilistic_sharpe_ratio(sharpe_ratio(r), 1000, *_sk(r)))
    many = deflated_sharpe_ratio(r, n_trials=200, sharpe_variance=0.002)
    assert many < one


def _sk(r):
    z = (r - r.mean()) / r.std()
    return float(np.mean(z**3)), float(np.mean(z**4))


def test_deflated_sharpe_flags_selection_from_noise():
    # 100 pure-noise strategies; pick the best one in sample. DSR should not call it skill.
    rng = np.random.default_rng(42)
    trials = rng.normal(0, 0.01, size=(100, 500))
    srs = [sharpe_ratio(t) for t in trials]
    best = trials[int(np.argmax(srs))]
    naive = probabilistic_sharpe_ratio(sharpe_ratio(best), 500, *_sk(best))
    dsr = deflated_sharpe_ratio(best, 100, float(np.var(srs, ddof=1)))
    assert naive > 0.99  # looks like near-certain skill if you forget the search
    assert dsr < 0.95  # fails the usual bar once the 100 trials are accounted for
    assert naive - dsr > 0.3


def test_param_grid():
    assert param_grid(a=[1, 2], b=["x"]) == [{"a": 1, "b": "x"}, {"a": 2, "b": "x"}]


class Momentum(Strategy):
    def __init__(self, lookback: int) -> None:
        self.lookback = lookback

    def on_start(self):
        self.closes = []

    def on_bar(self, bar):
        self.closes.append(bar.close)
        if len(self.closes) <= self.lookback:
            return
        up = bar.close > self.closes[-1 - self.lookback]
        if up and self.position == 0:
            self.buy(int(self.cash * 0.9 // bar.close))
        elif not up and self.position > 0:
            self.sell(self.position)


def test_walk_forward_end_to_end():
    bars = gapless_random_walk(300)
    res = walk_forward(
        bars,
        Momentum,
        param_grid(lookback=[3, 10, 20]),
        train_size=100,
        test_size=50,
        warmup=20,
        starting_cash=10_000,
    )
    assert len(res.windows) == 3
    assert res.n_trials == 3 and len(res.trial_sharpes) == 9
    for w in res.windows:
        assert w.split.train_end == w.split.test_start
        assert w.best_params["lookback"] in (3, 10, 20)
        assert len(w.test_returns) == 49
    assert len(res.oos_returns) == 147
    assert 0.0 <= res.deflated_sharpe <= 1.0 or math.isnan(res.deflated_sharpe)


EXAMPLE_DATA = Path(__file__).resolve().parent.parent / "examples/data/BTCUSDT_1d_2021-2025.csv"


@pytest.mark.skipif(not EXAMPLE_DATA.exists(), reason="real-data sample not shipped in sdist")
def test_real_data_walk_forward_example_runs():
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "examples"))
    from walk_forward_btc import run

    res = run()
    assert len(res.windows) == 7 and res.n_trials == len(__import__("walk_forward_btc").GRID)
    assert 0.0 <= res.deflated_sharpe <= 1.0
