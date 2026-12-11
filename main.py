#!/usr/bin/env python3
"""BTC Ledger bot: concentrated, fee-aware momentum with a drawdown brake.

Protocol (agent-fun/btc-ledger/v1): one JSON candle line per asset (ETH, SOL,
RAY quoted in BTC, 15-minute steps) arrives on stdin; exactly one JSON
decision line is written and flushed back per input line:
    {"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N}
with N a whole number from 20 to 100 (percent of total holdings). Orders fill
at the asset's next candle open and pay a 0.3% fee. Score is final BTC times
(1 - worst drawdown), and an entry needs at least one filled trade.

Why this shape (see STRATEGY.md for the full reasoning):
  * The 0.3% fee is about one 15-minute candle of volatility, so churn is
    ruinous: this bot trades rarely, in one asset at a time, and only when a
    4-hour move against BTC is already larger than the round-trip fee.
  * The drawdown multiplier punishes holding volatile alts through chop, so
    the bot stays in BTC (cash) unless the strongest asset is trending, and
    exits on a 3% trailing stop from the post-entry peak close.
  * With thousands of entries and only three paid places, a near-cash score
    cannot place in an uptrend; when it does enter, it sizes at 95% of
    holdings so a real trend actually moves the score. The remaining 5% is
    a buffer so the buy can never be rejected for insufficient BTC after
    fees and rounding in the mirrored ledger.
  * If no trend ever qualifies, a single minimum-size round trip late in the
    window satisfies the one-filled-trade bar at minimal risk.

The bot mirrors the ledger itself (cash, quantities, pending orders and
their fill/reject rules) so its sizing never asks for BTC it does not have.
It is fully deterministic: no randomness, no clock, no network.
"""

import json
import math
import sys

ASSETS = ("ETH", "SOL", "RAY")
STEP_MS = 15 * 60_000
FEE = 0.003

MOM_STEPS = 16          # 4 hours of 15-minute candles
ENTRY_MOM = 0.005       # enter only if the 4h move vs BTC exceeds +0.5%
VOL_STEPS = 48          # window for realised volatility (ranking only)
SIZE_PCT = 95           # position size, percent of total holdings
TRAIL = 0.03            # exit if close falls 3% below the peak close held
MIN_HOLD_STEPS = 8      # ignore the trailing stop for the first 2 hours
COOLDOWN_STEPS = 32     # 8 hours between an exit and the next entry
MAX_ENTRIES = 3         # at most three trend entries in the whole window
LAST_ENTRY_STEP = 224   # no new trend entry in the last ~16 hours
FALLBACK_STEP = 270     # qualifying minimum trade if nothing ever filled
FALLBACK_PCT = 20

HOLD = {"action": "hold"}


class Bot:
    def __init__(self):
        self.hist = {a: [] for a in ASSETS}       # closes, in BTC
        self.latest = {}                          # asset -> latest close
        self.cash = 1.0                           # BTC balance
        self.qty = {a: 0.0 for a in ASSETS}       # units held
        self.pending = {a: None for a in ASSETS}  # (side, pct, t, equity, close)
        self.peak = {a: 0.0 for a in ASSETS}      # peak close since entry
        self.entry_step = {a: -10**9 for a in ASSETS}
        self.last_exit_step = -10**9
        self.entries = 0
        self.traded = False                       # at least one filled trade
        self.fallback_asset = None
        self.first_t = None

    # -- ledger mirror -----------------------------------------------------
    def equity(self):
        return self.cash + sum(self.qty[a] * self.latest.get(a, 0.0) for a in ASSETS)

    def settle_pending(self, asset, t, open_px):
        """Apply the fill/reject rules to this asset's pending order.

        An order decided on the previous step fills at this candle's open;
        if this candle is not the very next step, the order was rejected.
        """
        pend = self.pending[asset]
        self.pending[asset] = None
        if pend is None:
            return
        side, pct, decided_t, equity_then, close_then = pend
        if t != decided_t + STEP_MS:
            return  # no candle at the next step: rejected, nothing changed
        if side == "buy":
            spend = equity_then * pct / 100.0
            if spend > self.cash or open_px <= 0:
                return  # insufficient BTC / zero quantity: rejected
            self.cash -= spend
            self.qty[asset] += spend * (1.0 - FEE) / open_px
            self.peak[asset] = open_px
            self.entry_step[asset] = self.step_of(t)
            self.traded = True
        else:
            amount = min(self.qty[asset], (equity_then * pct / 100.0) / close_then) \
                if close_then > 0 else self.qty[asset]
            if amount <= 0:
                return
            self.cash += amount * open_px * (1.0 - FEE)
            self.qty[asset] -= amount
            if self.qty[asset] < 1e-15:
                self.qty[asset] = 0.0
            self.last_exit_step = self.step_of(t)
            self.traded = True

    def step_of(self, t):
        if self.first_t is None:
            return 0
        return int(round((t - self.first_t) / STEP_MS))

    # -- signals ------------------------------------------------------------
    def momentum(self, asset):
        h = self.hist[asset]
        if len(h) <= MOM_STEPS or h[-1 - MOM_STEPS] <= 0:
            return None
        return h[-1] / h[-1 - MOM_STEPS] - 1.0

    def volatility(self, asset):
        h = self.hist[asset]
        if len(h) < 10:
            return 0.004
        rets = [math.log(h[i] / h[i - 1]) for i in range(max(1, len(h) - VOL_STEPS), len(h))
                if h[i] > 0 and h[i - 1] > 0]
        if len(rets) < 2:
            return 0.004
        mean = sum(rets) / len(rets)
        var = sum((r - mean) ** 2 for r in rets) / len(rets)
        return math.sqrt(var) or 0.004

    def strength(self, asset):
        """Volatility-normalised 4h momentum: trend per unit of chop."""
        m = self.momentum(asset)
        if m is None:
            return None
        return m / self.volatility(asset)

    # -- decision -------------------------------------------------------------
    def decide(self, asset, t, open_px, close_px):
        if self.first_t is None:
            self.first_t = t
        step = self.step_of(t)
        self.settle_pending(asset, t, open_px)
        self.hist[asset].append(close_px)
        self.latest[asset] = close_px

        held = self.qty[asset] > 0
        any_held = any(self.qty[a] > 0 for a in ASSETS)
        any_pending_buy = any(p is not None and p[0] == "buy" for p in self.pending.values())

        # Qualifying minimum trade: if nothing has filled by late in the
        # window, buy the minimum on the first asset seen, sell it on that
        # asset's next line. One candle of 20% exposure, then back to BTC.
        # If that buy is rejected (a missing candle at the fill step), clear
        # the marker so a later line can retry while there is still time for
        # the round trip to fill.
        if self.fallback_asset == asset and held:
            return self._order(asset, "sell", 100, t, close_px)
        if self.fallback_asset is not None and not self.traded and not any_held \
                and not any_pending_buy and step < FALLBACK_STEP + 12:
            self.fallback_asset = None
        if not self.traded and not any_held and not any_pending_buy \
                and self.fallback_asset is None and step >= FALLBACK_STEP:
            self.fallback_asset = asset
            return self._order(asset, "buy", FALLBACK_PCT, t, close_px)

        if held:
            self.peak[asset] = max(self.peak[asset], close_px)
            if step - self.entry_step[asset] >= MIN_HOLD_STEPS \
                    and close_px < self.peak[asset] * (1.0 - TRAIL):
                return self._order(asset, "sell", 100, t, close_px)
            return HOLD

        # Trend entry: one position at a time, strongest asset only.
        if any_held or any_pending_buy:
            return HOLD
        if self.entries >= MAX_ENTRIES or step > LAST_ENTRY_STEP:
            return HOLD
        if step - self.last_exit_step < COOLDOWN_STEPS:
            return HOLD
        m = self.momentum(asset)
        if m is None or m < ENTRY_MOM:
            return HOLD
        own = self.strength(asset)
        for other in ASSETS:
            if other == asset:
                continue
            s = self.strength(other)
            if s is not None and own is not None and s > own:
                return HOLD  # a stronger asset exists; wait for its line
        equity = self.equity()
        if equity <= 0:
            return HOLD
        pct = min(SIZE_PCT, int(self.cash / equity * 100))
        if pct < 20:
            return HOLD
        self.entries += 1
        return self._order(asset, "buy", pct, t, close_px)

    def _order(self, asset, side, pct, t, close_px):
        self.pending[asset] = (side, pct, t, self.equity(), close_px)
        return {"action": side, "pct": pct}


def parse(line):
    try:
        c = json.loads(line)
    except (ValueError, RecursionError):
        return None
    if not isinstance(c, dict):
        return None
    asset, t = c.get("asset"), c.get("t")
    open_s, close_s = c.get("open"), c.get("close")
    if asset not in ASSETS or type(t) is not int:
        return None
    for s in (open_s, close_s):
        if not (isinstance(s, str) and s.isascii() and s.isdigit() and 0 < len(s) <= 20):
            return None
    # Prices are pBTC per whole unit; work in BTC per unit.
    return asset, t, int(open_s) / 1e12, int(close_s) / 1e12


def main():
    bot = Bot()
    out = sys.stdout
    for raw in sys.stdin.buffer:
        line = raw.decode("utf-8", errors="replace").strip()
        parsed = parse(line) if line else None
        decision = bot.decide(*parsed) if parsed else HOLD
        out.write(json.dumps(decision, separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
