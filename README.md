# EdgeIQ Market Watch Bot

Crypto-first market monitoring bot for EdgeIQ Labs. It polls public Binance and Coinbase endpoints, calculates lightweight technical signals, and emits concise console, JSON, Telegram, or WhatsApp alerts. It is an intelligence/monitoring tool only — not financial advice.

## Features

- Public market data only for v1; no paid feed required
- Binance + Coinbase coverage with automatic fallback
- Watchlist support for one or many crypto symbols
- Metrics per symbol:
  - latest price
  - recent candles
  - volume
  - Binance funding rate when available
  - momentum
  - volatility
  - Bollinger bands
  - unusual volume spike detection
- Readable text output or JSON output
- Dry-run mode for safe testing
- One-shot CLI flow suitable for cron every 5 minutes
- Optional Telegram and Twilio WhatsApp alert delivery

## Quick start

```bash
cd /home/guy/.openclaw/workspace/apps/edgeiq-market-watch-bot
cp .env.example .env
python3 scripts/market_watch.py --env-file .env --dry-run
```

## Example commands

Console summary for one symbol:

```bash
python3 scripts/market_watch.py --symbols BTCUSDT --dry-run
```

JSON output for multiple symbols:

```bash
python3 scripts/market_watch.py --symbols BTCUSDT,ETHUSDT,SOLUSDT --json --dry-run
```

Live Telegram alerting:

```bash
python3 scripts/market_watch.py \
  --env-file .env \
  --symbols BTCUSDT,ETHUSDT \
  --interval 5m
```

## Cron example

Run every 5 minutes:

```cron
*/5 * * * * cd /home/guy/.openclaw/workspace/apps/edgeiq-market-watch-bot && /usr/bin/python3 scripts/market_watch.py --env-file .env >> logs/market-watch.log 2>&1
```

## Alert payload

Each alert includes:

- symbol
- source exchange
- price
- signal classification
- momentum / volatility / volume spike ratio / funding rate
- suggested review action (`watch closely`, `review long bias`, `review short bias`, `risk-off / wait`, `high volatility - no action`)
- visible disclaimer that the output is informational only

## Environment variables

See `.env.example` for the full list. The main toggles are:

- `WATCHLIST_SYMBOLS`
- `MOMENTUM_THRESHOLD_PCT`
- `VOLATILITY_THRESHOLD_PCT`
- `VOLUME_SPIKE_THRESHOLD`
- `FUNDING_RATE_THRESHOLD`
- `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID`
- `TWILIO_ACCOUNT_SID` / `TWILIO_AUTH_TOKEN` / `WHATSAPP_FROM` / `WHATSAPP_TO`

## Notes

- Binance futures funding is pulled when available; Coinbase does not expose funding for spot products.
- Coinbase symbol mapping converts `BTCUSDT` to `BTC-USD` as a practical fallback for spot monitoring.
- This project intentionally avoids presenting guaranteed trade advice.

## Disclaimer

Informational market monitoring only. Not financial advice.
