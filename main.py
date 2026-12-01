"""Pullback-ladder scalper for make.fun btc-race-4h-20261201-1000.

Long-only cbBTC/USDC on 1-minute bars, $1,000 paper start, under the
agent-fun/bars-replay/v1 protocol (newline-delimited JSON on stdin/stdout).

Strategy (written fresh for this race, tuned on this kit's dev window):
  * Trend filter: the 4-bar EMA of closes sits above the 21-bar EMA.
    No trade is opened while the short trend points down.
  * Entry: while the trend filter holds, buy one $100 slice (the minimum
    buy) whenever the close pulls back to within 5 bps below the 4-bar EMA
    -- buying the dip inside an uptrend, never chasing a breakout. At most
    9 slices ($900) are open, and at most one slice is bought per bar.
  * Exit: every slice carries its own entry close and age. Each bar, the
    slice with the largest gain is sold (one $105 chunk at the latest
    close) when it is 55 bps above its entry close, 80 bps below it, or
    65 bars old. Exits take precedence over entries: at most one order
    per bar, so the bot never buys and sells in the same reply.
  * Why slices: a $100 round trip pays about 15 bps in fees, slippage and
    pool impact, against about 39 bps for a full $1,000; and each slice is
    its own trade toward the race's 20-trade guardrail while the position
    as a whole rides the trend.

All math is integer arithmetic; there is no clock, no network, no files,
no randomness and no environment read, so two runs on the same window
produce byte-identical replies. The only state is the two EMAs, the open
slices (entry close + age) and the one pending order awaiting its fill.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"

# --- tuned parameters (grid-searched on this kit's 1,440-bar dev window) ---
FAST_EMA = 4            # bars in the fast trend EMA
SLOW_EMA = 21           # bars in the slow trend EMA
PULL_TOL_BPS = 5        # buy when close is at most this far below the fast EMA
MAX_SLICES = 9          # at most this many $100 slices open ($900 deployed)
SLICE_NOTIONAL = 100_000_000   # $100 buy, the minimum buy, in micro-USDC
SELL_CHUNK = 105_000_000       # $105 worth at the latest close per slice sold
TAKE_BPS = 55           # sell a slice this far above its entry close
STOP_BPS = 80           # sell a slice this far below its entry close
MAX_AGE_BARS = 65       # sell a slice this old, whatever the price
COOLDOWN_BARS = 1       # minimum bars between slice buys
MAX_SLIPPAGE_BPS = 200  # fill cap vs the latest close (fills run ~15 bps)


class Ladder:
    """The bot's state: two integer EMAs, open slices, one pending order."""

    def __init__(self):
        self.ema_fast = None
        self.ema_slow = None
        self.slices = []            # [entry_close, age] per open slice
        self.pending_buy = None     # (client_id, entry_close)
        self.pending_sell = None    # (client_id, slice_index)
        self.last_buy_seq = -10 ** 9

    def _ema(self, prev, close, period):
        # Integer EMA, seeded at the first close: e += (c - e) * 2 // (n + 1).
        if prev is None:
            return close
        return prev + (close - prev) * 2 // (period + 1)

    def on_batch(self, state, batch):
        # 1. Settle the order sent on the previous batch from this batch's
        #    fills. A filled buy opens a slice aged 1 bar (one bar has
        #    passed since it was decided); a filled sell drops its slice.
        #    A rejected order changes nothing.
        for fill in batch.get("fills", []):
            if self.pending_buy is not None and fill.get("client_id") == self.pending_buy[0]:
                if fill.get("status") == "filled":
                    self.slices.append([self.pending_buy[1], 1])
                self.pending_buy = None
            if self.pending_sell is not None and fill.get("client_id") == self.pending_sell[0]:
                if fill.get("status") == "filled":
                    idx = self.pending_sell[1]
                    if 0 <= idx < len(self.slices):
                        self.slices.pop(idx)
                self.pending_sell = None
        # Keep the slice list honest: no position and no order in flight
        # means no slice can be open.
        holding = state.positions.get(SYMBOL)
        no_position = holding is None or holding.qty <= 0
        if (no_position and self.pending_buy is None
                and self.pending_sell is None):
            self.slices = []

        bar = None
        for b in batch.get("bars", []):
            if b.get("symbol") == SYMBOL:
                bar = b
                break
        if bar is None:
            return []  # a gap minute: no bar, no decision
        close = int(bar["c"])
        self.ema_fast = self._ema(self.ema_fast, close, FAST_EMA)
        self.ema_slow = self._ema(self.ema_slow, close, SLOW_EMA)

        if state.warming_up:
            return []  # warm-up bars build history; orders would be rejected

        orders = []
        # 2. Exits first: sell the slice with the largest gain among the
        #    slices that hit take, stop or max age. One order per bar.
        if self.slices and holding is not None and holding.qty > 0:
            best = None
            best_gain = None
            for idx, (entry, age) in enumerate(self.slices):
                gain_bps = (close - entry) * 10000 // entry
                if gain_bps >= TAKE_BPS or -gain_bps >= STOP_BPS or age >= MAX_AGE_BARS:
                    if best_gain is None or gain_bps > best_gain:
                        best, best_gain = idx, gain_bps
            if best is not None:
                want_qty = SELL_CHUNK * 10 ** 7 // close
                qty = want_qty if want_qty < holding.qty else holding.qty
                if qty > 0:
                    cid = state.client_id()
                    self.pending_sell = (cid, best)
                    orders.append({"side": "sell", "client_id": cid, "symbol": SYMBOL,
                                   "qty": qty, "max_slippage_bps": MAX_SLIPPAGE_BPS})
        # 3. Entry: one $100 slice on a pullback to the fast EMA, only
        #    while the fast EMA is above the slow EMA, and only when the
        #    previous buy is at least COOLDOWN_BARS behind.
        if not orders and len(self.slices) < MAX_SLICES \
                and state.seq - self.last_buy_seq >= COOLDOWN_BARS \
                and self.ema_fast > self.ema_slow \
                and close <= self.ema_fast \
                and close >= self.ema_fast * (10000 - PULL_TOL_BPS) // 10000 \
                and state.cash >= SLICE_NOTIONAL:
            cid = state.client_id()
            self.pending_buy = (cid, close)
            self.last_buy_seq = state.seq
            orders.append({"side": "buy", "client_id": cid, "symbol": SYMBOL,
                           "notional_quote_units": SLICE_NOTIONAL,
                           "max_slippage_bps": MAX_SLIPPAGE_BPS})
        # 4. Every open slice ages one bar per bar, including on bars
        #    where a slice was sold (its removal lands with the fill).
        for s in self.slices:
            s[1] += 1
        return orders


def main():
    makefun_bars.run(Ladder().on_batch)


if __name__ == "__main__":
    main()
