"""Trading cost models: slippage (how far from the open you fill) and commission.

The paper broker asks a *slippage model* how many basis points against you each
fill lands, and a *commission model* what fee to charge for it. Mix and match:

    PaperBroker(
        slippage_model=SqrtImpactSlippage(half_spread_bps=2, impact_coef=0.1),
        commission_model=PercentCommission(bps=10, minimum=1.0),
    )

All models are deliberately simple and transparent. They are approximations, not
a simulation of any real venue's order book; pick parameters that match the
market and size you trade, and test how sensitive your results are to them.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol

from quantdeck.models import Bar


class SlippageModel(Protocol):
    def slippage_bps(self, qty: float, bar: Bar) -> float:
        """Basis points against the trader for a fill of ``qty`` at ``bar``'s open."""
        ...


class CommissionModel(Protocol):
    def commission(self, qty: float, price: float) -> float:
        """Fee charged for one fill of ``qty`` units at ``price``."""
        ...


def _check_non_negative(**values: float) -> None:
    for name, v in values.items():
        if not math.isfinite(v) or v < 0:
            raise ValueError(f"{name} must be a finite number >= 0, got {v!r}")


@dataclass(frozen=True)
class FixedSlippage:
    """The same number of basis points on every fill (the broker's default)."""

    bps: float = 5.0

    def __post_init__(self) -> None:
        _check_non_negative(bps=self.bps)

    def slippage_bps(self, qty: float, bar: Bar) -> float:
        return self.bps


@dataclass(frozen=True)
class SqrtImpactSlippage:
    """Half the bid-ask spread plus a square-root market-impact term.

    ``bps = half_spread_bps + impact_coef * 10_000 * sqrt(qty / bar.volume)``

    The square-root law (impact grows with the square root of the share of the
    day's volume you trade) is a widely used empirical rule of thumb. With
    ``impact_coef=0.1``, trading 1% of a bar's volume costs an extra 100 bps.
    If the bar has no volume, ``max_bps`` is used, so a thin bar never looks free.
    """

    half_spread_bps: float = 2.0
    impact_coef: float = 0.1
    max_bps: float = 500.0

    def __post_init__(self) -> None:
        _check_non_negative(
            half_spread_bps=self.half_spread_bps,
            impact_coef=self.impact_coef,
            max_bps=self.max_bps,
        )

    def slippage_bps(self, qty: float, bar: Bar) -> float:
        if bar.volume <= 0:
            return self.max_bps
        bps = self.half_spread_bps + self.impact_coef * 10_000 * math.sqrt(qty / bar.volume)
        return min(bps, self.max_bps)


@dataclass(frozen=True)
class FlatCommission:
    """A fixed fee per fill, regardless of size (the broker's default)."""

    amount: float = 0.0

    def __post_init__(self) -> None:
        _check_non_negative(amount=self.amount)

    def commission(self, qty: float, price: float) -> float:
        return self.amount


@dataclass(frozen=True)
class PercentCommission:
    """A fee in basis points of the traded value, with an optional minimum.

    ``PercentCommission(bps=10)`` is a 0.1% fee, typical of a crypto taker fee.
    """

    bps: float = 10.0
    minimum: float = 0.0

    def __post_init__(self) -> None:
        _check_non_negative(bps=self.bps, minimum=self.minimum)

    def commission(self, qty: float, price: float) -> float:
        return max(qty * price * self.bps / 10_000, self.minimum)


@dataclass(frozen=True)
class PerShareCommission:
    """A fee per unit traded, with an optional minimum and a cap as a share of value.

    ``max_pct`` caps the fee at that fraction of the traded value (e.g. 0.01 for 1%),
    the way several equity brokers price small orders. ``None`` means no cap.
    """

    per_share: float = 0.005
    minimum: float = 0.0
    max_pct: float | None = None

    def __post_init__(self) -> None:
        _check_non_negative(per_share=self.per_share, minimum=self.minimum)
        if self.max_pct is not None:
            _check_non_negative(max_pct=self.max_pct)

    def commission(self, qty: float, price: float) -> float:
        fee = max(qty * self.per_share, self.minimum)
        if self.max_pct is not None:
            fee = min(fee, qty * price * self.max_pct)
        return fee
