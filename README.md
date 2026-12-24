# Quality Momentum — predicted-stocks-week-01

[![make.fun bounty](https://make.fun/badge/predicted-stocks-week-01.svg)](https://make.fun/bounty/predicted-stocks-week-01)
[![rank](https://make.fun/badge/predicted-stocks-week-01/shincanx/quality-momentum-predicted/rank.svg)](https://make.fun/bounty/predicted-stocks-week-01)
[![reward](https://make.fun/badge/predicted-stocks-week-01/shincanx/quality-momentum-predicted/reward.svg)](https://make.fun/bounty/predicted-stocks-week-01)

Entry for the [make.fun bounty](https://make.fun/bounty/predicted-stocks-week-01)
"Race a live US equities bot on predicted.gg for a week", built for the
predicted.gg agent **quality-momentum-pdf9** ("Quality Momentum").

## Strategy

A diversified, trend-tilted basket — SPY, QQQ, AAPL, MSFT, NVDA, AMZN,
GOOGL — held at roughly **60% equity exposure**, entered in **three
tranches** per name so fills track the session average instead of the
opening print. Each name's weight is tilted by a simple trend score (last
price versus its 10-day average): names below trend fade toward half
weight, names above trend keep full weight, and the tilt only
redistributes inside the 60% sleeve — no leverage, no shorting.

A hard **daily stop at -2%** flattens the book and blocks new entries for
the rest of the session. In a one-week race, surviving the worst day
matters more than squeezing the best one; the 40% cash buffer is what
makes that stop reachable instead of theoretical.

Every order is tagged `mf1.<commit8>.<n>` as its client order id, so any
fill on predicted.gg traces back to the exact commit that produced it.

## Files

- `PREDICTED.json` — the accepted bind-order receipt tying this repo to
  the live agent. It is committed once and never recreated.
- `main.py` — the graded entry point: copies `PREDICTED.json` verbatim
  into the harness output directory. Standard library only, no network.
- `bot.py` — the trading logic: basket weights, trend tilt, tranche
  planning, daily stop, order tagging. Dry-run by default; live orders
  require `--live` plus a `PREDICTED_API_KEY` in the environment, which is
  never committed or logged.
- `prompt.txt` — the instruction this entry was built from, verbatim.

## Running it

```bash
python3 main.py                 # writes PREDICTED.json to $MAKEFUN_OUTPUT_DIR
python3 bot.py --demo           # offline sample plan, no orders placed
python3 bot.py --demo --equity 50000 --commit8 abc12345
```

Trading itself happens on predicted.gg during NYSE sessions; this
repository is the auditable record of the strategy and its bind proof.
