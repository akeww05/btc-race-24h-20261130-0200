"""Burst Rider — a momentum-burst bot for the make.fun BTC 24h race.

Strategy (plain English): Bitcoin moves in short, sharp bursts and then
holds the new level for a while. This bot waits for a burst, rides it, and
gets out when the ride turns — it never trades the chop in between.

On every 1-minute bar of cbBTC/USDC the bot keeps the closes, a 21-bar EMA
of them, the returns over the last 10, 30 and 60 bars, and the average
absolute 1-minute move over the last 30 bars (a volatility gauge).

- Enter (all cash, long only) when the market shows a real burst: the last
  10 bars are up at least 40 bps, the last 30 bars are up too, the close is
  above the 21-bar EMA, and the market is actually moving (mean absolute
  1-minute move above 3 bps, so flat stretches are ignored). A slower
  fallback entry covers a steady grind with no sharp burst: the last 60
  bars up at least 80 bps with the same trend and volatility checks, so a
  grind-up day still produces a trade.
- Exit the whole position when the close falls 1.0% under the entry price
  (stop loss) or 1.2% under the highest close seen since entry (trailing
  stop). There is no take-profit and no EMA exit: a genuine rally is left
  to run until it actually turns.
- After an exit the bot waits 10 bars before it may enter again, so one
  whipsaw cannot make it buy straight back in.

A full-size round trip costs about 26 bps in fee, slippage and price
impact, so a trade has to catch a move larger than that — the burst filter
exists to make sure it only trades when a move of that size is already
under way, and the stops cap what a false burst can cost (about 1% plus
the round-trip cost). The rules use round numbers on purpose: they are
meant to be robust on an unseen 24 hours, not tuned to squeeze the dev
window. On the dev window the whole plateau around these values (burst
25–55 bps, trailing stop 1.2–1.6%) makes money on a single ride of the
day's rally.

The bot is fully deterministic: no clock, no network, no files, no
randomness at all — the same bars always produce the same orders.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"

# --- strategy parameters (simple, round numbers; not tuned to the dev window) ---
EMA_LEN = 21           # trend EMA length in bars
MIN_BARS = 21          # bars of history needed before the first trade
BURST_BPS = 40         # last-10-bar return that counts as a burst (bps)
GRIND_BPS = 80         # last-60-bar return that counts as a grind (bps)
MIN_VOL_BPS = 3        # mean |1-min move| over 30 bars must exceed this (bps)
STOP_BPS = 100         # exit if close falls this far below entry (bps)
TRAIL_BPS = 120        # exit if close falls this far below the peak since entry (bps)
COOLDOWN_BARS = 10     # bars to wait after an exit before re-entering
MAX_SLIPPAGE_BPS = 100  # bound on fill vs latest close, per order
BUY_FRACTION_BPS = 9900  # spend 99% of cash on entry (leaves room for fees)


class Bot:
    """Keeps the indicator state; one instance per run, no globals mutated."""

    def __init__(self):
        self.closes = []          # close prices as floats, in order
        self.ema = None          # 21-bar EMA of closes
        self.entry_price = None   # close at the batch the position appeared
        self.peak = None          # highest close since entry
        self.cooldown_until = -1  # seq before which no new entry
        self.held = False         # whether we held a position on the last batch

    def _update_indicators(self, close):
        self.closes.append(close)
        alpha = 2.0 / (EMA_LEN + 1)
        if self.ema is None:
            self.ema = close
        else:
            self.ema = alpha * close + (1.0 - alpha) * self.ema

    def _mean_abs_move_bps(self):
        """Mean absolute 1-minute move over the last 30 bars, in bps."""
        window = self.closes[-31:]
        if len(window) < 2:
            return 0.0
        total = 0.0
        for i in range(1, len(window)):
            prev = window[i - 1]
            if prev > 0:
                total += abs(window[i] / prev - 1.0)
        return total / (len(window) - 1) * 10000.0

    def _return_bps(self, n):
        """Return over the last n bars, in bps (needs n+1 closes)."""
        if len(self.closes) < n + 1:
            return None
        old = self.closes[-1 - n]
        new = self.closes[-1]
        if old <= 0:
            return None
        return (new / old - 1.0) * 10000.0

    def on_batch(self, state, batch):
        bar = None
        for b in batch.get("bars", []):
            if b.get("symbol") == SYMBOL:
                bar = b
                break
        if bar is None:
            return []
        close = float(int(bar["c"])) / 10 ** state.symbols[SYMBOL]["price_scale"]
        self._update_indicators(close)

        holding = state.positions.get(SYMBOL)
        qty = holding.qty if holding is not None else 0

        # Track entry/peak while holding; note a fresh position by its first sight.
        if qty > 0 and not self.held:
            self.entry_price = close
            self.peak = close
        if qty > 0:
            if self.peak is None or close > self.peak:
                self.peak = close
        self.held = qty > 0

        if state.warming_up or len(self.closes) < MIN_BARS:
            return []

        # --- exit: whole position, one sell ---
        if qty > 0:
            exit_now = False
            if self.entry_price is not None:
                if close <= self.entry_price * (1.0 - STOP_BPS / 10000.0):
                    exit_now = True  # stop loss
            if self.peak is not None and close <= self.peak * (1.0 - TRAIL_BPS / 10000.0):
                exit_now = True  # trailing stop
            if exit_now:
                self.cooldown_until = state.seq + COOLDOWN_BARS
                self.entry_price = None
                self.peak = None
                return [{
                    "side": "sell",
                    "symbol": SYMBOL,
                    "qty": qty,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                }]
            return []

        # --- entry: flat, on a burst (or a steady grind), trend and vol confirmed ---
        if state.seq < self.cooldown_until:
            return []
        if self.ema is None or close <= self.ema:
            return []
        ret30 = self._return_bps(30)
        if ret30 is None or ret30 <= 0:
            return []
        if self._mean_abs_move_bps() < MIN_VOL_BPS:
            return []
        ret10 = self._return_bps(10)
        ret60 = self._return_bps(60)
        burst = ret10 is not None and ret10 >= BURST_BPS
        grind = ret60 is not None and ret60 >= GRIND_BPS
        if not (burst or grind):
            return []
        spend = state.cash * BUY_FRACTION_BPS // 10000
        room = state.weight_room(SYMBOL)
        spend = min(spend, room)
        if spend < 1_000_000:  # below the 1 USDC minimum notional
            return []
        return [{
            "side": "buy",
            "symbol": SYMBOL,
            "notional_quote_units": spend,
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }]


def main():
    bot = Bot()
    makefun_bars.run(bot.on_batch)


if __name__ == "__main__":
    main()
