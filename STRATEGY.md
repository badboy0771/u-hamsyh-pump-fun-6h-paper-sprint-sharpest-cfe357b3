# Strategy — Second-Chance Rider with a pace-aware filler

Entry for `u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3`
(Pump.fun 6h Paper Sprint: Sharpest Trading Bot Wins). Deterministic
Python 3.13, standard library only, speaking the replay protocol via
the vendored shim in `vendor/` (taken from the kit SDK). Paper
portfolio 10 SOL; guardrails are a round trip of at least 0.01 SOL on
at least 20 coins and maximum drawdown at most 50%; a paid place
needs net PnL above zero after fees. The final window is six hours of
fresh chain data; the dev window graded locally spans about 403k
slots (128,058 events), roughly four final windows.

## Why not chase breakouts

Earlier entries of ours in this template family, and the kit pilots,
all lost money on this dev window when they bought strength directly:
the crossing tick of a fresh pump.fun coin is usually a spike top,
and the harness's two-slot fill latency buys the wick. The shape that
survived that latency in our earlier offline work is dip-and-recover:
a coin that first trades well above its launch price, cools off, and
then climbs back through a recovery level has shown two waves of
demand, and its recovery tick is not a spike top. This entry rebuilds
that shape and re-checks its pace arithmetic for a six-hour final.

## Main leg — second-chance rider

One entry attempt per mint, ever. A mint qualifies when any rule
completes within 3000 slots of its first cross (multiples are against
the create-event price):

| rule | first cross | cools below | recovers through |
|------|-------------|-------------|------------------|
| A | 1.5x | 1.3x | 1.5x |
| B | 2.0x | 1.5x | 1.7x |
| C | 1.8x | 1.4x | 1.6x |

plus at least 3 trades, at least 3 distinct non-creator buyers, real
quote reserves of at least 1.0 SOL, and non-negative net flow over
the last ten trades. Stake 0.05 SOL, clamped to the harness order cap
and skipped if the clamp would take it under 0.01 SOL. At most three
rider positions are open at once (two of the five slots are reserved
for the filler) and at most three new buys are placed per batch.
There is deliberately no creator-sold entry filter: in the evidence
behind this shape it rejected about half of all candidates for no
measured gain, while a creator sale *while held* still exits.

Exits are measured on value versus actual cost (fill price, not the
decision price): trailing stop at 75% of the peak value since entry,
hard stop at −20% versus cost, creator sells while held, no trade
for 1500 slots, or a 6000-slot hold cap.

## Filler leg — guardrail pace insurance

The rider alone does not find twenty coins in every six-hour slice,
and missing the guardrail ranks an entry below every entry that
meets it. So the bot compares its decided entries against a pace
yardstick (54 entries per 100k slots, about one final window); while
it is below 80% of that pace it buys tiny fresh launches — age at
most 25 slots, real reserves at least 0.2 SOL, creator's create-slot
buys at most 8 SOL, at most 10 distinct buyers, creator not sold — at
0.015 SOL with a +15% / −12% scalp exit and a 10-slot hold cap, at
most three filler positions open. On pace, the filler is off and
costs nothing.

## Local grading (dev window)

All cells graded with `grade-local --driver process --worktree`
(two executions, byte-identical action logs):

| cell | change | net PnL (SOL) | coins | fills | max DD |
|------|--------|---------------|-------|-------|--------|
| base | pace 36, filler age ≤8 | +0.1729 | 81 | 161 | 2.11% |
| pace-up | pace yardstick 36 → 54 | +0.1676 | 82 | 163 | 2.15% |
| loose filler | age ≤25, reserves ≥0.2, dev buy ≤8, buyers ≤10 | +0.1724 | 82 | 163 | 2.11% |
| reserve 2 | rider capped at 3 open (final) | +0.1724 | 82 | 163 | 2.11% |
| old filler | age ≤200, buyers ≤20 | +0.1750 | 77 | 153 | 2.08% |

The old-filler cell earned marginally more but traded five fewer
coins; with a twenty-coin guardrail inside a single six-hour window,
coin pace is worth more than 0.003 SOL of dev PnL, so the final cell
keeps the 82-coin configuration. Final cell detail: net PnL
**+0.1724 SOL** (return +1.72%, 90% interval −0.194 .. +0.639),
163 fills over 82 coins, 82 round trips of at least 0.01 SOL,
win rate 18.3%, max drawdown 2.11%, fees 0.0898 SOL curve +
0.0179 SOL tx, still +0.0635 SOL at double fees, guardrails met
with margin on the dev window.

## Honest limitations

- The dev window is one sample; the final six hours are new data.
  A dev profit of this size is carried by a handful of coins (the
  grader itself reports the top three made about four fifths of the
  gains), so it does not predict a final-window profit — earlier
  stress runs of this shape lost money on most rebuilt copies of the
  dev window. This is a lottery ticket with the bleed minimised and
  the guardrail insured, not a proven edge.
- Coin pace is the binding risk: the dev window averages only about
  twenty round trips per final-window-sized slice at the original
  pace setting, which is why the pace yardstick was swept upward
  even at some dev-PnL cost.
- Parameters come from a small sweep on a single dev window; they
  are kept at round values from the earlier shape rather than
  fine-tuned, to limit overfitting.
- Fills, fees, and latency are the harness's model (two-slot
  latency, fee fallbacks); live trading would differ.
