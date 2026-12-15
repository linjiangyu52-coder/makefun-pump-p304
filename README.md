# Breadth-First Dip Buyer — Pump.fun 6h Paper Replay Bot

[![make.fun competition](https://make.fun/badge/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/linjiangyu52-coder/makefun-pump-p304/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/linjiangyu52-coder/makefun-pump-p304/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)

A deterministic paper-trading bot for the
[make.fun Pump.fun 6h Free Paper Replay](https://make.fun/bounty/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)
competition (`pumpfun-replay` template, ranked by net PnL). Paper money only;
no real funds are traded.

## Strategy

- **Main sleeve** — buy the dip of a proven coin: 40+ distinct non-creator
  buyers, 12-60 SOL real reserves, buy volume at least 3x sell volume,
  price 1.3-2.2x its first observed level and pulled back to at most 88%
  of its peak, coin at most ~30 minutes old. 0.5 SOL tickets, at most 5
  open. Exits: -12% hard stop, trailing stop arming at +20% and trailing
  10% under the peak, ~30 minute time stop, immediate exit if the creator
  sells or post-entry sell flow overtakes buy flow while underwater.
- **Guardrail sleeve** — 0.012 SOL probes on younger already-active coins
  (15+ buyers, 6+ SOL reserves) only until 26 coins have completed a
  round trip, covering the 20-coin minimum-activity bar; probes exit
  within ~2.5 minutes or at +4% / -6%.

On the published dev window the bot grades at about +0.01 SOL net PnL with
under 1% maximum drawdown and the guardrails met (27 coins).

## Layout

- `main.py` — the bot (Python 3.13, standard library only)
- `vendor/makefun_bot.py` — the make.fun replay protocol shim from the kit

## License

MIT — see `LICENSE`.
