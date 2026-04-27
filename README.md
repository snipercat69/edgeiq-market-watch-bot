# 📈 EdgeIQ Market Watch Bot

**Automated market monitoring and price alert bot for traders and investors.**

Track price movements, set alerts on threshold conditions, and receive real-time Telegram/Slack notifications when market conditions match your criteria.

[![Project Stage](https://img.shields.io/badge/Stage-Beta-blue)](https://edgeiqlabs.com)
[![Python](https://img.shields.io/badge/Python-3.8+-green)](https://python.org)
[![License](https://img.shields.io/badge/License-MIT-orange)](LICENSE)

---

## What It Does

Monitors market prices and conditions on configurable intervals, evaluates user-defined alert rules, and pushes notifications through Telegram or Slack when thresholds are crossed.

---

## Key Features

- **Multi-market tracking** — stocks, crypto, forex via public APIs
- **Threshold alerts** — price above/below/change% triggers
- **Telegram/Slack delivery** — instant push notifications
- **Alert history** — SQLite-backed alert log
- **Scheduled monitoring** — cron-friendly, no daemon required
- **Colorama output** — clean terminal output with color coding

---

## Prerequisites

- Python 3.8+
- `requests`, `colorama`

---

## Installation

```bash
git clone https://github.com/snipercat69/edgeiq-market-watch-bot.git
cd edgeiq-market-watch-bot
pip install -r requirements.txt
```

---

## Quick Start

```bash
# Watch a single symbol
python3 scripts/market_watch.py --symbol AAPL --above 150 --alert telegram

# Set a price drop alert
python3 scripts/market_watch.py --symbol BTC --below 40000 --alert slack

# Run continuous monitoring
python3 scripts/market_watch.py --watch-list symbols.txt --interval 300
```

---

## Pricing

| Tier | Price | Features |
|------|-------|----------|
| **Free** | $0 | 3 symbols, 15-min interval |
| **Pro** | $15/mo | Unlimited symbols, 1-min interval, CSV export |
| **Lifetime** | $80 one-time | All Pro features, forever |

---

## Support

Open an issue at: https://github.com/snipercat69/edgeiq-market-watch-bot/issues

---

*Part of EdgeIQ Labs — [edgeiqlabs.com](https://edgeiqlabs.com)*
