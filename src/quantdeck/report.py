"""Self-contained HTML tear sheet for a backtest.

``write_tearsheet(path, ...)`` writes one HTML file with no scripts and no external
assets: inline SVG charts (equity, optional benchmark, drawdown, monthly returns),
the headline metrics, the cost breakdown and the fill log. It opens in any browser,
can be emailed or attached, and renders the same offline.

Every number in it is computed from the equity curve and fills you pass in.
"""

from __future__ import annotations

import html
import math
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from quantdeck.engine import EquityPoint
from quantdeck.metrics import Metrics, compute_metrics, compute_trade_pnls
from quantdeck.models import Fill

_W, _H, _PAD = 760, 240, 44


def drawdown_series(equity: Sequence[float]) -> list[float]:
    """Drawdown at each point as a fraction of the running peak (0 or negative)."""
    out, peak = [], -math.inf
    for v in equity:
        peak = max(peak, v)
        out.append(v / peak - 1 if peak > 0 else 0.0)
    return out


def monthly_returns(curve: Sequence[EquityPoint]) -> dict[tuple[int, int], float]:
    """Return per calendar month, from the last equity of the previous month (or the start)."""
    last: dict[tuple[int, int], float] = {}
    for p in curve:
        last[(p.timestamp.year, p.timestamp.month)] = p.equity
    out: dict[tuple[int, int], float] = {}
    prev = curve[0].equity if curve else 0.0
    for key in sorted(last):
        out[key] = last[key] / prev - 1 if prev > 0 else 0.0
        prev = last[key]
    return out


def _path(xs: Sequence[float], ys: Sequence[float], lo: float, hi: float) -> str:
    span = hi - lo or 1.0
    n = max(len(xs) - 1, 1)
    pts = []
    for i, y in enumerate(ys):
        x = _PAD + (_W - 2 * _PAD) * i / n
        yy = _H - _PAD + (-(y - lo) / span) * (_H - 2 * _PAD)
        pts.append(f"{x:.1f},{yy:.1f}")
    return "M" + " L".join(pts)


def _line_chart(
    title: str,
    series: list[tuple[str, Sequence[float], str]],
    dates: Sequence[datetime],
    fmt: str,
    fill_area: bool = False,
) -> str:
    allv = [v for _, ys, _ in series for v in ys]
    lo, hi = min(allv), max(allv)
    if fill_area:
        hi = max(hi, 0.0)
    parts = [
        f'<svg viewBox="0 0 {_W} {_H}" role="img" aria-label="{html.escape(title)}">',
    ]
    for k in range(5):
        v = lo + (hi - lo) * k / 4
        y = _H - _PAD - (_H - 2 * _PAD) * k / 4
        parts.append(
            f'<line x1="{_PAD}" x2="{_W - _PAD}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>'
            f'<text x="{_PAD - 6}" y="{y + 4:.1f}" class="ax" text-anchor="end">'
            f"{fmt.format(v)}</text>"
        )
    if dates:
        for i in (0, len(dates) // 2, len(dates) - 1):
            x = _PAD + (_W - 2 * _PAD) * i / max(len(dates) - 1, 1)
            parts.append(
                f'<text x="{x:.1f}" y="{_H - _PAD + 18}" class="ax" text-anchor="middle">'
                f"{dates[i].date().isoformat()}</text>"
            )
    xs = list(range(len(dates)))
    for _name, ys, cls in series:
        d = _path(xs, ys, lo, hi)
        if fill_area:
            span = hi - lo or 1.0
            y0 = _H - _PAD - (0 - lo) / span * (_H - 2 * _PAD)
            parts.append(
                f'<path d="{d} L{_W - _PAD},{y0:.1f} L{_PAD},{y0:.1f} Z" class="{cls} area"/>'
            )
        parts.append(f'<path d="{d}" class="{cls}"/>')
    parts.append("</svg>")
    legend = "".join(
        f'<span class="key"><i class="{cls}"></i>{html.escape(name)}</span>'
        for name, _, cls in series
    )
    return (
        f"<figure><figcaption>{html.escape(title)} {legend}</figcaption>{''.join(parts)}</figure>"
    )


def _monthly_table(months: dict[tuple[int, int], float]) -> str:
    years = sorted({y for y, _ in months})
    head = "".join(f"<th>{m}</th>" for m in "J F M A M J J A S O N D".split()) + "<th>Year</th>"
    rows = []
    for y in years:
        cells, year_growth = [], 1.0
        for m in range(1, 13):
            r = months.get((y, m))
            if r is None:
                cells.append("<td></td>")
                continue
            year_growth *= 1 + r
            cls = "pos" if r > 0 else "neg" if r < 0 else ""
            cells.append(f'<td class="{cls}">{r * 100:.1f}</td>')
        yr = year_growth - 1
        ycls = "pos" if yr > 0 else "neg" if yr < 0 else ""
        rows.append(
            f'<tr><th>{y}</th>{"".join(cells)}<td class="{ycls} yr">{yr * 100:.1f}</td></tr>'
        )
    return f'<table class="months"><tr><th></th>{head}</tr>{"".join(rows)}</table>'


def _fmt_ratio(x: float) -> str:
    return "inf" if math.isinf(x) else f"{x:.2f}"


_CSS = """
:root{--bg:#fbfbf9;--fg:#1d1f1c;--mute:#6b6f68;--line:#e3e4df;--acc:#1f7a4d;--bm:#8a8f86;
--neg:#b4402f;--pos:#1f7a4d;--card:#fff}
@media (prefers-color-scheme:dark){:root{--bg:#141614;--fg:#e8e9e5;--mute:#9a9e96;
--line:#2c2f2b;--acc:#4fbf87;--bm:#7d8279;--neg:#e2735f;--pos:#4fbf87;--card:#1b1e1b}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);
font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
main{max-width:860px;margin:0 auto;padding:32px 16px 64px}
h1{font-size:24px;margin:0 0 4px}.sub{color:var(--mute);margin:0 0 24px}
h2{font-size:16px;margin:32px 0 10px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 12px}
.kpi b{display:block;font-size:20px;font-variant-numeric:tabular-nums}
.kpi span{color:var(--mute);font-size:12px}
figure{margin:16px 0;background:var(--card);border:1px solid var(--line);border-radius:8px;
padding:10px}figcaption{font-weight:600;font-size:13px;margin-bottom:4px}
svg{width:100%;height:auto;display:block}
.grid{stroke:var(--line)}.ax{fill:var(--mute);font-size:11px}
path{fill:none;stroke-width:1.6}.s-eq{stroke:var(--acc)}.s-bm{stroke:var(--bm);stroke-dasharray:4 3}
.s-dd{stroke:var(--neg)}.area{stroke:none;fill:var(--neg);opacity:.15}
.key{font-weight:400;color:var(--mute);margin-left:12px;font-size:12px}
.key i{display:inline-block;width:14px;height:2px;margin-right:4px;vertical-align:middle;
background:var(--acc)}.key i.s-bm{background:var(--bm)}.key i.s-dd{background:var(--neg)}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;font-size:13px}
th,td{padding:4px 6px;border-bottom:1px solid var(--line);text-align:right}
th:first-child,td:first-child{text-align:left}.pos{color:var(--pos)}.neg{color:var(--neg)}
.yr{font-weight:600}.note{color:var(--mute);font-size:12px;margin-top:32px}
"""


def render_tearsheet(
    curve: Sequence[EquityPoint],
    fills: Sequence[Fill],
    title: str = "Backtest tear sheet",
    periods_per_year: int = 252,
    benchmark: Sequence[float] | None = None,
    benchmark_name: str = "Benchmark",
    notes: str = "",
    max_fills: int = 200,
) -> str:
    """Return the tear sheet as an HTML string. ``benchmark`` is an equity series
    aligned one-to-one with ``curve`` (e.g. buy-and-hold run through the same engine)."""
    if not curve:
        raise ValueError("curve is empty")
    if benchmark is not None and len(benchmark) != len(curve):
        raise ValueError("benchmark must have one value per equity point")
    equity = [p.equity for p in curve]
    dates = [p.timestamp for p in curve]
    m: Metrics = compute_metrics(equity, compute_trade_pnls(list(fills)), periods_per_year)

    kpis = [
        ("Total return", f"{m.total_return_pct:.2f}%"),
        ("CAGR", f"{m.cagr_pct:.2f}%"),
        ("Sharpe", f"{m.sharpe:.2f}"),
        ("Sortino", f"{m.sortino:.2f}"),
        ("Max drawdown", f"{m.max_drawdown_pct:.2f}%"),
        ("Volatility (ann.)", f"{m.volatility_pct:.2f}%"),
        ("Win rate", f"{m.win_rate_pct:.1f}%"),
        ("Profit factor", _fmt_ratio(m.profit_factor)),
        ("Round trips", str(m.num_trades)),
        ("Ending equity", f"{equity[-1]:,.2f}"),
    ]
    if benchmark is not None:
        bm = compute_metrics(list(benchmark), [], periods_per_year)
        kpis.append((f"{benchmark_name} return", f"{bm.total_return_pct:.2f}%"))
    kpi_html = "".join(
        f'<div class="kpi"><b>{html.escape(v)}</b><span>{html.escape(k)}</span></div>'
        for k, v in kpis
    )

    eq_series: list[tuple[str, Sequence[float], str]] = [("Strategy", equity, "s-eq")]
    if benchmark is not None:
        eq_series.append((benchmark_name, list(benchmark), "s-bm"))
    eq_chart = _line_chart("Equity", eq_series, dates, "{:,.0f}")
    dd = [d * 100 for d in drawdown_series(equity)]
    dd_chart = _line_chart("Drawdown (%)", [("Strategy", dd, "s-dd")], dates, "{:.0f}%", True)

    commission = sum(f.commission for f in fills)
    slippage = sum(f.slippage_cost for f in fills)
    traded = sum(f.qty * f.price for f in fills)
    costs = (
        "<table>"
        f"<tr><td>Fills</td><td>{len(fills)}</td></tr>"
        f"<tr><td>Traded value</td><td>{traded:,.2f}</td></tr>"
        f"<tr><td>Commission paid</td><td>{commission:,.2f}</td></tr>"
        f"<tr><td>Slippage paid</td><td>{slippage:,.2f}</td></tr>"
        f"<tr><td>Total costs, % of starting equity</td>"
        f"<td>{(commission + slippage) / equity[0] * 100 if equity[0] else 0:.2f}%</td></tr>"
        "</table>"
    )

    shown = list(fills)[:max_fills]
    fill_rows = "".join(
        f"<tr><td>{f.timestamp.date().isoformat()}</td><td>{html.escape(f.symbol)}</td>"
        f"<td>{f.side.value}</td><td>{f.qty:,.6g}</td><td>{f.price:,.2f}</td>"
        f"<td>{f.commission:,.2f}</td><td>{f.slippage_cost:,.2f}</td></tr>"
        for f in shown
    )
    more = (
        f'<p class="note">Showing the first {max_fills} of {len(fills)} fills.</p>'
        if len(fills) > max_fills
        else ""
    )
    fills_html = (
        '<div class="scroll"><table><tr><th>Date</th><th>Symbol</th><th>Side</th><th>Qty</th>'
        f"<th>Price</th><th>Commission</th><th>Slippage</th></tr>{fill_rows}</table></div>{more}"
    )

    sub = (
        f"{dates[0].date().isoformat()} to {dates[-1].date().isoformat()} · {len(curve)} bars · "
        f"{periods_per_year} periods per year"
    )
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title><style>{_CSS}</style></head>
<body><main>
<h1>{html.escape(title)}</h1><p class="sub">{html.escape(sub)}</p>
<div class="kpis">{kpi_html}</div>
{eq_chart}{dd_chart}
<h2>Monthly returns (%)</h2><div class="scroll">{_monthly_table(monthly_returns(curve))}</div>
<h2>Costs</h2>{costs}
<h2>Fills</h2>{fills_html}
<p class="note">{html.escape(notes)} Generated by QuantDeck from a backtest. Past or simulated
performance does not predict future results. Not financial advice.</p>
</main></body></html>
"""


def write_tearsheet(
    path: str | Path,
    curve: Sequence[EquityPoint],
    fills: Sequence[Fill],
    title: str = "Backtest tear sheet",
    periods_per_year: int = 252,
    benchmark: Sequence[float] | None = None,
    benchmark_name: str = "Benchmark",
    notes: str = "",
) -> Path:
    """Write :func:`render_tearsheet` output to ``path`` and return the path."""
    out = Path(path)
    out.write_text(
        render_tearsheet(curve, fills, title, periods_per_year, benchmark, benchmark_name, notes),
        encoding="utf-8",
    )
    return out
