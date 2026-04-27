#!/usr/bin/env python3
import argparse
import json
import os
import statistics
import sys
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

DEFAULT_DISCLAIMER = "Informational market monitoring only. Not financial advice."
DEFAULT_SYMBOLS = ["BTCUSDT"]
BINANCE_BASE = "https://api.binance.com"
BINANCE_FUTURES_BASE = "https://fapi.binance.com"
COINBASE_BASE = "https://api.exchange.coinbase.com"


def load_env_file(path: Optional[str]) -> None:
    if not path:
        return
    env_path = Path(path)
    if not env_path.exists():
        return
    for line in env_path.read_text().splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_float(name: str, default: float) -> float:
    value = os.getenv(name)
    if value is None or value == "":
        return default
    return float(value)


def http_json(url: str, headers: Optional[Dict[str, str]] = None, timeout: int = 20):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return json.loads(response.read().decode(charset))


@dataclass
class Candle:
    open_time: int
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass
class MarketSnapshot:
    symbol: str
    source: str
    price: float
    funding_rate: Optional[float]
    candles: List[Candle]


@dataclass
class SignalSummary:
    symbol: str
    source: str
    price: float
    funding_rate: Optional[float]
    momentum_pct: float
    volatility_pct: float
    bollinger_upper: float
    bollinger_mid: float
    bollinger_lower: float
    volume_latest: float
    volume_avg: float
    volume_spike_ratio: float
    band_position: str
    triggered: bool
    signal: str
    action: str
    reasons: List[str]
    disclaimer: str = DEFAULT_DISCLAIMER


class MarketWatchBot:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.disclaimer = args.disclaimer
        self.momentum_threshold = args.momentum_threshold
        self.volatility_threshold = args.volatility_threshold
        self.volume_spike_threshold = args.volume_spike_threshold
        self.band_break_tolerance = args.band_break_tolerance

    def run(self) -> List[SignalSummary]:
        summaries = []
        for symbol in self.args.symbols:
            snapshot = self.fetch_snapshot(symbol)
            summary = self.build_signal(snapshot)
            summaries.append(summary)
        return summaries

    def fetch_snapshot(self, symbol: str) -> MarketSnapshot:
        errors = []
        for fetcher in (self.fetch_binance_snapshot, self.fetch_coinbase_snapshot):
            try:
                return fetcher(symbol)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{fetcher.__name__}: {exc}")
        raise RuntimeError(f"Failed to fetch {symbol} from all providers: {' | '.join(errors)}")

    def fetch_binance_snapshot(self, symbol: str) -> MarketSnapshot:
        ticker = http_json(f"{BINANCE_BASE}/api/v3/ticker/price?symbol={urllib.parse.quote(symbol)}")
        klines = http_json(
            f"{BINANCE_BASE}/api/v3/klines?symbol={urllib.parse.quote(symbol)}&interval={self.args.interval}&limit={self.args.candle_limit}"
        )
        funding_rate = None
        try:
            funding = http_json(
                f"{BINANCE_FUTURES_BASE}/fapi/v1/fundingRate?symbol={urllib.parse.quote(symbol)}&limit=1"
            )
            if funding:
                funding_rate = float(funding[-1]["fundingRate"])
        except Exception:
            funding_rate = None
        candles = [
            Candle(
                open_time=int(item[0]),
                open=float(item[1]),
                high=float(item[2]),
                low=float(item[3]),
                close=float(item[4]),
                volume=float(item[5]),
            )
            for item in klines
        ]
        return MarketSnapshot(symbol=symbol, source="binance", price=float(ticker["price"]), funding_rate=funding_rate, candles=candles)

    def fetch_coinbase_snapshot(self, symbol: str) -> MarketSnapshot:
        product = self.to_coinbase_product(symbol)
        ticker = http_json(f"{COINBASE_BASE}/products/{product}/ticker", headers={"User-Agent": "edgeiq-market-watch-bot"})
        granularity = self.coinbase_granularity(self.args.interval)
        candles_raw = http_json(
            f"{COINBASE_BASE}/products/{product}/candles?granularity={granularity}",
            headers={"User-Agent": "edgeiq-market-watch-bot"},
        )
        candles_sorted = sorted(candles_raw, key=lambda row: row[0])[-self.args.candle_limit :]
        candles = [
            Candle(
                open_time=int(item[0]) * 1000,
                low=float(item[1]),
                high=float(item[2]),
                open=float(item[3]),
                close=float(item[4]),
                volume=float(item[5]),
            )
            for item in candles_sorted
        ]
        return MarketSnapshot(symbol=symbol, source="coinbase", price=float(ticker["price"]), funding_rate=None, candles=candles)

    @staticmethod
    def to_coinbase_product(symbol: str) -> str:
        bases = ["USDT", "USD", "USDC"]
        for quote in bases:
            if symbol.endswith(quote):
                base = symbol[: -len(quote)]
                if quote == "USDT":
                    quote = "USD"
                return f"{base}-{quote}"
        raise ValueError(f"Unsupported symbol for Coinbase mapping: {symbol}")

    @staticmethod
    def coinbase_granularity(interval: str) -> int:
        mapping = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "6h": 21600, "1d": 86400}
        if interval not in mapping:
            raise ValueError(f"Unsupported interval for Coinbase candles: {interval}")
        return mapping[interval]

    def build_signal(self, snapshot: MarketSnapshot) -> SignalSummary:
        closes = [c.close for c in snapshot.candles]
        volumes = [c.volume for c in snapshot.candles]
        if len(closes) < max(self.args.bollinger_period, 3):
            raise RuntimeError(f"Not enough candles to analyze {snapshot.symbol}")

        lookback = min(self.args.momentum_lookback, len(closes) - 1)
        momentum_pct = pct_change(closes[-lookback - 1], closes[-1])
        returns = [pct_change(closes[i - 1], closes[i]) for i in range(1, len(closes))]
        volatility_pct = statistics.pstdev(returns[-self.args.volatility_period :]) if len(returns) >= 2 else 0.0
        window = closes[-self.args.bollinger_period :]
        band_mid = statistics.mean(window)
        band_std = statistics.pstdev(window) if len(window) > 1 else 0.0
        band_upper = band_mid + (self.args.bollinger_stddev * band_std)
        band_lower = band_mid - (self.args.bollinger_stddev * band_std)
        volume_latest = volumes[-1]
        volume_window = volumes[-self.args.volume_lookback :]
        volume_avg = statistics.mean(volume_window)
        volume_spike_ratio = (volume_latest / volume_avg) if volume_avg else 0.0

        reasons: List[str] = []
        direction = "neutral"
        if momentum_pct >= self.momentum_threshold:
            reasons.append(f"momentum +{momentum_pct:.2f}%")
            direction = "bullish"
        elif momentum_pct <= -self.momentum_threshold:
            reasons.append(f"momentum {momentum_pct:.2f}%")
            direction = "bearish"

        if volatility_pct >= self.volatility_threshold:
            reasons.append(f"volatility {volatility_pct:.2f}%")

        if volume_spike_ratio >= self.volume_spike_threshold:
            reasons.append(f"volume {volume_spike_ratio:.2f}x avg")

        tolerance = self.band_break_tolerance / 100.0
        if snapshot.price >= band_upper * (1 + tolerance):
            reasons.append("price above upper band")
            band_position = "above_upper"
        elif snapshot.price <= band_lower * (1 - tolerance):
            reasons.append("price below lower band")
            band_position = "below_lower"
        else:
            band_position = "inside_bands"

        if snapshot.funding_rate is not None and abs(snapshot.funding_rate) >= self.args.funding_rate_threshold:
            reasons.append(f"funding {snapshot.funding_rate:.4f}")

        triggered = bool(reasons)
        signal, action = self.classify(direction, volatility_pct, band_position, volume_spike_ratio)

        return SignalSummary(
            symbol=snapshot.symbol,
            source=snapshot.source,
            price=snapshot.price,
            funding_rate=snapshot.funding_rate,
            momentum_pct=momentum_pct,
            volatility_pct=volatility_pct,
            bollinger_upper=band_upper,
            bollinger_mid=band_mid,
            bollinger_lower=band_lower,
            volume_latest=volume_latest,
            volume_avg=volume_avg,
            volume_spike_ratio=volume_spike_ratio,
            band_position=band_position,
            triggered=triggered,
            signal=signal,
            action=action,
            reasons=reasons or ["no alert thresholds breached"],
            disclaimer=self.disclaimer,
        )

    def classify(self, direction: str, volatility_pct: float, band_position: str, volume_spike_ratio: float) -> Tuple[str, str]:
        if volatility_pct >= self.volatility_threshold * 1.75:
            return "high-volatility", "high volatility - no action"
        if direction == "bullish" and band_position != "below_lower":
            return "bullish-momentum", "review long bias"
        if direction == "bearish" and band_position != "above_upper":
            return "bearish-momentum", "review short bias"
        if volume_spike_ratio >= self.volume_spike_threshold:
            return "volume-anomaly", "watch closely"
        return "neutral", "risk-off / wait"


def pct_change(start: float, end: float) -> float:
    if start == 0:
        return 0.0
    return ((end - start) / start) * 100.0


def format_text(summary: SignalSummary) -> str:
    funding = "n/a" if summary.funding_rate is None else f"{summary.funding_rate:.4f}"
    reasons = ", ".join(summary.reasons)
    return (
        f"[{summary.symbol}] {summary.signal}\n"
        f"source={summary.source} price={summary.price:.4f} action={summary.action}\n"
        f"momentum={summary.momentum_pct:.2f}% volatility={summary.volatility_pct:.2f}% volume={summary.volume_spike_ratio:.2f}x funding={funding}\n"
        f"bands=({summary.bollinger_lower:.4f}, {summary.bollinger_mid:.4f}, {summary.bollinger_upper:.4f}) band_position={summary.band_position}\n"
        f"reasons={reasons}\n"
        f"disclaimer={summary.disclaimer}"
    )


def send_telegram(summary: SignalSummary, bot_token: str, chat_id: str) -> None:
    payload = urllib.parse.urlencode({"chat_id": chat_id, "text": format_text(summary)})
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{bot_token}/sendMessage",
        data=payload.encode("utf-8"),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(req, timeout=20):
        return


def send_whatsapp(summary: SignalSummary, account_sid: str, auth_token: str, from_number: str, to_number: str) -> None:
    payload = urllib.parse.urlencode({"From": from_number, "To": to_number, "Body": format_text(summary)})
    url = f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json"
    credentials = f"{account_sid}:{auth_token}".encode("utf-8")
    auth_header = "Basic " + __import__("base64").b64encode(credentials).decode("ascii")
    req = urllib.request.Request(
        url,
        data=payload.encode("utf-8"),
        headers={"Authorization": auth_header, "Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(req, timeout=20):
        return


def maybe_send_alerts(summaries: List[SignalSummary], args: argparse.Namespace) -> List[str]:
    events = []
    for summary in summaries:
        if not summary.triggered:
            continue
        if args.dry_run:
            events.append(f"DRY-RUN alert for {summary.symbol}")
            continue
        if args.telegram_bot_token and args.telegram_chat_id:
            send_telegram(summary, args.telegram_bot_token, args.telegram_chat_id)
            events.append(f"Telegram alert sent for {summary.symbol}")
        if all([args.twilio_account_sid, args.twilio_auth_token, args.whatsapp_from, args.whatsapp_to]):
            send_whatsapp(
                summary,
                args.twilio_account_sid,
                args.twilio_auth_token,
                args.whatsapp_from,
                args.whatsapp_to,
            )
            events.append(f"WhatsApp alert sent for {summary.symbol}")
    return events


def parse_args() -> argparse.Namespace:
    pre_parser = argparse.ArgumentParser(add_help=False)
    pre_parser.add_argument("--env-file", default=os.getenv("ENV_FILE", ".env"))
    pre_args, _ = pre_parser.parse_known_args()
    load_env_file(pre_args.env_file)

    parser = argparse.ArgumentParser(description="Crypto-first market monitoring bot for EdgeIQ Labs")
    parser.add_argument("--env-file", default=pre_args.env_file)
    parser.add_argument("--symbols", default=os.getenv("WATCHLIST_SYMBOLS", ",".join(DEFAULT_SYMBOLS)))
    parser.add_argument("--interval", default=os.getenv("CANDLE_INTERVAL", "5m"))
    parser.add_argument("--candle-limit", type=int, default=int(os.getenv("CANDLE_LIMIT", "50")))
    parser.add_argument("--momentum-lookback", type=int, default=int(os.getenv("MOMENTUM_LOOKBACK", "6")))
    parser.add_argument("--volatility-period", type=int, default=int(os.getenv("VOLATILITY_PERIOD", "20")))
    parser.add_argument("--bollinger-period", type=int, default=int(os.getenv("BOLLINGER_PERIOD", "20")))
    parser.add_argument("--bollinger-stddev", type=float, default=float(os.getenv("BOLLINGER_STDDEV", "2")))
    parser.add_argument("--volume-lookback", type=int, default=int(os.getenv("VOLUME_LOOKBACK", "20")))
    parser.add_argument("--momentum-threshold", type=float, default=env_float("MOMENTUM_THRESHOLD_PCT", 1.25))
    parser.add_argument("--volatility-threshold", type=float, default=env_float("VOLATILITY_THRESHOLD_PCT", 1.8))
    parser.add_argument("--volume-spike-threshold", type=float, default=env_float("VOLUME_SPIKE_THRESHOLD", 1.8))
    parser.add_argument("--funding-rate-threshold", type=float, default=env_float("FUNDING_RATE_THRESHOLD", 0.0008))
    parser.add_argument("--band-break-tolerance", type=float, default=env_float("BAND_BREAK_TOLERANCE_PCT", 0.1))
    parser.add_argument("--json", action="store_true", default=env_bool("OUTPUT_JSON", False))
    parser.add_argument("--dry-run", action="store_true", default=env_bool("DRY_RUN", True))
    parser.add_argument("--disclaimer", default=os.getenv("ALERT_DISCLAIMER", DEFAULT_DISCLAIMER))
    parser.add_argument("--telegram-bot-token", default=os.getenv("TELEGRAM_BOT_TOKEN"))
    parser.add_argument("--telegram-chat-id", default=os.getenv("TELEGRAM_CHAT_ID"))
    parser.add_argument("--twilio-account-sid", default=os.getenv("TWILIO_ACCOUNT_SID"))
    parser.add_argument("--twilio-auth-token", default=os.getenv("TWILIO_AUTH_TOKEN"))
    parser.add_argument("--whatsapp-from", default=os.getenv("WHATSAPP_FROM"))
    parser.add_argument("--whatsapp-to", default=os.getenv("WHATSAPP_TO"))
    args = parser.parse_args()
    args.symbols = [item.strip().upper() for item in str(args.symbols).split(",") if item.strip()]
    return args


def main() -> int:
    args = parse_args()
    bot = MarketWatchBot(args)
    summaries = bot.run()
    alert_events = maybe_send_alerts(summaries, args)
    if args.json:
        payload = {
            "generated_at": int(time.time()),
            "alerts": alert_events,
            "summaries": [asdict(item) for item in summaries],
        }
        print(json.dumps(payload, indent=2))
    else:
        for summary in summaries:
            print(format_text(summary))
            print()
        if alert_events:
            print("Alerts:")
            for event in alert_events:
                print(f"- {event}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
