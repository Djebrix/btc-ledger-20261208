# SPDX-License-Identifier: MIT
"""BTC Ledger bot: Bollinger-band mean reversion with an RSI(14) filter.

Strategy (per asset, independent state machine):
  * Bollinger Bands (20 closes, 2 sigma) give %B = (close - lower) / (upper - lower).
  * RSI(14) (Wilder smoothing) confirms the asset is genuinely oversold/overbought.
  * BUY 50% of total holdings when %B < 0.10 and RSI < 32, the asset is not
    already held, and it did not just crash (>8% down over the last 4 candles:
    no catching a falling knife). A 4-step cooldown follows every sell.
  * SELL 100% when %B > 0.85 or RSI > 70 (mean reverted / overbought), on a
    2.0% stop-loss from the entry close, or after 48 steps without an exit.
  * One position per asset, at most three positions; buys are sized off a
    tracked estimate of total holdings E (balance + positions at latest close)
    and are only issued when the estimated free balance covers the spend.

Protocol agent-fun/btc-ledger/v1: one JSON line in per candle, one decision
line out, read until EOF, then exit. All prices are exact Python ints
(parsed from the pBTC decimal strings); floats are used only for the
indicator math, which is deterministic for identical input, so two runs
always agree.
"""

import json
import math
import sys

STEP_MS = 15 * 60_000
START_PBTC = 1_000_000_000_000
BUY_PCT = 50
SELL_PCT = 100

BB_PERIOD = 20
BB_SIGMA = 2.0
RSI_PERIOD = 14
BUY_PB_MAX = 0.10
BUY_RSI_MAX = 32.0
SELL_PB_MIN = 0.85
SELL_RSI_MIN = 70.0
CRASH_WINDOW = 4
CRASH_MAX_DROP = 0.08
STOP_LOSS = 0.020
MAX_HOLD_STEPS = 48
COOLDOWN_STEPS = 4

HOLD = {"action": "hold"}


class AssetState:
    def __init__(self):
        self.closes = []          # float closes, oldest first
        self.rsi_gain = 0.0
        self.rsi_loss = 0.0
        self.rsi_seed = 0         # closes counted toward the RSI seed
        self.qty = 0              # units held, in 1e-12 units
        self.entry_close = 0      # pBTC close at fill of the current position
        self.hold_steps = 0
        self.cooldown_until = -1  # step index; buys blocked while step < this
        self.pending = None       # ("buy"|"sell", t, spend_or_qty)
        self.last_close = 0

    def update_indicators(self, close):
        """Feed one close (float, pBTC per unit); returns (pct_b, rsi) or Nones."""
        prev = self.closes[-1] if self.closes else None
        self.closes.append(close)
        if len(self.closes) > BB_PERIOD:
            self.closes.pop(0)
        if prev is not None:
            delta = close - prev
            gain = delta if delta > 0 else 0.0
            loss = -delta if delta < 0 else 0.0
            if self.rsi_seed < RSI_PERIOD:
                self.rsi_gain += gain
                self.rsi_loss += loss
                self.rsi_seed += 1
            else:
                self.rsi_gain = (self.rsi_gain * (RSI_PERIOD - 1) + gain) / RSI_PERIOD
                self.rsi_loss = (self.rsi_loss * (RSI_PERIOD - 1) + loss) / RSI_PERIOD
        pct_b = None
        if len(self.closes) >= BB_PERIOD:
            mean = sum(self.closes) / BB_PERIOD
            var = sum((c - mean) ** 2 for c in self.closes) / BB_PERIOD
            sd = math.sqrt(var)
            upper = mean + BB_SIGMA * sd
            lower = mean - BB_SIGMA * sd
            if upper > lower:
                pct_b = (close - lower) / (upper - lower)
        rsi = None
        if self.rsi_seed >= RSI_PERIOD:
            if self.rsi_loss == 0.0:
                rsi = 100.0 if self.rsi_gain > 0 else 50.0
            else:
                rs = self.rsi_gain / self.rsi_loss
                rsi = 100.0 - 100.0 / (1.0 + rs)
        return pct_b, rsi

    def crashed(self):
        """True when the asset fell more than CRASH_MAX_DROP over CRASH_WINDOW closes."""
        if len(self.closes) <= CRASH_WINDOW:
            return False
        now = self.closes[-1]
        then = self.closes[-1 - CRASH_WINDOW]
        return then > 0 and (now - then) / then < -CRASH_MAX_DROP


class Bot:
    def __init__(self):
        self.balance = START_PBTC      # pBTC, estimated
        self.assets = {}
        self.step = -1                 # increments once per step (ETH line = new step)
        self.pending_spend = 0         # pBTC of buys waiting to fill

    def state(self, asset):
        return self.assets.setdefault(asset, AssetState())

    def total_holdings(self):
        total = self.balance
        for st in self.assets.values():
            if st.qty and st.last_close:
                total += st.qty * st.last_close // 10 ** 12
        return total

    def apply_fill(self, st, t):
        """A pending order decided on this asset's previous line fills at this
        candle's open exactly when this line is the very next step."""
        pending = st.pending
        st.pending = None
        if pending is None:
            return
        side, pt, data = pending
        if t != pt + STEP_MS:
            return  # no candle at the next step: rejected, nothing changed
        if side == "buy":
            spend = data
            self.pending_spend -= spend
            self.balance -= spend
            qty = (spend * 9970 // 10000) * 10 ** 12 // st.open_now
            if qty > 0:
                st.qty += qty
                st.entry_close = st.open_now
                st.hold_steps = 0
        else:  # sell
            qty = data
            if qty > 0 and st.qty >= qty:
                st.qty -= qty
                self.balance += (qty * st.open_now // 10 ** 12) * 9970 // 10000
                if st.qty == 0:
                    st.cooldown_until = self.step + COOLDOWN_STEPS

    def decide(self, line):
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        asset = c.get("asset")
        t = c.get("t")
        open_ = c.get("open")
        close = c.get("close")
        if not isinstance(asset, str) or type(t) is not int:
            return HOLD
        if not (isinstance(open_, str) and open_.isascii() and open_.isdigit()
                and isinstance(close, str) and close.isascii() and close.isdigit()):
            return HOLD
        if len(open_) > 20 or len(close) > 20:
            return HOLD
        if asset == "ETH" or self.step < 0:
            # ETH is the first line of every step; a fresh step starts here.
            if asset == "ETH":
                self.step += 1
        st = self.state(asset)
        st.open_now = int(open_)
        close_int = int(close)
        st.last_close = close_int
        self.apply_fill(st, t)
        if st.qty:
            st.hold_steps += 1
        pct_b, rsi = st.update_indicators(float(close_int))

        if pct_b is None or rsi is None:
            return HOLD  # warm-up: need a full Bollinger window and RSI seed

        if st.qty:
            # Exit: mean reverted, overbought, stop-loss, or time stop.
            if (pct_b >= SELL_PB_MIN or rsi >= SELL_RSI_MIN
                    or close_int <= int(st.entry_close * (1.0 - STOP_LOSS))
                    or st.hold_steps >= MAX_HOLD_STEPS):
                st.pending = ("sell", t, st.qty)
                return {"action": "sell", "pct": SELL_PCT}
            return HOLD

        # Entry: oversold on both the band and the oscillator, not in a crash,
        # not in cooldown, and the free balance must cover the spend.
        if (pct_b <= BUY_PB_MAX and rsi <= BUY_RSI_MAX
                and not st.crashed() and self.step >= st.cooldown_until):
            holdings = self.total_holdings()
            spend = holdings * BUY_PCT // 100
            if spend > 0 and spend <= self.balance - self.pending_spend:
                self.pending_spend += spend
                st.pending = ("buy", t, spend)
                return {"action": "buy", "pct": BUY_PCT}
        return HOLD


def main():
    bot = Bot()
    out = sys.stdout
    for line in sys.stdin:
        if not line.strip():
            continue
        out.write(json.dumps(bot.decide(line)) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
