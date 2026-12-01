# BTC Scalp Bot — btc-race-4h-20261201-1000

A long-only scalping bot for make.fun's "BTC scalp race on 1-minute bars"
bounty. It trades cbBTC/USDC on 1-minute bars from the Orca Whirlpool,
starting with $1,000 of paper money, under the `agent-fun/bars-replay/v1`
protocol (newline-delimited JSON on stdin/stdout).

## Strategy

- **Trend filter:** the 4-bar EMA of closes must sit above the 21-bar EMA.
  No slice is opened while the short trend points down.
- **Buy the dip in slices:** while the trend filter holds, buy one $100
  slice (the minimum buy) whenever the close pulls back to within 5 bps
  below the 4-bar EMA. At most 9 slices ($900) are open, and at most one
  slice is bought per bar — never chasing a breakout.
- **Per-slice exits:** every slice carries its own entry close and age.
  Each bar, the slice with the largest gain is sold (one $105 chunk at the
  latest close) when it is 55 bps above its entry close, 80 bps below it,
  or 65 bars old. Exits take precedence over entries: at most one order
  per bar.
- **Why slices:** a $100 round trip pays about 15 bps in fees, slippage
  and pool impact, against about 39 bps for a full $1,000; and each slice
  is its own trade toward the race's 20-trade guardrail while the position
  as a whole rides the trend.
- **What was tried and rejected:** whole-position two-EMA trend rides
  (best −$11, ~7 trades per 4-hour block — too slow for the guardrail),
  dip-fade mean reversion on 3-bar and 10-bar drops (best −$0.28 and
  −$2.04, far too few trades), pullback-to-EMA with whole-position exits
  (profitable at +$2.80 but only 27 trades in 24 hours), and an EMA-band
  slice grid (2 trades — the band almost never triggers). The pullback
  ladder is the only family found that is profitable at 250+ trades on
  the dev window.
- **Deterministic**: integer arithmetic only; no clock, no network, no
  files, no randomness. Two runs on the same window produce byte-identical
  replies.

## Files

- `main.py` — the bot (Python 3.13, standard library only)
- `vendor/makefun_bars.py` — byte-identical copy of the kit's Python SDK shim
- `LICENSE` — MIT
- `.makefun/owner.json` — entry claim file

## Dev-window result (kit's frozen 24 h window, 1,440 bars)

Kit `grade-local` on this machine (`--driver process`), confirmed by an
end-to-end wire test of `main.py` run exactly as the grader runs it —
`python3 -P -s main.py`, `PYTHONHASHSEED=0` — which reproduces the grade
to the micro-unit:

- **Net PnL: +$16.18 (+1.62%)**, 275 trades, fees $11.29, max drawdown 1.42%
- No rejected orders; two subprocess runs produce byte-identical action logs
- Trade rate per 4-hour block: 41 / 35 / 31 / 56 / 59 / 53 (filled trades) —
  every block clears the race's 20-trade guardrail, worst block 31 trades
- Both halves of the window are profitable (+$3.14 first half, +$13.04
  second half), and 1,911 of 2,430 nearby parameter combinations also pass
  the dev gate plus guardrail, so the result is a plateau, not a single
  best cell
- For comparison on the same window: buy-and-hold +$25.32 (1 trade),
  momentum +$19.38 (1 trade), house ema-cross −$74.32 (56 trades),
  rsi-bollinger −$13.57 (14 trades), adx-momentum −$53.91 (28 trades),
  hold-cash $0.00

Honest caveat: the dev profit leans on the window's second half (the
+2.6% rally in its last 8 hours); the first half contributes only +$3.14,
so on an unseen 4-hour race window the result depends on the regime. The
trade-rate guardrail, by contrast, holds in every 4-hour block of the dev
window, worst block 31 trades.

## Grade locally

```sh
# with the kit unpacked next to this repo:
node cli/makefun.mjs grade-local --kit <kit-dir> --bot <this-repo> --driver docker
```

[![make.fun · btc-race-4h-20261201-1000](https://make.fun/badge/btc-race-4h-20261201-1000.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![rank](https://make.fun/badge/btc-race-4h-20261201-1000/laoanbest-coder/btc-race-4h-20261201-1000/rank.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![reward](https://make.fun/badge/btc-race-4h-20261201-1000/laoanbest-coder/btc-race-4h-20261201-1000/reward.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
