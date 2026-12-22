#!/usr/bin/env python3
"""Harbor Split Lock — conservative momentum-lock bot for predicted-crypto-race-01.

Strategy (chosen by the backtest in backtest.py, Kraken hourly BTC/ETH/SOL,
rolling 24h windows, 0.10%/side fee):
  * Pick the coin with the strongest absolute 4h momentum, trade its sign.
  * One position only, 15% of equity notional, split into 6 tagged chunks.
  * Take profit at +0.12% equity, stop loss at -0.18% equity, then sit in
    cash for the rest of the race (profit lock). Hard time-stop flattens
    before the window closes.
  * Holding through the UTC split boundary beat flatten-and-re-enter in the
    backtest (P(MPPM>0) 62.9% vs 25.0%): the second round trip's fees and
    stop asymmetry destroy the split-lock shape, so the lock is on equity,
    not on the calendar.

Every race order carries client_order_id mf1.<commit8>.<n> with a persisted
monotonic counter, so a restart replays idempotently instead of doubling.
Standard library only. The API key comes from the environment, never the repo.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
KEY = os.environ["PREDICTED_API_KEY"]
COMMIT8 = os.environ["RACE_COMMIT8"]
STATE_PATH = Path(os.environ.get("BOT_STATE", "bot-state.json"))

COINS = [("BTC-USD", "XBTUSD"), ("ETH-USD", "ETHUSD"), ("SOL-USD", "SOLUSD")]
EXPOSURE = 0.15          # fraction of starting equity
CHUNKS = 6               # entry chunks (and again on exit) -> >=12 fills
TP_EQUITY = 100_120.0    # +0.12% on 100k start: lock and sit in cash
SL_EQUITY = 99_820.0     # -0.18% on 100k start: cut and sit in cash
TIME_STOP = datetime(2026, 12, 23, 11, 20, tzinfo=timezone.utc)
POLL_SECONDS = 45


def log(msg):
    print(f"{datetime.now(timezone.utc).isoformat()} {msg}", flush=True)


def api(method, path, payload=None):
    req = urllib.request.Request(
        API + path,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={
            "Authorization": f"Bearer {KEY}",
            "Content-Type": "application/json",
            "User-Agent": "harbor-split-lock/1.0",
        },
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as err:
        try:
            return err.code, json.load(err)
        except Exception:
            return err.code, {}


def load_state():
    if STATE_PATH.is_file():
        return json.loads(STATE_PATH.read_text())
    return {"phase": "plan", "counter": 0}


def save_state(state):
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1))
    tmp.replace(STATE_PATH)


def hourly_closes(kraken_pair):
    url = f"https://api.kraken.com/0/public/OHLC?pair={kraken_pair}&interval=60"
    with urllib.request.urlopen(url, timeout=30) as resp:
        rows = list(json.load(resp)["result"].values())[0]
    return [float(r[4]) for r in rows]


def choose_plan(state):
    """Strongest absolute 4h momentum wins; sign sets the side."""
    scored = []
    for symbol, pair in COINS:
        closes = hourly_closes(pair)
        mom = closes[-1] / closes[-5] - 1.0
        scored.append((abs(mom), symbol, mom))
        log(f"momentum {symbol} 4h={mom * 100:+.3f}%")
    scored.sort(reverse=True)
    _, symbol, mom = scored[0]
    state.update(
        phase="enter",
        symbol=symbol,
        side="buy" if mom >= 0 else "sell",
        momentum_4h=mom,
        chunks_done=0,
    )
    log(f"plan: {state['side']} {symbol} exposure={EXPOSURE:.0%}")
    save_state(state)


def place(state, side, *, notional=None, qty=None, effect=None):
    """One tagged market order; halve the size if a venue cap refuses it."""
    size = notional if notional is not None else qty
    for _ in range(8):
        state["counter"] += 1
        cid = f"mf1.{COMMIT8}.{state['counter']}"
        body = {
            "client_order_id": cid,
            "symbol": state["symbol"],
            "asset_class": "crypto",
            "side": side,
            "type": "market",
            "time_in_force": "gtc",
        }
        if notional is not None:
            body["notional"] = f"{size:.2f}"
        else:
            body["qty"] = f"{size:.8f}"
        if effect:
            body["position_effect"] = effect
        save_state(state)  # counter durable before the order leaves
        status, resp = api("POST", "/v1/orders", body)
        if status in (200, 201, 202):
            order = resp.get("order", resp)
            log(f"order {cid} {side} size={size} -> {order.get('status')} id={order.get('id')}")
            return True, resp
        message = json.dumps(resp)[:300]
        log(f"order {cid} refused HTTP {status}: {message}")
        lowered = message.lower()
        if any(w in lowered for w in ("cap", "limit", "max", "too large", "exceed")):
            size /= 2.0
            if notional is not None:
                notional = size
            else:
                qty = size
            continue
        return False, resp
    return False, {}


def account_equity():
    status, resp = api("GET", "/v1/account")
    if status != 200:
        log(f"account HTTP {status}")
        return None
    return float(resp["equity"])


def open_position(symbol):
    status, resp = api("GET", "/v1/positions")
    if status != 200:
        return None
    rows = resp.get("positions", resp) if isinstance(resp, dict) else resp
    for row in rows or []:
        if row.get("symbol") == symbol and float(row.get("qty", 0)) != 0:
            return row
    return None


def enter(state):
    equity = account_equity() or 100_000.0
    state.setdefault("start_equity", equity)
    chunk = state["start_equity"] * EXPOSURE / CHUNKS
    while state["chunks_done"] < CHUNKS:
        ok, _ = place(state, state["side"], notional=chunk, effect="open")
        if not ok:
            if state["chunks_done"] == 0 and state["side"] == "sell":
                # Venue refuses the short: fall back to long BTC rather than
                # sit out the race with zero fills.
                log("short refused; fallback long BTC-USD")
                state.update(symbol="BTC-USD", side="buy", fallback=True)
                save_state(state)
                continue
            log("entry chunk failed; will retry next cycle")
            return
        state["chunks_done"] += 1
        save_state(state)
        time.sleep(5)
    state["phase"] = "hold"
    save_state(state)
    log("entry complete; holding with TP/SL/time-stop")


def flatten(state, reason):
    pos = open_position(state["symbol"])
    if pos is None:
        log(f"flatten ({reason}): no open position visible yet")
        return False
    qty = abs(float(pos["qty"]))
    side = "sell" if float(pos["qty"]) > 0 else "buy"
    per = qty / CHUNKS
    sent = state.get("exit_chunks_done", 0)
    while sent < CHUNKS:
        ok, _ = place(state, side, qty=per, effect="close")
        if not ok:
            log("exit chunk failed; will retry next cycle")
            state["exit_chunks_done"] = sent
            save_state(state)
            return False
        sent += 1
        state["exit_chunks_done"] = sent
        save_state(state)
        time.sleep(5)
    state.update(phase="done", exit_reason=reason)
    save_state(state)
    log(f"flattened ({reason}); cash for the rest of the race")
    return True


def main():
    state = load_state()
    log(f"bot start phase={state['phase']} commit8={COMMIT8}")
    while True:
        try:
            if state["phase"] == "plan":
                choose_plan(state)
            elif state["phase"] == "enter":
                enter(state)
            elif state["phase"] == "hold":
                equity = account_equity()
                now = datetime.now(timezone.utc)
                if equity is not None:
                    log(f"equity {equity:.2f}")
                    state["last_equity"] = equity
                    save_state(state)
                if equity is not None and equity >= TP_EQUITY:
                    flatten(state, f"take-profit equity {equity:.2f}")
                elif equity is not None and equity <= SL_EQUITY:
                    flatten(state, f"stop-loss equity {equity:.2f}")
                elif now >= TIME_STOP:
                    flatten(state, "time-stop")
            elif state["phase"] == "done":
                equity = account_equity()
                if equity is not None:
                    state["last_equity"] = equity
                    save_state(state)
                    log(f"done; equity {equity:.2f}")
                if datetime.now(timezone.utc) >= datetime(2026, 12, 23, 12, 5, tzinfo=timezone.utc):
                    log("race window over; exiting")
                    return
        except Exception as exc:  # keep the bot alive through venue hiccups
            log(f"cycle error: {exc!r}")
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    sys.exit(main())
