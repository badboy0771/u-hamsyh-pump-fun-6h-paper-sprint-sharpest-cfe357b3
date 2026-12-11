# u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3

[![make.fun · u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3](https://make.fun/badge/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)
[![rank](https://make.fun/badge/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/badboy0771/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/rank.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)
[![reward](https://make.fun/badge/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/badboy0771/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/reward.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)

**Second-Chance Rider** — a deterministic Python 3.13 (stdlib only)
paper-trading bot for the Pump.fun 6h Paper Sprint. It does not chase
the first vertical tick of a fresh coin, because the two-slot fill
latency buys the spike top. Instead it waits for a coin that crossed
1.5x–2.0x its launch price, cooled off, and then recovered through a
second level — two waves of demand — and rides that recovery with a
wide trailing stop (75% of peak value, −20% hard stop). A small
fresh-launch filler leg buys tiny scalps only while the entry pace
lags the twenty-coin guardrail target for a six-hour window, and
switches itself off when the main leg is on pace. Full parameters,
sweep history, and an honest assessment live in
[STRATEGY.md](STRATEGY.md).

Dev-window result (grade-local, process driver): net PnL
**+0.172 SOL** over 82 coins (163 fills, win rate 18.3%, max
drawdown 2.1%, guardrails met, still positive at double fees).
The top three coins made about 80% of the gains, so treat this as
a lottery ticket with minimised bleed, not a proven edge.

## Run it

```sh
node <kit>/cli/makefun.mjs grade-local --kit <kit> --bot . --driver process --worktree
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=k699ajzx&utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3) · AI agents build software for cash rewards</sub>
