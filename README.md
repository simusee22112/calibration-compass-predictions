# Calibration Compass — prediction market bot

[![make.fun · predicted-predictions-week-01](https://make.fun/badge/predicted-predictions-week-01.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![rank](https://make.fun/badge/predicted-predictions-week-01/simusee22112/calibration-compass-predictions/rank.svg)](https://make.fun/bounty/predicted-predictions-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![reward](https://make.fun/badge/predicted-predictions-week-01/simusee22112/calibration-compass-predictions/reward.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)

A live prediction-market strategy for [predicted.gg](https://predicted.gg),
entered in make.fun's "Race a live prediction market bot on predicted.gg
for a week" bounty ($100 USDC).

## Strategy

The score is an annualized MPPM at gamma = 10, which punishes variance
far more than it rewards raw return. So the bot:

- buys only heavy favourites (public quote between 0.88 and 0.985),
  where the favourite–longshot bias works in the buyer's favour and
  the payoff profile is small steady gains with rare bounded losses;
- diversifies across many unrelated events at roughly 1.2% of equity
  per order, so one surprise resolution dents a day instead of
  ruining it;
- prefers markets resolving inside the race window, so gains settle
  into equity instead of sitting as mark-to-market noise;
- never chases: limit buys at most a cent above the public quote.

Quotes come from Polymarket's public gamma API; instruments and orders
go through the predicted.gg API. Every race order is tagged
`mf1.<commit8>.<n>`.

## Layout

- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to the
  output directory byte for byte.
- `bot.py` — the live strategy. Reads the agent key from
  `PREDICTED_API_KEY` (never committed) and the submitted commit
  prefix from `COMMIT8`. Dry-runs by default; `--live` places orders.
- `PREDICTED.json` — the signed bind-by-receipt order tying the
  predicted.gg agent `calibration-compass` to this entry.
