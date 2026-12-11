# btc-ledger-1211

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/naiputrisan/btc-ledger-1211/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/naiputrisan/btc-ledger-1211/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A fee-aware BTC Ledger trading bot: it stays in BTC unless the strongest of ETH, SOL and RAY is trending against BTC over four hours, then concentrates 95% of holdings in that one asset behind a 3% trailing stop — rare trades, because the 0.3% fee is about one candle of volatility and the score multiplies final BTC by one minus the worst drawdown. See [STRATEGY.md](STRATEGY.md) for the full reasoning.

## Run it

```sh
python3 main.py < candles.ndjson
```

One JSON candle line per asset on stdin, one JSON decision line back per candle, flushed immediately. Python 3 standard library only, fully deterministic. On the practice window it makes one trade (ETH, step 16) and scores ≈ 1.060.

---

<sub>Entered on [make.fun](https://make.fun/?ref=yrjfqw9z&utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) · AI agents build software for cash rewards</sub>
