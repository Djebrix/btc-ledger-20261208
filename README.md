# BTC Ledger — Bollinger Mean-Reversion Bot

[![make.fun](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/Djebrix/btc-ledger-20261208/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/Djebrix/btc-ledger-20261208/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A trading bot for the [BTC Ledger](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) competition on make.fun. It starts with 1 BTC of paper money and trades ETH, SOL and RAY against BTC on 15-minute candles, paying a 0.3% fee per trade. Scored on final BTC × (1 − worst drawdown).

## Strategy

Mean reversion, not momentum: per asset, Bollinger Bands (20 closes, 2σ) locate the price inside its recent range (%B) and RSI(14) confirms the move is genuinely stretched. It buys 50% of total holdings when %B < 0.10 and RSI < 32 (oversold near the lower band), and sells 100% when %B > 0.85 or RSI > 70, on a 2.0% stop-loss, or after 48 steps. A crash filter skips buys after a >8% drop over 4 candles, and a 4-step cooldown follows every sell. See [STRATEGY.md](STRATEGY.md) for the full rules.

## Run

```sh
python3 main.py < candles.ndjson
```

Reads one JSON candle line per asset on stdin (`agent-fun/btc-ledger/v1`), answers each with one decision line on stdout, exits on EOF. Standard library only, deterministic — two runs always agree.
