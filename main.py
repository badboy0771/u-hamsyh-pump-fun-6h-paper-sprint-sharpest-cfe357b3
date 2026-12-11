"""Second-chance rider for the Pump.fun six-hour paper sprint.

Design in one paragraph: a fresh pump.fun coin that first trades well
above its launch price, then cools off, then climbs back through a
recovery level has shown two separate waves of demand.  Buying that
recovery -- rather than the first vertical tick -- avoids paying the
two-slot fill latency at a spike top.  A second, much smaller leg buys
brand-new launches only while the bot is behind the pace needed for
the twenty-coin guardrail in a six-hour final window; once the main
leg is on pace the filler switches itself off.

Everything is deterministic: no wall clock, no randomness, no network,
no environment reads.  Coins are scanned in first-seen order, so two
runs over the same tape emit byte-identical orders.  Diagnostics, if
any, go to stderr; stdout belongs to the replay protocol.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bot

SOL = makefun_bot.LAMPORTS_PER_SOL

# ---------------------------------------------------------------- parameters
# Main leg ("rider"): one 0.05 SOL attempt per qualifying mint.
RIDER_STAKE = 50_000_000
MIN_STAKE = 10_000_000            # guardrail counts round trips >= 0.01 SOL
MAX_OPEN = 5                      # harness cap on open positions
MAX_NEW_PER_BATCH = 3
# Each rule is (first-cross multiple, dip-below multiple, recovery
# multiple) measured against the coin's create-event price.
RECOVERY_RULES = ((1.5, 1.3, 1.5), (2.0, 1.5, 1.7), (1.8, 1.4, 1.6))
RECOVERY_WINDOW = 3000            # slots from first cross to recovery
RIDER_MIN_TRADES = 3
RIDER_MIN_BUYERS = 3              # distinct non-creator buyers
RIDER_MIN_REAL_SOL = 1.0          # real quote reserves, in SOL
BUY_SLIPPAGE_BPS = 500
SELL_SLIPPAGE_BPS = 3000
TRAIL_FRACTION = 0.75             # exit at 75% of peak value since entry
STOP_FRACTION = 0.80              # exit at -20% versus cost
QUIET_SLOTS = 1500                # exit after this long with no trade
RIDER_MAX_HOLD = 6000             # slots; runners resolve in minutes

# Filler leg: tiny fresh-launch scalps, only while behind pace.
FILLER_STAKE = 15_000_000         # 0.015 SOL
FILLER_MAX_AGE = 25               # slots since the create event
FILLER_MIN_REAL_SOL = 0.2
FILLER_MAX_DEV_BUY_SOL = 8.0      # creator buying in the create slot
FILLER_MAX_BUYERS = 10
FILLER_TAKE = 1.15                # +15% versus cost
FILLER_STOP = 0.88                # -12% versus cost
FILLER_MAX_HOLD = 10              # slots
FILLER_MAX_OPEN = 3
# Pace yardstick: aim for this many decided entries per this many
# slots, so a six-hour final window clears twenty coins with room.
PACE_ENTRIES = 54
PACE_SLOTS = 100_000
PACE_TRIGGER = 0.8                # filler runs below 80% of pace

# ------------------------------------------------------------------- state
_tapes = {}       # mint -> per-coin tape summary, first-seen order
_held = {}        # mint -> {"leg": str, "peak": float, "since": int}
_decided = 0      # buys decided so far, both legs
_opening_slot = None


def _spot(curve):
    """Current curve price in lamports per token, or None if unusable."""
    if curve.virtual_token_reserves <= 0:
        return None
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def _fresh_tape(slot, launch_price, creator):
    return {
        "born": slot,
        "launch_price": launch_price,
        "creator": creator,
        "trades": 0,
        "buyers": set(),
        "recent_flow": [],       # signed lamports of the last ten trades
        "dev_launch_buy": 0,     # creator buys inside the create slot
        "dev_sold": False,
        "crossed_at": {},        # rule index -> slot of first cross
        "cooled": set(),         # rule indexes that dipped afterwards
        "attempted": False,      # one entry attempt per mint, ever
        "last_trade": slot,
        "complete": False,
    }


def _absorb(state, batch):
    """Fold one batch of raw events into the per-coin tape summaries."""
    global _opening_slot
    if _opening_slot is None:
        _opening_slot = state.slot
    for event in batch.get("events") or []:
        mint = event.get("mint")
        if mint is None:
            continue
        kind = event.get("event")
        slot = int(event.get("slot") or state.slot)
        tape = _tapes.get(mint)
        if kind == "CreateEvent":
            if tape is None:
                quote = int(event["virtual_quote_reserves"])
                tokens = int(event["virtual_token_reserves"])
                launch = (quote / tokens) if tokens > 0 else None
                _tapes[mint] = _fresh_tape(slot, launch, event.get("creator"))
            continue
        if tape is None:
            # First sighting is a trade or completion, so there is no
            # launch price to measure multiples against: track it for
            # completeness but it can never qualify for the rider.
            tape = _fresh_tape(slot, None, event.get("creator"))
            _tapes[mint] = tape
        if kind == "TradeEvent":
            tape["trades"] += 1
            tape["last_trade"] = slot
            user = event.get("user")
            is_buy = bool(event.get("is_buy"))
            amount = int(event.get("sol_amount") or 0)
            if user is not None and user == tape["creator"]:
                if is_buy:
                    if slot == tape["born"]:
                        tape["dev_launch_buy"] += amount
                else:
                    tape["dev_sold"] = True
            elif is_buy and user is not None:
                tape["buyers"].add(user)
            tape["recent_flow"].append(amount if is_buy else -amount)
            if len(tape["recent_flow"]) > 10:
                del tape["recent_flow"][0]
        elif kind == "CompleteEvent":
            tape["complete"] = True


def _advance_rules(state):
    """Update first-cross / cooled-off flags from current curve prices."""
    for mint, curve in state.curves.items():
        tape = _tapes.get(mint)
        if tape is None or tape["launch_price"] is None or tape["attempted"]:
            continue
        if curve.complete:
            continue
        price = _spot(curve)
        if price is None:
            continue
        multiple = price / tape["launch_price"]
        for index, (cross, dip, _recovery) in enumerate(RECOVERY_RULES):
            if index not in tape["crossed_at"]:
                if multiple >= cross:
                    tape["crossed_at"][index] = state.slot
            elif index not in tape["cooled"] and multiple < dip:
                tape["cooled"].add(index)

def _plan_exits(state, orders):
    """Append a full sell for every held position whose exit rule fires.

    Value is measured against the position's actual cost (the fill
    price two slots after the decision), never against the price seen
    when the buy was decided, so stops track realised profit and loss.
    """
    slot = state.slot
    selling = {
        pending.order["mint"]
        for pending in state.pending.values()
        if pending.order["side"] == "sell"
    }
    for mint, holding in list(state.positions.items()):
        if mint in selling:
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.complete:
            continue
        price = _spot(curve)
        if price is None or holding.cost_lamports <= 0:
            continue
        ratio = (holding.token_amount * price) / holding.cost_lamports
        track = _held.get(mint)
        if track is None:
            track = {"leg": "rider", "peak": ratio, "since": slot}
            _held[mint] = track
        if ratio > track["peak"]:
            track["peak"] = ratio
        tape = _tapes.get(mint)
        dev_sold = bool(tape and tape["dev_sold"])
        reason = None
        if track["leg"] == "filler":
            # Scalps resolve fast: small take-profit, tighter stop,
            # short clock, and out immediately if the creator sells.
            if ratio >= FILLER_TAKE:
                reason = "filler-take"
            elif ratio <= FILLER_STOP:
                reason = "filler-stop"
            elif slot - track["since"] >= FILLER_MAX_HOLD:
                reason = "filler-clock"
            elif dev_sold:
                reason = "dev-sold"
        else:
            # The rider lets winners run: a wide trailing stop off the
            # peak does most of the work, with a hard stop underneath.
            if ratio <= track["peak"] * TRAIL_FRACTION:
                reason = "trailing"
            elif ratio <= STOP_FRACTION:
                reason = "hard-stop"
            elif dev_sold:
                reason = "dev-sold"
            elif tape is not None and slot - tape["last_trade"] >= QUIET_SLOTS:
                reason = "quiet"
            elif slot - track["since"] >= RIDER_MAX_HOLD:
                reason = "hold-cap"
        if reason is not None:
            orders.append({
                "side": "sell",
                "mint": mint,
                "token_amount": holding.token_amount,
                "max_slippage_bps": SELL_SLIPPAGE_BPS,
            })
            _held.pop(mint, None)

def _behind_pace(state):
    """True while decided entries lag the guardrail pace yardstick."""
    if _opening_slot is None:
        return False
    elapsed = state.slot - _opening_slot
    if elapsed <= 0:
        return False
    expected = elapsed * PACE_ENTRIES / PACE_SLOTS
    return _decided < expected * PACE_TRIGGER


def _place_buy(state, orders, mint, stake, leg):
    """Queue one buy if cash covers stake plus the transaction fee."""
    global _decided
    if state.free_cash_lamports() < stake + state.tx_fee_lamports():
        return False
    orders.append({
        "side": "buy",
        "mint": mint,
        "quote_lamports": stake,
        "max_slippage_bps": BUY_SLIPPAGE_BPS,
    })
    _held[mint] = {"leg": leg, "peak": 1.0, "since": state.slot}
    _decided += 1
    return True


def _sized_stake(state, mint, wanted):
    """Clamp a stake to the harness per-order cap; 0 if too small."""
    stake = wanted
    cap = state.max_buy_lamports(mint)
    if cap > 0:
        stake = min(stake, cap)
    return stake if stake >= MIN_STAKE else 0


def _recovery_ready(tape, multiple, slot):
    """True if some rule crossed, cooled, and has now recovered."""
    for index, (_cross, _dip, recovery) in enumerate(RECOVERY_RULES):
        if index in tape["cooled"] and multiple >= recovery:
            if slot - tape["crossed_at"][index] <= RECOVERY_WINDOW:
                return True
    return False


def _plan_entries(state, orders):
    slot = state.slot
    buying = {
        pending.order["mint"]
        for pending in state.pending.values()
        if pending.order["side"] == "buy"
    }
    placed = 0

    # --- main leg: second-chance (dip-and-recover) entries -----------
    # Two position slots are always left free so the filler can still
    # run when the guardrail pace demands it; rider positions can sit
    # for thousands of slots and would otherwise starve the filler.
    for mint, curve in state.curves.items():
        if placed >= MAX_NEW_PER_BATCH:
            break
        if state.committed_position_count() >= MAX_OPEN - 2:
            break
        if mint in state.positions or mint in buying or curve.complete:
            continue
        tape = _tapes.get(mint)
        if tape is None or tape["launch_price"] is None or tape["attempted"]:
            continue
        price = _spot(curve)
        if price is None:
            continue
        if not _recovery_ready(tape, price / tape["launch_price"], slot):
            continue
        # The attempt is spent whether or not the filters below pass:
        # re-checking the same mint every batch would buy later, worse
        # recoveries of a coin that already showed its hand.
        tape["attempted"] = True
        # Note: no creator-sold entry filter.  In the offline evidence
        # behind this shape, creator-sold coins were included and the
        # filter rejected about half of all candidates with no gain;
        # a creator sale while held still triggers an exit above.
        if tape["trades"] < RIDER_MIN_TRADES:
            continue
        if len(tape["buyers"]) < RIDER_MIN_BUYERS:
            continue
        if curve.real_quote_reserves < int(RIDER_MIN_REAL_SOL * SOL):
            continue
        if sum(tape["recent_flow"]) < 0:
            continue
        stake = _sized_stake(state, mint, RIDER_STAKE)
        if stake and _place_buy(state, orders, mint, stake, "rider"):
            placed += 1

    # --- filler leg: fresh-launch scalps, only while behind pace -----
    if not _behind_pace(state):
        return
    filler_open = sum(1 for track in _held.values() if track["leg"] == "filler")
    for mint, curve in state.curves.items():
        if placed >= MAX_NEW_PER_BATCH:
            break
        if state.committed_position_count() >= MAX_OPEN:
            break
        if filler_open >= FILLER_MAX_OPEN:
            break
        if mint in state.positions or mint in buying or curve.complete:
            continue
        tape = _tapes.get(mint)
        if tape is None or tape["attempted"]:
            continue
        if slot - tape["born"] > FILLER_MAX_AGE:
            continue
        if curve.real_quote_reserves < int(FILLER_MIN_REAL_SOL * SOL):
            continue
        if tape["dev_sold"]:
            continue
        if tape["dev_launch_buy"] > int(FILLER_MAX_DEV_BUY_SOL * SOL):
            continue
        if len(tape["buyers"]) > FILLER_MAX_BUYERS:
            continue
        stake = _sized_stake(state, mint, FILLER_STAKE)
        if not stake:
            continue
        tape["attempted"] = True
        if _place_buy(state, orders, mint, stake, "filler"):
            placed += 1
            filler_open += 1



def on_batch(state, batch):
    _absorb(state, batch)
    _advance_rules(state)
    orders = []
    _plan_exits(state, orders)
    _plan_entries(state, orders)
    return orders


def on_done(state, done):
    sys.stderr.write("second-chance rider: %d coins seen\n" % len(_tapes))


makefun_bot.run(on_batch, on_done=on_done)
