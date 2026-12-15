"""Breadth-first momentum bot for the pump.fun 6h paper replay.

Most launches die within minutes. The ones that keep going show *breadth*
first -- many distinct wallets buying, net SOL flowing in, sellers staying
a small minority -- before price runs away. This bot waits for that
footprint, buys a modest ticket while the curve is still small, and lets
mechanical exits do the rest:

- Main sleeve: >= 40 distinct non-creator buyers, real reserves 12-60 SOL,
  buy volume >= 3x sell volume, price 1.3-2.2x its first observed level
  and pulled back to at most 88% of its peak (buy the dip of a proven
  coin, never chase a vertical move), coin at most ~30 minutes old.
  0.5 SOL tickets, at most 5 open.
- Guardrail sleeve: the competition wants a >= 0.01 SOL round trip on at
  least 20 coins. Until 26 coins have completed one, 0.012 SOL probes go
  onto younger already-active coins (>= 15 buyers, >= 6 SOL reserves) and close within ~2.5 minutes, so the
  activity bar is met even while the main sleeve stays picky.
- Exits: -12% hard stop, trailing stop arming at +20% and trailing 10%
  under the peak, a ~30 minute time stop, and an immediate exit if the
  creator sells or sell volume overtakes buy volume after entry.

Deterministic: decisions depend only on the event stream; only coins
touched by the current batch are evaluated, in first-seen order; no
randomness anywhere.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

MAIN_TICKET = SOL // 2            # 0.5 SOL
MIN_BUYERS = 40
MIN_REAL_SOL = 12 * SOL
MAX_REAL_SOL = 60 * SOL
MIN_BUY_SELL_RATIO = 3.0
MAX_RUNUP = 2.2
MAX_AGE_SLOTS = 4500              # ~30 minutes
MAX_MAIN_OPEN = 5

PROBE_TICKET = 12_000_000         # 0.012 SOL, just over the 0.01 bar
PROBE_MIN_BUYERS = 15
PROBE_MIN_REAL_SOL = 6 * SOL
ROUND_TRIP_TARGET = 26
MAX_PROBE_OPEN = 8

STOP_LOSS = 0.88
TRAIL_ARM = 1.20
TRAIL_GAP = 0.90
TIME_STOP_SLOTS = 3000            # ~30 minutes
PROBE_STOP = 0.94
PROBE_TAKE = 1.04
PROBE_TIME_STOP_SLOTS = 375       # ~2.5 minutes

SLIPPAGE_BPS = 3000


class Coin:
    __slots__ = (
        "mint", "created_slot", "creator", "buyers", "buy_sol", "sell_sol",
        "first_price", "peak_price", "entry_price", "entry_slot",
        "entry_buy_sol", "entry_sell_sol", "creator_sold", "kind", "decided",
    )

    def __init__(self, mint, slot, creator):
        self.mint = mint
        self.created_slot = slot
        self.creator = creator
        self.buyers = set()
        self.buy_sol = 0
        self.sell_sol = 0
        self.first_price = None
        self.peak_price = 0.0
        self.entry_price = None
        self.entry_slot = None
        self.entry_buy_sol = 0
        self.entry_sell_sol = 0
        self.creator_sold = False
        self.kind = None
        self.decided = False


coins = {}
round_trips = 0
sold_mints = set()
open_main = 0
open_probe = 0


def price_of(curve):
    if curve is None or curve.virtual_token_reserves <= 0:
        return None
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def track_events(state, batch):
    """Fold the batch into per-coin stats; return mints touched, in order."""
    touched = []
    seen = set()
    for e in batch["events"]:
        mint = e["mint"]
        if mint not in seen:
            seen.add(mint)
            touched.append(mint)
        kind = e["event"]
        coin = coins.get(mint)
        if coin is None:
            creator = e.get("creator") if kind == "CreateEvent" else None
            coin = Coin(mint, e["slot"], creator)
            coins[mint] = coin
        elif kind == "CreateEvent" and coin.creator is None:
            coin.creator = e.get("creator")
            coin.created_slot = e["slot"]
        if kind == "TradeEvent":
            amount = int(e["sol_amount"])
            if e["is_buy"]:
                coin.buy_sol += amount
                user = e.get("user")
                if user and user != coin.creator:
                    coin.buyers.add(user)
            else:
                coin.sell_sol += amount
                if coin.creator is not None and e.get("user") == coin.creator:
                    coin.creator_sold = True
        p = price_of(state.curves.get(mint))
        if p:
            if coin.first_price is None:
                coin.first_price = p
            if p > coin.peak_price:
                coin.peak_price = p
    return touched


def want_main(coin, curve, slot):
    if coin.decided or curve is None or curve.complete or coin.creator_sold:
        return False
    if slot - coin.created_slot > MAX_AGE_SLOTS:
        return False
    if len(coin.buyers) < MIN_BUYERS:
        return False
    real = curve.real_quote_reserves
    if real < MIN_REAL_SOL or real > MAX_REAL_SOL:
        return False
    if coin.buy_sol < MIN_BUY_SELL_RATIO * max(coin.sell_sol, 1):
        return False
    p = price_of(curve)
    if not p or not coin.first_price or p / coin.first_price > MAX_RUNUP:
        return False
    if p < coin.first_price * 1.3:
        return False
    if coin.peak_price and p > coin.peak_price * 0.88:
        return False
    return True


def want_probe(coin, curve, slot):
    if coin.decided or curve is None or curve.complete or coin.creator_sold:
        return False
    if round_trips + open_probe >= ROUND_TRIP_TARGET:
        return False
    if slot - coin.created_slot > MAX_AGE_SLOTS:
        return False
    if len(coin.buyers) < PROBE_MIN_BUYERS:
        return False
    if curve.real_quote_reserves < PROBE_MIN_REAL_SOL:
        return False
    return coin.buy_sol > coin.sell_sol


def should_exit(coin, curve, slot):
    p = price_of(curve)
    if p is None or coin.entry_price is None:
        return False
    ratio = p / coin.entry_price
    held = slot - coin.entry_slot
    if coin.kind == "probe":
        return ratio <= PROBE_STOP or ratio >= PROBE_TAKE or held >= PROBE_TIME_STOP_SLOTS
    if coin.creator_sold:
        return True
    flow_buy = coin.buy_sol - coin.entry_buy_sol
    flow_sell = coin.sell_sol - coin.entry_sell_sol
    if held > 150 and flow_sell > flow_buy and ratio < 1.0:
        return True
    if ratio <= STOP_LOSS:
        return True
    if coin.peak_price >= coin.entry_price * TRAIL_ARM and p <= coin.peak_price * TRAIL_GAP:
        return True
    return held >= TIME_STOP_SLOTS


def open_position(coin, kind, slot, curve):
    global open_main, open_probe
    coin.decided = True
    coin.kind = kind
    coin.entry_price = price_of(curve)
    coin.entry_slot = slot
    coin.entry_buy_sol = coin.buy_sol
    coin.entry_sell_sol = coin.sell_sol
    if coin.entry_price and coin.entry_price > coin.peak_price:
        coin.peak_price = coin.entry_price
    if kind == "main":
        open_main += 1
    else:
        open_probe += 1


def on_batch(state, batch):
    global round_trips, open_main, open_probe
    touched = track_events(state, batch)
    caps = state.hello["caps"]
    slot = state.slot
    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports()
    budget = caps["max_orders_per_batch"]
    orders = []

    # Exits first: freeing slots and cash beats new entries. Coins this
    # batch touched are checked every batch; a sweep every 100 batches
    # also catches quiet coins whose time stop has passed.
    exit_candidates = touched
    if state.seq % 100 == 0:
        extra = [m for m in state.positions if m not in set(touched)]
        exit_candidates = touched + extra
    for mint in exit_candidates:
        if len(orders) >= budget:
            break
        holding = state.positions.get(mint)
        coin = coins.get(mint)
        if holding is None or coin is None or coin.entry_price is None:
            continue
        curve = state.curves.get(mint)
        if curve is not None and curve.complete:
            continue
        if should_exit(coin, curve, slot):
            orders.append({
                "side": "sell",
                "mint": mint,
                "token_amount": holding.token_amount,
                "max_slippage_bps": SLIPPAGE_BPS,
            })
            if mint not in sold_mints:
                sold_mints.add(mint)
                round_trips += 1
            if coin.kind == "main":
                open_main -= 1
            elif coin.kind == "probe":
                open_probe -= 1
            coin.entry_price = None
            coin.kind = None

    slots_left = caps["max_open_positions"] - state.committed_position_count()

    # Main entries among coins this batch touched, broadest demand first.
    if open_main < MAX_MAIN_OPEN and slots_left > 0 and len(orders) < budget:
        candidates = []
        for mint in touched:
            coin = coins[mint]
            if want_main(coin, state.curves.get(mint), slot):
                candidates.append(coin)
        candidates.sort(key=lambda c: (-len(c.buyers), -c.buy_sol))
        for coin in candidates:
            if len(orders) >= budget or slots_left <= 0 or open_main >= MAX_MAIN_OPEN:
                break
            amount = min(MAIN_TICKET, state.max_buy_lamports(coin.mint))
            if amount < SOL // 20 or free < amount + tx:
                continue
            orders.append({
                "side": "buy",
                "mint": coin.mint,
                "quote_lamports": amount,
                "max_slippage_bps": SLIPPAGE_BPS,
            })
            open_position(coin, "main", slot, state.curves.get(coin.mint))
            free -= amount + tx
            slots_left -= 1

    # Guardrail probes with whatever room remains.
    if open_probe < MAX_PROBE_OPEN and slots_left > 0 and len(orders) < budget:
        for mint in touched:
            if len(orders) >= budget or slots_left <= 0 or open_probe >= MAX_PROBE_OPEN:
                break
            coin = coins[mint]
            if not want_probe(coin, state.curves.get(mint), slot):
                continue
            amount = min(PROBE_TICKET, state.max_buy_lamports(mint))
            if amount < SOL // 100 or free < amount + tx:
                continue
            orders.append({
                "side": "buy",
                "mint": mint,
                "quote_lamports": amount,
                "max_slippage_bps": SLIPPAGE_BPS,
            })
            open_position(coin, "probe", slot, state.curves.get(mint))
            free -= amount + tx
            slots_left -= 1

    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
