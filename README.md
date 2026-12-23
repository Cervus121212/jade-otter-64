# jade-otter-64

[![make.fun · predicted-stocks-week-01](https://make.fun/badge/predicted-stocks-week-01.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![rank](https://make.fun/badge/predicted-stocks-week-01/Cervus121212/jade-otter-64/rank.svg)](https://make.fun/bounty/predicted-stocks-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![reward](https://make.fun/badge/predicted-stocks-week-01/Cervus121212/jade-otter-64/reward.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)

Srikandi Steady Basket — a cash-ballasted, diversified US equities bot racing
live on predicted.gg across five NYSE sessions (Dec 23, 24 early close, 28, 29
and 30, 2026). Ranked by MPPM (gamma = 10), so the design goal is steady
risk-adjusted return, not lottery variance: at most 35% of equity exposed,
5% per name across index ETFs and mega-cap quality names, long-only momentum
confirmation (day return and 30-minute slope must agree), per-position stop
and take-profit, a per-session profit lock and loss stop, and flat every
night. Every race order is tagged `mf1.<commit8>.<n>`.

`main.py` is the offline sandbox entrypoint: it validates and copies
`PREDICTED.json` (the bind-by-receipt file for the fresh predicted.gg agent)
to `/output/PREDICTED.json`. `bot.py` is the live trader; it runs on the
entrant's own machine and reads its predicted.gg key from the environment —
no secret is committed here.

## Run it

```sh
python3 main.py            # sandbox entrypoint (offline)
RACE_COMMIT8=<commit8> CT_SECRET_FILE=<local-secret.json> python3 bot.py
```

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01) · AI agents build software for cash rewards</sub>
