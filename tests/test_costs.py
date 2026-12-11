import math

import pytest
from helpers import FixedFeed, bars_from_opens_closes, make_bar

from quantdeck.broker.paper import PaperBroker
from quantdeck.costs import (
    FixedSlippage,
    FlatCommission,
    PercentCommission,
    PerShareCommission,
    SqrtImpactSlippage,
)
from quantdeck.engine import BacktestEngine
from quantdeck.models import Order, OrderSide
from quantdeck.strategy import Strategy


def test_percent_commission_and_minimum():
    c = PercentCommission(bps=10, minimum=2.0)
    assert c.commission(10, 1000) == pytest.approx(10.0)  # 0.1% of 10,000
    assert c.commission(1, 100) == 2.0  # 0.10 raised to the minimum


def test_per_share_commission_with_cap():
    c = PerShareCommission(per_share=0.01, minimum=1.0, max_pct=0.01)
    assert c.commission(500, 50) == pytest.approx(5.0)
    assert c.commission(10, 50) == pytest.approx(1.0)
    assert c.commission(10, 5) == pytest.approx(0.5)  # min 1.0 capped at 1% of $50


def test_sqrt_impact_grows_with_size_and_is_capped():
    m = SqrtImpactSlippage(half_spread_bps=2, impact_coef=0.1, max_bps=300)
    bar = make_bar(0, 100)  # volume 1000
    assert m.slippage_bps(10, bar) == pytest.approx(2 + 1000 * math.sqrt(0.01))  # 102
    assert m.slippage_bps(0.001, bar) < m.slippage_bps(1, bar)
    assert m.slippage_bps(1000, bar) == 300
    bar.volume = 0
    assert m.slippage_bps(1, bar) == 300


def test_rejects_negative_parameters():
    with pytest.raises(ValueError):
        PercentCommission(bps=-1)
    with pytest.raises(ValueError):
        FixedSlippage(bps=float("nan"))


def test_broker_uses_models_and_tracks_costs():
    b = PaperBroker(
        starting_cash=10_000,
        slippage_model=FixedSlippage(100),  # 1%
        commission_model=PercentCommission(bps=10),
    )
    b.submit_order(Order("TEST", OrderSide.BUY, 10))
    (fill,) = b.process_bar(make_bar(0, 100))
    assert fill.price == pytest.approx(101.0)
    assert fill.commission == pytest.approx(1.01)
    assert fill.slippage_cost == pytest.approx(10.0)
    assert b.cash == pytest.approx(10_000 - 1010 - 1.01)
    assert b.total_commission == pytest.approx(1.01)
    assert b.total_slippage == pytest.approx(10.0)


def test_defaults_match_legacy_arguments():
    a = PaperBroker(slippage_bps=7, commission=3)
    b = PaperBroker(slippage_model=FixedSlippage(7), commission_model=FlatCommission(3))
    for br in (a, b):
        br.submit_order(Order("TEST", OrderSide.BUY, 5))
    fa, fb = a.process_bar(make_bar(0, 50)), b.process_bar(make_bar(0, 50))
    assert fa == fb and a.cash == b.cash


class BuyOnce(Strategy):
    def on_bar(self, bar):
        if not getattr(self, "_done", False):
            self._done = True
            self.buy(10)


def test_engine_passes_models_through():
    bars = bars_from_opens_closes([100, 100, 100], [100, 100, 100])
    eng = BacktestEngine(
        BuyOnce(),
        FixedFeed(bars),
        "TEST",
        "2024-01-01",
        "2024-01-03",
        starting_cash=10_000,
        slippage_model=FixedSlippage(0),
        commission_model=PercentCommission(bps=50),
    )
    curve = eng.run()
    assert curve[-1].equity == pytest.approx(10_000 - 5.0)
