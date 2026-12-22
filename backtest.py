#!/usr/bin/env python3
"""Backtest that chose the Harbor Split Lock parameters.

Data: Kraken public hourly closes, BTC/ETH/SOL, last ~30 days (721 bars).
Windows: rolling 24h, stepped 6h. Fee 0.10% per side on notional.
Direction: sign of 4h momentum at entry. TP/SL are equity fractions;
hitting either flattens to cash for the rest of the window, so the
window return is what MPPM(gamma=10) sees (its variance penalty at
these magnitudes is ~0.0006%, so P(return>0) ~= P(MPPM>0)).

Results (2026-12-22 run, n=348 windows pooled / n=116 strongest-coin):
  a) one position, expo 25%, TP +0.15%, SL -0.22%   P=54.3% mean -0.019%
  b) two splits, flatten at boundary + re-enter,
     expo 25%, lock +0.09%/split, SL -0.15%/split  P=25.0% mean -0.061%
  c) one position, expo 40%, TP +0.20%, SL -0.28%   P=48.9% mean -0.046%
  d) one position, expo 15%, TP +0.12%, SL -0.18%   P=61.2% mean +0.003%
  d + strongest-|momentum| coin selection            P=62.9% mean +0.008%
     sd 0.144%  <- shipped
The split-lock shape (b) loses: the second round trip pays fees again
and a stop in either split outweighs a lock in the other.
"""

import json
import statistics
import urllib.request

FEE = 0.0010
PAIRS = {"BTC-USD": "XBTUSD", "ETH-USD": "ETHUSD", "SOL-USD": "SOLUSD"}


def closes(pair):
    url = f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval=60"
    with urllib.request.urlopen(url, timeout=30) as resp:
        rows = list(json.load(resp)["result"].values())[0]
    return [float(r[4]) for r in rows]


def one_position(prices, start, hours, expo, tp, sl):
    direction = 1 if prices[start] >= prices[start - 4] else -1
    entry = prices[start]
    for h in range(1, hours + 1):
        equity = expo * (direction * (prices[start + h] / entry - 1) - 2 * FEE)
        if equity >= tp:
            return tp
        if equity <= -sl:
            return -sl
    return expo * (direction * (prices[start + hours] / entry - 1) - 2 * FEE)


def report(name, returns):
    pos = sum(r > 0 for r in returns) / len(returns)
    print(
        f"{name}: n={len(returns)} P(>0)={pos:.3f} "
        f"mean={statistics.mean(returns) * 100:+.4f}% "
        f"sd={statistics.pstdev(returns) * 100:.4f}%"
    )


def main():
    data = {sym: closes(pair) for sym, pair in PAIRS.items()}
    starts = range(4, min(len(v) for v in data.values()) - 24, 6)

    def pooled(fn):
        return [fn(p, s) for p in data.values() for s in starts]

    report("a expo25 TP.15 SL.22", pooled(lambda p, s: one_position(p, s, 24, 0.25, 0.0015, 0.0022)))
    report(
        "b two-split lock.09",
        pooled(lambda p, s: one_position(p, s, 12, 0.25, 0.0009, 0.0015)
               + one_position(p, s + 12, 12, 0.25, 0.0009, 0.0015)),
    )
    report("c expo40 TP.20 SL.28", pooled(lambda p, s: one_position(p, s, 24, 0.40, 0.0020, 0.0028)))
    report("d expo15 TP.12 SL.18", pooled(lambda p, s: one_position(p, s, 24, 0.15, 0.0012, 0.0018)))

    picked = []
    for s in starts:
        sym = max(data, key=lambda k: abs(data[k][s] / data[k][s - 4] - 1))
        picked.append(one_position(data[sym], s, 24, 0.15, 0.0012, 0.0018))
    report("d + strongest momentum coin (shipped)", picked)


if __name__ == "__main__":
    main()
