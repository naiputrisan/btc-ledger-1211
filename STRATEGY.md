# Strategy — concentrated momentum, fee-aware, with a drawdown brake

## The problem as scored

Start with 1 BTC. Trade ETH, SOL and RAY quoted in BTC on 15-minute candles
for 288 steps (72 hours). Every order is 20–100% of total holdings, fills at
the next candle's open, and pays a 0.3% fee. Score is
`final BTC × (1 − worst drawdown)`, and an entry with no filled trade ranks
below every entry that traded.

Three facts drive the design:

1. **Fees are huge relative to the timeframe.** A 15-minute candle of these
   ratios moves roughly 0.3–0.45% (measured on the practice window), so one
   fee is about one candle of volatility and a round trip costs ~0.6% of
   the position. Any strategy that trades on single-candle signals donates
   several percent to fees over 72 hours. In local backtests, candle-level
   momentum and tight-trailing-stop variants all finished well below simply
   holding, mostly on fee drag and whipsaw exits.
2. **The drawdown multiplier punishes exposure through chop.** Holding an
   alt through a flat, volatile three days typically records a 4–8% equity
   drawdown, so even a break-even final balance scores ~0.93–0.96. Cash
   (BTC itself) has no drawdown at all. Exposure has to be *earned* by a
   trend, not held by default.
3. **Only three places pay, out of ~14,000 entries.** A near-cash score
   (~0.998 from one minimum trade) is the best *expected* score in a flat or
   falling market, but it cannot place if alts trend up — in the practice
   window the median entry scored ~1.036 and buy-and-hold scored ~1.05–1.07.
   So when the bot does take risk, it takes enough of it to matter.

## Rules

- **Stay in BTC by default.** No position is opened on a schedule.
- **Entry (at most 3 in the window, one position at a time):** an asset
  qualifies when its 4-hour (16-step) return against BTC is at least
  **+0.5%** — a move already comparable to the round-trip fee. Among the
  three assets, only the one with the highest volatility-normalised 4-hour
  momentum (return divided by 48-step realised volatility) may enter, so
  the bot concentrates in the cleanest trend rather than the noisiest asset.
  Size is **95% of total holdings** (the 5% remainder is a buffer so the buy
  is never rejected for insufficient BTC).
- **Exit:** a **3% trailing stop** from the highest close since entry
  (ignored for the first 2 hours so a normal pullback right after the fill
  does not eject the position). The stop is wide on purpose: tighter stops
  (1.2–2%) tested worse — they convert ordinary chop into repeated 0.6%
  round trips. There is no take-profit and no momentum exit; if the trend
  persists to the end, the forced closing sale pays the same fee a voluntary
  sale would.
- **Re-entry:** after an exit, an 8-hour cooldown, then the same entry rule
  may fire again, up to three entries total. No new entry after step 224
  (the last ~16 hours): there is not enough window left for a fresh trend
  to repay the fee and the drawdown risk.
- **Qualifying trade:** if nothing has filled by step 270 — no trend ever
  qualified — the bot buys the 20% minimum on the first asset it sees and
  sells it on that asset's next line: one candle of minimum exposure, which
  satisfies the one-filled-trade bar and otherwise keeps the score at
  ~0.998 minus one candle of 20%-sized noise. If that buy is rejected (a
  missing candle at the fill step), it retries on a later line while the
  round trip can still fill.

## Ledger mirroring and determinism

The bot mirrors the ledger exactly enough to size orders safely: BTC cash,
per-asset quantities, and pending orders with the fill rule (next step's
open) and rejection rules (missing candle, insufficient BTC). Sell orders
are always `pct: 100`, which closes the whole position. Malformed lines are
answered `hold` so the bot never loses lockstep. There is no randomness, no
clock and no network: the same candle stream always produces the same
decisions, which the double-run grading requires.

## How it was chosen (and its limits)

Parameters were picked from a small family of principled variants — not
fitted to the practice window — and compared on three local evaluations:
the practice window itself, a block bootstrap of practice returns, and
sign-flipped / drift-removed bootstraps that stand in for falling and flat
final windows. The chosen shape (rare concentrated entries, wide trailing
stop, long cooldown) was the one that kept meaningful upside in trending
paths (score above 1.03 in roughly 45% of bootstrapped trending paths)
without the fee churn that sank faster variants; every variant's median in
flat/falling paths is below 1, which is the unavoidable price of taking
enough risk to place — the fallback only protects the no-trend case.

On the practice window (1–4 Dec, alts +7–10% against BTC) the bot buys ETH
at step 16 and holds to the end: final ≈ 1.078 BTC, worst drawdown ≈ 1.73%,
score ≈ **1.060**, one filled trade. That is a trending-window result, not
a promise: in a falling window this bot will either stay in BTC (score
≈ 0.998 via the qualifying trade) or take a stopped-out trend loss.

One consequence of the 4-hour lookback: the earliest possible entry is step
16, so the bot deliberately gives up the first four hours of any move in
exchange for not paying fees on noise. Step counting is derived from candle
timestamps relative to the first line, so missing candles do not shift the
late-window rules.

## Run it

```sh
python3 main.py < candles.ndjson
```

One JSON candle per line in, one JSON decision per line out, flushed
immediately. Python 3 standard library only.
