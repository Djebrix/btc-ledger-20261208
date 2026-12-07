# STRATEGY.md — Bollinger Mean-Reversion Bot

## Idea

ETH, SOL and RAY quoted in BTC mean-revert on a 15-minute scale far more often
than they trend: a sharp move against BTC usually retraces part of itself
within a few hours. This bot buys the oversold leg of that swing and sells the
reversion, instead of chasing the move. It never holds BTC alone by choice —
it is always either in a position or waiting for the next oversold setup.

## Indicators (per asset, independent)

- **Bollinger Bands, 20 closes, 2σ.** %B = (close − lower) / (upper − lower)
  locates the close inside its recent range. %B near 0 means the asset is at
  the bottom of its range against BTC; near 1, at the top.
- **RSI(14), Wilder smoothing.** Confirms the stretch is real momentum
  exhaustion rather than a band touch on a flat range.
- **Crash filter.** A >8% fall over the last 4 candles blocks new buys: no
  catching a falling knife while the range itself is collapsing.

## Entry — buy 50% of total holdings

All of these must hold:

1. %B ≤ 0.10 and RSI ≤ 32 (oversold at the lower band).
2. No position in this asset, and not inside the 4-step cooldown after a sell.
3. Crash filter clear.
4. Estimated free BTC balance covers the spend (spend = 50% of estimated
   total holdings E = balance + positions at latest closes).

One position per asset, at most three positions at once.

## Exit — sell 100%

Whichever comes first:

1. %B ≥ 0.85 or RSI ≥ 70 — the reversion arrived / the asset is overbought.
2. Stop-loss: close ≤ entry close × 0.98 (−2.0%).
3. Time stop: 48 steps (12 hours) held with no exit signal.

After a sell, the asset is in cooldown for 4 steps before it can be bought
again.

## Execution model

The bot tracks its own fills the way the replay does: an order decided on a
line fills at the open of that asset's next candle (only when the next line is
exactly one step later), with the 0.3% fee, and the BTC balance moves at the
fill. It tracks total holdings E the same way the rules define it, so the 40%
sizing is computed off a faithful estimate. A buy is only issued when the
estimated free balance covers it, so a rejected order from insufficient BTC
is avoided by construction.

## What it does not do

- No momentum chasing, no breakout entries, no leverage, no shorting.
- No cross-asset signal: each asset's state machine runs on its own candles.
- No randomness and no wall-clock use: identical input always gives identical
  decisions, so the two graded runs agree.
- No network, no files, no state outside stdin/stdout; standard library only.

## Parameters

| Parameter | Value |
| --- | --- |
| Bollinger period / sigma | 20 / 2.0 |
| RSI period | 14 |
| Buy %B / RSI | ≤ 0.10 / ≤ 32 |
| Sell %B / RSI | ≥ 0.85 / ≥ 70 |
| Buy size | 50% of holdings |
| Stop-loss | −2.0% from entry close |
| Max hold | 48 steps (12 h) |
| Crash filter | >8% down over 4 candles |
| Cooldown after sell | 4 steps |
