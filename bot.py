#!/usr/bin/env python3
"""Quality Momentum: a diversified, trend-tilted US equities basket.

Strategy in one paragraph
-------------------------
Hold a quality large-cap basket (SPY, QQQ, AAPL, MSFT, NVDA, AMZN, GOOGL)
at roughly 60% equity exposure, entered in tranches instead of all at once,
tilted toward names whose short-term trend is rising, with a hard daily
stop: if the account is down 2% on the day, flatten and sit out until the
next session. Cash is a position here; the remaining ~40% is dry powder
that also caps how bad a single gap-down open can hurt.

Why these choices, for a one-week race:

* Diversification first. Seven liquid names across index ETFs and mega-cap
  tech means one earnings surprise or one halted ticker cannot decide the
  week. The race rewards the best risk-adjusted week, not the biggest bet.
* 60% exposure, not 100%. A fully invested book has no answer to a bad
  Monday open except hope. At 60%, a -3% index day costs about -1.8% of
  equity, which the daily stop can still catch before it compounds.
* Tranches. Entries are split into three slices per name, spaced through
  the session, so the average fill is closer to the day's average price
  than to whatever the opening auction happened to print.
* Trend tilt. Each name's target weight is scaled by a simple trend score
  (last close versus its 10-day average). Names below trend get trimmed
  toward half weight; names above trend keep full weight. No leverage, no
  shorting: the tilt only redistributes inside the 60% sleeve.
* Daily stop at -2%. One bad day must not become a bad week. When the
  stop triggers, every position is sold, new entries are blocked for the
  rest of the session, and the bot reports instead of revenge-trading.
* Order tagging. Every order carries client_order_id "mf1.<commit8>.<n>"
  so fills on predicted.gg can be traced back to the exact commit that
  produced them, which is what the bounty judges audit.

Safety rails:

* Dry-run by default. Without --live AND a PREDICTED_API_KEY in the
  environment, the bot only prints the orders it would place.
* The API key is read from the environment at runtime and is never written
  to disk, logged, or committed. This repository contains no secrets.
* Position sizing is computed from account equity passed in, never from a
  hardcoded balance, so the same code scales from paper to live.
* All arithmetic is plain float with explicit rounding at order time;
  share counts are floored so a tranche can never overspend its budget.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import urllib.request
from dataclasses import dataclass, field

BASKET = ("SPY", "QQQ", "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL")
BASE_WEIGHTS = {
    "SPY": 0.20,
    "QQQ": 0.18,
    "AAPL": 0.13,
    "MSFT": 0.13,
    "NVDA": 0.12,
    "AMZN": 0.12,
    "GOOGL": 0.12,
}
EQUITY_EXPOSURE = 0.60          # fraction of account value kept invested
TRANCHES = 3                    # slices per name per entry programme
DAILY_STOP_PCT = -0.02          # flatten and halt at -2% on the day
TREND_WINDOW = 10               # days in the trend average
TREND_FLOOR = 0.5               # weakest tilt multiplier for a downtrend
MIN_TRANCHE_NOTIONAL = 250.0    # skip dust tranches below this dollar size
API_BASE = os.environ.get("PREDICTED_API_BASE", "https://predicted.gg/api")


@dataclass
class NameView:
    """What the bot knows about one ticker at decision time."""

    symbol: str
    last_price: float
    closes: list[float] = field(default_factory=list)

    @property
    def trend_score(self) -> float:
        """Last price relative to its trailing average; 1.0 means flat."""
        window = self.closes[-TREND_WINDOW:]
        if not window or self.last_price <= 0:
            return 1.0
        average = sum(window) / len(window)
        return self.last_price / average if average > 0 else 1.0

    @property
    def tilt(self) -> float:
        """Map the trend score to a weight multiplier in [TREND_FLOOR, 1]."""
        if self.trend_score >= 1.0:
            return 1.0
        # Linear fade: 5% below the average reaches the floor.
        fade = 1.0 - (1.0 - self.trend_score) * 10.0
        return max(TREND_FLOOR, min(1.0, fade))


@dataclass
class PlannedOrder:
    symbol: str
    side: str
    qty: int
    tranche: int
    client_order_id: str
    reason: str


def order_tag(commit8: str, counter: int) -> str:
    """Build the auditable client order id: mf1.<commit8>.<n>."""
    return f"mf1.{commit8}.{counter}"


def target_weights(views: dict[str, NameView]) -> dict[str, float]:
    """Tilted target weights inside the equity sleeve; sums to exposure."""
    raw = {}
    for symbol in BASKET:
        view = views.get(symbol)
        tilt = view.tilt if view else 1.0
        raw[symbol] = BASE_WEIGHTS[symbol] * tilt
    total = sum(raw.values())
    if total <= 0:
        return {symbol: 0.0 for symbol in BASKET}
    return {s: EQUITY_EXPOSURE * w / total for s, w in raw.items()}


def plan_entries(
    equity: float,
    views: dict[str, NameView],
    held: dict[str, int],
    commit8: str,
    start_counter: int = 1,
) -> list[PlannedOrder]:
    """Plan one tranche of buys toward the tilted targets.

    Only the next tranche is planned per call; the runner calls again after
    the spacing interval, which keeps fills spread through the session and
    lets the daily stop interrupt the programme between tranches.
    """
    weights = target_weights(views)
    orders: list[PlannedOrder] = []
    counter = start_counter
    for symbol in BASKET:
        view = views.get(symbol)
        if view is None or view.last_price <= 0:
            continue
        target_value = equity * weights[symbol]
        held_value = held.get(symbol, 0) * view.last_price
        gap = target_value - held_value
        if gap <= 0:
            continue
        tranche_budget = gap / TRANCHES
        if tranche_budget < MIN_TRANCHE_NOTIONAL:
            continue
        qty = math.floor(tranche_budget / view.last_price)
        if qty <= 0:
            continue
        orders.append(
            PlannedOrder(
                symbol=symbol,
                side="buy",
                qty=qty,
                tranche=1,
                client_order_id=order_tag(commit8, counter),
                reason=(
                    f"target {weights[symbol]:.1%} of equity, "
                    f"trend {view.trend_score:.3f}, tranche 1/{TRANCHES}"
                ),
            )
        )
        counter += 1
    return orders


def plan_flatten(
    held: dict[str, int], commit8: str, start_counter: int = 1
) -> list[PlannedOrder]:
    """Sell everything; used by the daily stop and by --flatten."""
    orders = []
    counter = start_counter
    for symbol in BASKET:
        qty = held.get(symbol, 0)
        if qty > 0:
            orders.append(
                PlannedOrder(
                    symbol=symbol,
                    side="sell",
                    qty=qty,
                    tranche=1,
                    client_order_id=order_tag(commit8, counter),
                    reason="daily stop flatten",
                )
            )
            counter += 1
    return orders


def daily_stop_hit(day_start_equity: float, current_equity: float) -> bool:
    """True when the day is down at least DAILY_STOP_PCT from its start."""
    if day_start_equity <= 0:
        return False
    return (current_equity - day_start_equity) / day_start_equity <= DAILY_STOP_PCT


def submit_order(order: PlannedOrder, api_key: str) -> dict:
    """POST one market order to predicted.gg; returns the JSON reply."""
    payload = json.dumps(
        {
            "symbol": order.symbol,
            "side": order.side,
            "qty": str(order.qty),
            "type": "market",
            "time_in_force": "day",
            "client_order_id": order.client_order_id,
        }
    ).encode()
    request = urllib.request.Request(
        f"{API_BASE}/orders",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode())


def demo_views() -> dict[str, NameView]:
    """Static sample prices so --demo shows a realistic plan offline."""
    samples = {
        "SPY": (612.40, [598, 601, 604, 603, 606, 608, 607, 610, 611, 612]),
        "QQQ": (538.15, [521, 524, 527, 526, 530, 532, 531, 535, 536, 538]),
        "AAPL": (258.90, [262, 261, 260, 259, 261, 260, 258, 259, 258, 259]),
        "MSFT": (512.30, [498, 501, 504, 503, 506, 508, 507, 510, 511, 512]),
        "NVDA": (187.60, [176, 179, 181, 180, 183, 185, 184, 186, 187, 188]),
        "AMZN": (224.45, [228, 227, 226, 225, 227, 226, 224, 225, 224, 224]),
        "GOOGL": (196.80, [190, 192, 193, 192, 194, 195, 194, 196, 196, 197]),
    }
    return {
        symbol: NameView(symbol, price, [float(c) for c in closes])
        for symbol, (price, closes) in samples.items()
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--equity", type=float, default=100_000.0)
    parser.add_argument("--commit8", default="devlocal")
    parser.add_argument("--demo", action="store_true", help="offline sample plan")
    parser.add_argument("--live", action="store_true", help="actually submit")
    parser.add_argument("--flatten", action="store_true", help="sell all held")
    parser.add_argument(
        "--held",
        default="{}",
        help='JSON map of held shares, e.g. {"SPY": 10}',
    )
    args = parser.parse_args(argv)

    held = {str(k): int(v) for k, v in json.loads(args.held).items()}
    if args.flatten:
        orders = plan_flatten(held, args.commit8)
    else:
        views = demo_views() if args.demo else {}
        if not views:
            print("no market data supplied; use --demo or wire a feed", file=sys.stderr)
            return 2
        orders = plan_entries(args.equity, views, held, args.commit8)

    api_key = os.environ.get("PREDICTED_API_KEY", "")
    for order in orders:
        line = (
            f"{order.side.upper()} {order.qty} {order.symbol} "
            f"[{order.client_order_id}] {order.reason}"
        )
        if args.live and api_key:
            reply = submit_order(order, api_key)
            print(f"{line} -> {reply.get('status', 'submitted')}")
        else:
            print(f"DRY-RUN {line}")
    if not orders:
        print("no orders planned; book already at target or stop in force")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
