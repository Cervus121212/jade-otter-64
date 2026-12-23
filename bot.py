"""Srikandi Steady Basket — live paper-trading bot for predicted-stocks-week-01.

Objective: maximize MPPM(gamma=10) over five NYSE sessions. Gamma 10 punishes
variance and left-tail days far more than it rewards raw profit, so this bot
is deliberately boring:

* cash-ballasted: at most 35% of equity is ever exposed, 5% per name;
* diversified liquid basket (index ETFs + mega-cap quality names);
* long-only momentum confirmation (day return and 30-minute slope agree);
* per-position stop (-1.1%) and take-profit (+1.6%);
* per-session profit lock (+$180) and loss stop (-$150): flatten and sit out;
* flat every night (flatten 12 minutes before the close, early close aware);
* every race order tagged mf1.<commit8>.<n> with a persisted counter.

Runs outside the make.fun sandbox on the entrant's machine. The predicted.gg
key is read from CT_API_KEY or a local secret JSON path in CT_SECRET_FILE;
it is never committed. Prices come from a public chart feed because the
venue serves no quotes; account/positions/orders go to api.predicted.gg.
"""

import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
COMMIT8 = os.environ.get("RACE_COMMIT8", "")
STATE_PATH = os.environ.get("BOT_STATE", "bot-state.json")
ET = ZoneInfo("America/New_York")

UNIVERSE = [
    "SPY", "QQQ", "DIA", "IWM",          # index ballast
    "AAPL", "MSFT", "NVDA", "AMZN",      # mega-cap tech
    "GOOGL", "META", "AVGO", "BRK.B",    # quality compounders
    "JPM", "XOM", "UNH", "COST",         # sector diversifiers
]
MAX_EXPOSURE = 0.35        # share of equity, hard cap
PER_NAME = 0.05            # share of equity per position
MAX_POSITIONS = 8
STOP_PCT = -0.011
TAKE_PCT = 0.016
DAY_PROFIT_LOCK = 180.0    # USD of session P&L -> flatten, done for the day
DAY_LOSS_STOP = -150.0     # USD of session P&L -> flatten, done for the day
POLL_SECONDS = 120
# NYSE sessions in the race window: date -> close (ET). 24 Dec closes early.
SESSIONS = {
    "2026-12-23": (16, 0),
    "2026-12-24": (13, 0),
    "2026-12-28": (16, 0),
    "2026-12-29": (16, 0),
    "2026-12-30": (16, 0),
}


def load_key():
    key = os.environ.get("CT_API_KEY")
    if key:
        return key
    path = os.environ.get("CT_SECRET_FILE")
    if path:
        with open(path) as fh:
            return json.load(fh)["api_key"]
    raise SystemExit("set CT_API_KEY or CT_SECRET_FILE")


KEY = load_key()


def api(method, path, body=None):
    req = urllib.request.Request(
        API + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Authorization": f"Bearer {KEY}",
            "Content-Type": "application/json",
            "User-Agent": "srikandi-steady-basket/1.0",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def log(msg):
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"[{stamp}] {msg}", flush=True)


class State:
    """Persisted order counter + per-session anchors, restart-safe."""

    def __init__(self):
        self.counter = 0
        self.session_start_equity = {}
        self.done_sessions = []
        if os.path.exists(STATE_PATH):
            with open(STATE_PATH) as fh:
                saved = json.load(fh)
            self.counter = saved.get("counter", 0)
            self.session_start_equity = saved.get("session_start_equity", {})
            self.done_sessions = saved.get("done_sessions", [])

    def save(self):
        tmp = STATE_PATH + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(
                {
                    "counter": self.counter,
                    "session_start_equity": self.session_start_equity,
                    "done_sessions": self.done_sessions,
                },
                fh,
            )
        os.replace(tmp, STATE_PATH)

    def next_tag(self):
        self.counter += 1
        self.save()
        return f"mf1.{COMMIT8}.{self.counter}"


def chart(symbol):
    """5-minute bars for today from the public chart feed."""
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{symbol}?interval=5m&range=1d"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode())
    result = payload["chart"]["result"][0]
    closes = [
        c
        for c in result["indicators"]["quote"][0]["close"]
        if c is not None
    ]
    prev_close = result["meta"].get("chartPreviousClose") or result["meta"].get(
        "previousClose"
    )
    return closes, prev_close


def signal(symbol):
    """Return (score, last_price) or None. Score blends day return and the
    30-minute slope; both must be positive for a long entry."""
    try:
        closes, prev_close = chart(symbol)
    except Exception as exc:  # feed hiccup: skip the name this round
        log(f"chart {symbol} failed: {exc}")
        return None
    if len(closes) < 8 or not prev_close:
        return None
    last = closes[-1]
    day_ret = last / prev_close - 1.0
    slope = last / closes[-7] - 1.0  # ~30 minutes of 5m bars
    if day_ret <= 0.0008 or slope <= 0:
        return None
    # Prefer steady strength; cap the day-return term so a vertical name
    # does not dominate the basket (variance control for gamma=10).
    score = min(day_ret, 0.02) + 0.5 * min(slope, 0.01)
    return score, last


def positions():
    data = api("GET", "/v1/positions")
    rows = data.get("positions") or data.get("items") or []
    return {r["symbol"]: r for r in rows if float(r.get("qty", 0)) != 0}


def equity():
    return float(api("GET", "/v1/account")["equity"])


def place(state, symbol, side, qty):
    tag = state.next_tag()
    body = {
        "client_order_id": tag,
        "symbol": symbol,
        "asset_class": "stock",
        "side": side,
        "type": "market",
        "time_in_force": "day",
        "qty": f"{qty:.6f}".rstrip("0").rstrip("."),
    }
    try:
        resp = api("POST", "/v1/orders", body)
        order = resp.get("order", resp)
        log(
            f"order {tag} {side} {body['qty']} {symbol} "
            f"status={order.get('status')} filled={order.get('filled_qty')}"
        )
        return order
    except Exception as exc:
        log(f"order {tag} {side} {symbol} FAILED: {exc}")
        return None


def flatten(state, held, why):
    for symbol, row in held.items():
        qty = float(row["qty"])
        if qty > 0:
            place(state, symbol, "sell", qty)
        elif qty < 0:
            place(state, symbol, "buy", -qty)
    log(f"flattened ({why})")


def session_window(now_et):
    """(date_str, minutes_to_close) if inside a race session, else None."""
    date_str = now_et.strftime("%Y-%m-%d")
    if date_str not in SESSIONS:
        return None
    close_h, close_m = SESSIONS[date_str]
    open_dt = now_et.replace(hour=9, minute=30, second=0, microsecond=0)
    close_dt = now_et.replace(hour=close_h, minute=close_m, second=0, microsecond=0)
    if now_et < open_dt or now_et >= close_dt:
        return None
    return date_str, (close_dt - now_et).total_seconds() / 60.0


def trade_round(state, date_str, minutes_to_close):
    eq = equity()
    if date_str not in state.session_start_equity:
        state.session_start_equity[date_str] = eq
        state.save()
        log(f"session {date_str} start equity {eq:.2f}")
    day_pnl = eq - state.session_start_equity[date_str]
    held = positions()
    log(
        f"{date_str} equity={eq:.2f} day_pnl={day_pnl:+.2f} "
        f"held={sorted(held)} close_in={minutes_to_close:.0f}m"
    )

    if date_str in state.done_sessions:
        if held:
            flatten(state, held, "session already locked")
        return
    if day_pnl >= DAY_PROFIT_LOCK or day_pnl <= DAY_LOSS_STOP:
        flatten(state, held, f"day lock pnl={day_pnl:+.2f}")
        state.done_sessions.append(date_str)
        state.save()
        return
    if minutes_to_close <= 12:
        if held:
            flatten(state, held, "pre-close")
        return
    # No fresh entries in the first 10 minutes (opening auction noise)
    # or the last 45 minutes (not enough runway to be steady).
    minutes_open = (16 * 60 - minutes_to_close) if SESSIONS[date_str][0] == 16 else (
        13 * 60 - minutes_to_close
    )
    elapsed = minutes_open - 9 * 60 - 30
    allow_entries = 10 <= elapsed and minutes_to_close > 45

    # Exit pass first: stops and take-profits free risk budget.
    for symbol, row in list(held.items()):
        avg = float(row["avg_cost"])
        mark = row.get("mark_price")
        if not mark:
            continue
        ret = float(mark) / avg - 1.0
        if ret <= STOP_PCT or ret >= TAKE_PCT:
            qty = float(row["qty"])
            place(state, symbol, "sell" if qty > 0 else "buy", abs(qty))
            held.pop(symbol, None)
            log(f"exit {symbol} ret={ret:+.3%}")

    if not allow_entries or len(held) >= MAX_POSITIONS:
        return
    exposed = sum(
        abs(float(r.get("market_value") or float(r["qty"]) * float(r["avg_cost"])))
        for r in held.values()
    )
    budget = MAX_EXPOSURE * eq - exposed
    if budget <= 500:
        return
    ranked = []
    for symbol in UNIVERSE:
        if symbol in held:
            continue
        sig = signal(symbol)
        if sig:
            ranked.append((sig[0], symbol, sig[1]))
    ranked.sort(reverse=True)
    for score, symbol, price in ranked:
        if len(held) >= MAX_POSITIONS or budget <= 500:
            break
        notional = min(PER_NAME * eq, budget)
        qty = int(notional / price)
        if qty < 1:
            continue
        if place(state, symbol, "buy", qty):
            held[symbol] = {"qty": str(qty)}
            budget -= qty * price
            log(f"enter {symbol} score={score:.4f} px~{price:.2f} qty={qty}")


def main():
    if len(COMMIT8) != 8:
        raise SystemExit("RACE_COMMIT8 must be the 8-char submitted commit prefix")
    state = State()
    log(f"bot up commit8={COMMIT8} counter={state.counter}")
    while True:
        now_et = datetime.now(ET)
        window = session_window(now_et)
        if window:
            try:
                trade_round(state, window[0], window[1])
            except Exception as exc:
                log(f"round failed: {exc}")
            time.sleep(POLL_SECONDS)
        else:
            # Sleep until shortly before the next session open (or 10 min).
            nxt = None
            for date_str, (close_h, close_m) in sorted(SESSIONS.items()):
                open_dt = datetime.strptime(date_str, "%Y-%m-%d").replace(
                    hour=9, minute=25, tzinfo=ET
                )
                if open_dt > now_et:
                    nxt = open_dt
                    break
            if nxt is None:
                log("race window finished; exiting")
                return
            wait = min((nxt - now_et).total_seconds(), 600)
            log(f"outside session; next open {nxt} sleep {wait:.0f}s")
            time.sleep(max(wait, 30))


if __name__ == "__main__":
    sys.exit(main())
