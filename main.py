
import os
import json
import urllib.request
import urllib.parse
from datetime import datetime, timezone

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

BASE = "https://data-api.binance.vision"

def get_klines(interval, limit=500, start_time=None):
    params = {
        "symbol": "BTCUSDT",
        "interval": interval,
        "limit": limit
    }

    if start_time is not None:
        params["startTime"] = start_time

    url = BASE + "/api/v3/klines?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "MarketMonitor/1.0"}
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        raw = json.loads(response.read().decode())

    return [
        {
            "time": int(k[0]),
            "close_time": int(k[6]),
            "close": float(k[4]),
            "high": float(k[2]),
            "low": float(k[3]),
            "volume": float(k[5])
        }
        for k in raw
    ]

def closed_candles(candles):
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    return [c for c in candles if c["close_time"] < now_ms]

def ema_series(values, period):
    if len(values) < period:
        raise ValueError("Not enough data for EMA")

    result = [None] * (period - 1)
    current = sum(values[:period]) / period
    result.append(current)

    factor = 2 / (period + 1)

    for value in values[period:]:
        current = value * factor + current * (1 - factor)
        result.append(current)

    return result

def calculate_rsi(values, period=14):
    changes = [
        values[i] - values[i - 1]
        for i in range(1, len(values))
    ]

    if len(changes) < period:
        raise ValueError("Not enough data for RSI")

    gains = [max(change, 0) for change in changes]
    losses = [max(-change, 0) for change in changes]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(changes)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period

    if avg_loss == 0:
        return 100.0

    relative_strength = avg_gain / avg_loss
    return 100 - (100 / (1 + relative_strength))

def calculate_macd(values):
    fast = ema_series(values, 12)
    slow = ema_series(values, 26)

    macd_values = [
        fast[i] - slow[i]
        for i in range(25, len(values))
    ]

    signal_values = ema_series(macd_values, 9)

    macd_line = macd_values[-1]
    signal_line = signal_values[-1]

    return (
        macd_line,
        signal_line,
        macd_line - signal_line
    )

def calculate_daily_vwap():
    now = datetime.now(timezone.utc)
    midnight = datetime(
        now.year, now.month, now.day,
        tzinfo=timezone.utc
    )

    start_ms = int(midnight.timestamp() * 1000)

    candles = get_klines(
        "5m",
        limit=500,
        start_time=start_ms
    )

    candles = closed_candles(candles)

    total_volume = sum(c["volume"] for c in candles)

    if total_volume == 0:
        raise ValueError("No daily volume available for VWAP")

    weighted_price = sum(
        ((c["high"] + c["low"] + c["close"]) / 3)
        * c["volume"]
        for c in candles
    )

    return weighted_price / total_volume

def analyze(interval, daily_vwap):
    candles = closed_candles(
        get_klines(interval, limit=500)
    )

    closes = [c["close"] for c in candles]

    if len(closes) < 220:
        raise ValueError(f"Not enough closed candles for {interval}")

    ema20 = ema_series(closes, 20)[-1]
    ema50 = ema_series(closes, 50)[-1]
    ema200 = ema_series(closes, 200)[-1]

    rsi_value = calculate_rsi(closes, 14)
    macd_line, signal_line, histogram = calculate_macd(closes)

    return {
        "price": closes[-1],
        "ema20": ema20,
        "ema50": ema50,
        "ema200": ema200,
        "rsi": rsi_value,
        "macd": macd_line,
        "signal": signal_line,
        "histogram": histogram,
        "vwap": daily_vwap,
        "candle_time": candles[-1]["close_time"]
    }

def send_telegram(message):
    if not TOKEN or not CHAT_ID:
        raise RuntimeError("Telegram secrets are missing")

    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"

    data = urllib.parse.urlencode({
        "chat_id": CHAT_ID,
        "text": message
    }).encode()

    request = urllib.request.Request(url, data=data)

    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.loads(response.read().decode())

    if not result.get("ok"):
        raise RuntimeError("Telegram delivery failed")

def main():
    daily_vwap = calculate_daily_vwap()

    timeframes = [
        ("1H", "1h"),
        ("15M", "15m"),
        ("5M", "5m")
    ]

    report = [
        "BTC/USDT - التحليل الفني المحسّن",
        "المصدر: Binance Spot",
        "VWAP: جلسة UTC الحالية، من شموع 5 دقائق",
        "الحساب يعتمد على الشموع المغلقة فقط"
    ]

    for label, interval in timeframes:
        data = analyze(interval, daily_vwap)

        report.append(
            f"\n--- إطار {label} ---\n"
            f"آخر إغلاق: {data['price']:,.2f}\n"
            f"EMA 20: {data['ema20']:,.2f}\n"
            f"EMA 50: {data['ema50']:,.2f}\n"
            f"EMA 200: {data['ema200']:,.2f}\n"
            f"RSI 14: {data['rsi']:.2f}\n"
            f"MACD: {data['macd']:.4f}\n"
            f"Signal: {data['signal']:.4f}\n"
            f"Histogram: {data['histogram']:.4f}\n"
            f"Daily VWAP: {data['vwap']:,.2f}"
        )

    report.append(
        "\nالنتائج مؤشرات فنية فقط وليست توصية تداول."
    )

    send_telegram("\n".join(report))
    print("Improved technical analysis completed")

if __name__ == "__main__":
    main()
