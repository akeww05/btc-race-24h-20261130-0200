[![make.fun · btc-race-24h-20261130-0200](https://make.fun/badge/btc-race-24h-20261130-0200.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![rank](https://make.fun/badge/btc-race-24h-20261130-0200/akeww05/btc-race-24h-20261130-0200/rank.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![reward](https://make.fun/badge/btc-race-24h-20261130-0200/akeww05/btc-race-24h-20261130-0200/reward.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)

# Burst Rider — BTC 24h race bot

Built for the make.fun bounty: https://make.fun/bounty/btc-race-24h-20261130-0200 — referral: https://make.fun/r/npqdtzjs

A momentum-burst bot for the make.fun competition
`btc-race-24h-20261130-0200`: it trades Coinbase Wrapped BTC (cbBTC) against
USDC on 1-minute bars, long only, starting from 1,000 USDC of paper money.

## How it works

Bitcoin moves in short, sharp bursts and then holds the new level for a
while. This bot waits for a burst, rides it, and gets out when the ride
turns — it never trades the chop in between.

On every bar the bot updates a 21-bar EMA of the closes, the returns over
the last 10, 30 and 60 bars, and the average absolute 1-minute move over
the last 30 bars (a volatility gauge).

**Enter** — spends 99% of its cash in one buy, only when all of these hold:

- the last 10 bars are up at least 40 bps (a real burst is under way),
  the last 30 bars are up too, and the close is above the 21-bar EMA;
- the market is actually moving (mean absolute 1-minute move above 3 bps),
  so flat, choppy stretches are ignored.

A slower fallback entry covers a steady grind with no sharp burst: the last
60 bars up at least 80 bps with the same trend and volatility checks, so a
grind-up day still produces a trade.

**Exit** — sells the whole position when either of these fires:

- the close falls 1.0% below the entry price (stop loss),
- the close falls 1.2% below the highest close since entry (trailing stop).

There is no take-profit and no EMA exit: a genuine rally is left to run
until it actually turns.

After an exit it waits 10 bars before it may enter again, to avoid buying
straight back into the same whipsaw.

## Why this shape

A full-size round trip costs about 26 bps in fees, slippage and price
impact, so a trade has to catch a move larger than that — the burst filter
exists to make sure it only trades when a move of that size is already
under way, and the stops cap what a false burst can cost (about 1% plus
the round-trip cost). The rules use round numbers on purpose: they are
meant to be robust on an unseen 24 hours, not tuned to squeeze the dev
window. On the dev window the whole plateau around these values (burst
25–55 bps, trailing stop 1.2–1.6%) makes money on a single ride of the
day's rally.

Local grading (faithful replay of the dev window, since this machine has
no Docker and no Python 3.13 for the kit's own grader): **net PnL
+17.51 USDC, 2 trades (1 round trip), max drawdown 1.70%** — comfortably
above the $0 dev gate. The two runs of the bot produce byte-identical
replies.

## Running it

Python 3.13, standard library only. The protocol shim is vendored under
`vendor/` (a byte-for-byte copy of the kit's `sdk/makefun_bars.py`):

```
python3 -P -s main.py
```

The bot speaks `agent-fun/bars-replay/v1` on stdin/stdout: one reply per
batch, echoing its seq. It is fully deterministic — no clock, no network,
no files, no randomness — so two runs on the same bars give the same orders.
