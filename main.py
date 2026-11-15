
import os
import json
import urllib.request
import urllib.parse

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

BASE = "https://data-api.binance.vision"

def get_klines(interval):
    url = f"{BASE}/api/v3/klines?symbol=BTCUSDT&interval={interval}&limit=250"
    request = urllib.request.Request(url)

    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.loads(response.read().decode())

    # استبعاد الشمعة الحالية غير المكتملة
    return [
        {
            "close": float(k[4]),
            "high": float(k[2]),
            "low": float(k[3]),
            "volume": float(k[5])
        }
        for k in data[:-1]
    ]

def ema(values, period):
    multiplier = 2 / (period + 1)
    result = values[0]

    for value in values[1:]:
        result = (value * multiplier) + (result * (1 - multiplier))

    return result

def rsi(values, period=14):
    gains = []
    losses = []

    for i in range(1, len(values)):
        change = values[i] - values[i - 1]
        gains.append(max(change, 0))
        losses.append(max(-change, 0))

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period

    if avg_loss == 0:
        return 100

    return 100 - (100 / (1 + avg_gain / avg_loss))

def macd(values):
    fast = 2 / 13
    slow = 2 / 27
    signal_factor = 2 / 10

    fast_ema = values[0]
    slow_ema = values[0]
    signal = 0
    previous_macd = []

    for value in values:
        fast_ema = value * fast + fast_ema * (1 - fast)
        slow_ema = value * slow + slow_ema * (1 - slow)
        previous_macd.append(fast_ema - slow_ema)

    signal = previous_macd[0]

    for value in previous_macd[1:]:
        signal = value * signal_factor + signal * (1 - signal_factor)

    return previous_macd[-1], signal, previous_macd[-1] - signal

def analyze(interval):
    candles = get_klines(interval)
    closes = [c["close"] for c in candles]

    if len(closes) < 220:
        raise RuntimeError(f"Not enough candles for {interval}")

    ema20 = ema(closes[-220:], 20)
    ema50 = ema(closes[-220:], 50)
    ema200 = ema(closes, 200)

    rsi_value = rsi(closes[-100:], 14)
    macd_line, signal_line, histogram = macd(closes[-100:])

    total_volume = sum(c["volume"] for c in candles)
    vwap = sum(
        ((c["high"] + c["low"] + c["close"]) / 3) * c["volume"]
        for c in candles
    ) / total_volume

    return {
        "price": closes[-1],
        "ema20": ema20,
        "ema50": ema50,
        "ema200": ema200,
        "rsi": rsi_value,
        "macd": macd_line,
        "signal": signal_line,
        "histogram": histogram,
        "vwap": vwap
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
    timeframes = [
        ("1H", "1h"),
        ("15M", "15m"),
        ("5M", "5m")
    ]

    report = ["BTC/USDT - التحليل الفني التجريبي"]

    for label, interval in timeframes:
        data = analyze(interval)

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
            f"VWAP (250 شمعة): {data['vwap']:,.2f}"
        )

    report.append(
        "\nهذه نتائج مؤشرات فنية فقط، وليست إشارة دخول أو توصية تداول."
    )

    send_telegram("\n".join(report))
    print("Technical analysis completed successfully")

if __name__ == "__main__":
    main()
