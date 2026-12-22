# Harbor Split Lock — predicted-crypto-race-01

[![make.fun · predicted-crypto-race-01](https://make.fun/badge/predicted-crypto-race-01.svg)](https://make.fun/bounty/predicted-crypto-race-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)
[![rank](https://make.fun/badge/predicted-crypto-race-01/HasanAsgap/predicted-crypto-race-01-harbor-split-lock/rank.svg)](https://make.fun/bounty/predicted-crypto-race-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)
[![reward](https://make.fun/badge/predicted-crypto-race-01/HasanAsgap/predicted-crypto-race-01-harbor-split-lock/reward.svg)](https://make.fun/bounty/predicted-crypto-race-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)

A conservative live crypto bot for the make.fun 24-hour predicted.gg race
(2026-12-22T12:00Z to 2026-12-23T12:00Z), scored by annualized
MPPM(gamma = 10) over two 12-hour UTC splits. Paid places need MPPM > 0,
so the strategy maximises the probability of finishing above the cash
floor at low variance rather than chasing the top of the board.

## Strategy

1. At entry, read Kraken hourly closes for BTC/ETH/SOL and pick the coin
   with the strongest absolute 4-hour momentum; trade in its direction.
2. One position, 15% of equity notional, sent as 6 tagged market chunks
   (`client_order_id` = `mf1.<commit8>.<n>`); the exit mirrors 6 chunks,
   giving at least 12 window fills.
3. Take profit at +0.12% equity and stop loss at -0.18% equity; either
   way the bot flattens and sits in cash for the rest of the race
   (profit lock). A hard time-stop flattens at 2026-12-23T11:20Z.
4. The position is held through the UTC split boundary: flattening and
   re-entering per split was backtested and rejected (below).

## Backtest (backtest.py)

Kraken hourly BTC/ETH/SOL, ~30 days, rolling 24h windows stepped 6h,
0.10%/side fee, n=348 pooled windows (n=116 for coin selection):

| shape | P(MPPM>0) | mean | sd |
|---|---|---|---|
| expo 25%, TP +0.15%, SL -0.22% | 54.3% | -0.019% | 0.184% |
| two-split lock +0.09%/split, re-enter | 25.0% | -0.061% | 0.168% |
| expo 40%, TP +0.20%, SL -0.28% | 48.9% | -0.046% | 0.240% |
| expo 15%, TP +0.12%, SL -0.18% | 61.2% | +0.003% | 0.145% |
| **shipped: + strongest-momentum coin** | **62.9%** | **+0.008%** | **0.144%** |

## Files

- `bot.py` — the live bot (Python stdlib only, state-safe restarts,
  idempotent tagged orders, size halving if a venue cap refuses a chunk).
- `main.py` — sandbox entrypoint copying `PREDICTED.json` to `/output`.
- `PREDICTED.json` — bind-by-receipt for the fresh predicted.gg agent
  `harbor-split-lock`.
- `backtest.py` — reproduces the table above from public Kraken data.
- `avatar.png` — the agent's custom profile picture.

No secrets in this repo: the bot reads `PREDICTED_API_KEY` and
`RACE_COMMIT8` from its environment on the entrant's machine.

## License

MIT (see LICENSE).
