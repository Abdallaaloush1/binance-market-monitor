
import os
import json
import urllib.request
import urllib.parse
from datetime import datetime, timezone

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

BASE = "https://data-api.binance.vision"


def binance_get(path, params=None):
    query = urllib.parse.urlencode(params or {})
    url = BASE + path + ("?" + query if query else "")

    request = urllib.request.Request(
        url,
        headers={"User-Agent": "MarketMonitor/1.0"}
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode())


def get_klines(interval, limit=500, start_time=None):
    params = {
        "symbol": "BTCUSDT",
        "interval": interval,
        "limit": limit
    }

    if start_time is not None:
        params["startTime"] = start_time

    raw = binance_get("/api/v3/klines", params)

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

    return [
        c for c in candles
        if c["close_time"] < now_ms
    ]


def ema_series(values, period):
    if len(values) < period:
        raise ValueError("Not enough EMA data")

    result = [None] * (period - 1)
    current = sum(values[:period]) / period
    result.append(current)

    factor = 2 / (period + 1)

    for value in values[period:]:
        current = (
            value * factor
            + current * (1 - factor)
        )
        result.append(current)

    return result


def calculate_rsi(values, period=14):
    changes = [
        values[i] - values[i - 1]
        for i in range(1, len(values))
    ]

    if len(changes) < period:
        raise ValueError("Not enough RSI data")

    gains = [max(x, 0) for x in changes]
    losses = [max(-x, 0) for x in changes]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(changes)):
        avg_gain = (
            avg_gain * (period - 1) + gains[i]
        ) / period

        avg_loss = (
            avg_loss * (period - 1) + losses[i]
        ) / period

    if avg_loss == 0:
        return 100.0

    if avg_gain == 0:
        return 0.0

    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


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
        now.year,
        now.month,
        now.day,
        tzinfo=timezone.utc
    )

    start_ms = int(midnight.timestamp() * 1000)

    candles = closed_candles(
        get_klines("5m", 500, start_ms)
    )

    total_volume = sum(
        c["volume"] for c in candles
    )

    if total_volume <= 0:
        raise RuntimeError("Daily VWAP volume unavailable")

    weighted_price = sum(
        (
            (c["high"] + c["low"] + c["close"]) / 3
        ) * c["volume"]
        for c in candles
    )

    return weighted_price / total_volume


def analyze(interval, daily_vwap):
    candles = closed_candles(
        get_klines(interval, 500)
    )

    closes = [
        c["close"] for c in candles
    ]

    if len(closes) < 220:
        raise RuntimeError(
            f"Not enough closed candles: {interval}"
        )

    macd_line, signal_line, histogram = (
        calculate_macd(closes)
    )

    candle_time = datetime.fromtimestamp(
        candles[-1]["close_time"] / 1000,
        timezone.utc
    ).strftime("%Y-%m-%d %H:%M:%S")

    return {
        "price": closes[-1],
        "ema20": ema_series(closes, 20)[-1],
        "ema50": ema_series(closes, 50)[-1],
        "ema200": ema_series(closes, 200)[-1],
        "rsi": calculate_rsi(closes, 14),
        "macd": macd_line,
        "signal": signal_line,
        "histogram": histogram,
        "vwap": daily_vwap,
        "candle_time": candle_time
    }


def analyze_order_book():
    book = binance_get(
        "/api/v3/depth",
        {
            "symbol": "BTCUSDT",
            "limit": 500
        }
    )

    bids = [
        (float(p), float(q))
        for p, q in book["bids"]
    ]

    asks = [
        (float(p), float(q))
        for p, q in book["asks"]
    ]

    if not bids or not asks:
        raise RuntimeError("Order book unavailable")

    best_bid = bids[0][0]
    best_ask = asks[0][0]

    if best_ask <= best_bid:
        raise RuntimeError("Invalid order book prices")

    midpoint = (best_bid + best_ask) / 2

    spread = best_ask - best_bid
    spread_pct = spread / midpoint * 100

    lower = midpoint * 0.999
    upper = midpoint * 1.001

    bid_levels = [
        (price, qty)
        for price, qty in bids
        if price >= lower
    ]

    ask_levels = [
        (price, qty)
        for price, qty in asks
        if price <= upper
    ]

    bid_liquidity = sum(
        price * qty
        for price, qty in bid_levels
    )

    ask_liquidity = sum(
        price * qty
        for price, qty in ask_levels
    )

    bid_min = min(price for price, qty in bids)
    ask_max = max(price for price, qty in asks)

    bid_coverage = bid_min <= lower
    ask_coverage = ask_max >= upper

    coverage_ok = bid_coverage and ask_coverage

    if coverage_ok and ask_liquidity > 0:
        imbalance = bid_liquidity / ask_liquidity
    else:
        imbalance = None

    return {
        "bid": best_bid,
        "ask": best_ask,
        "midpoint": midpoint,
        "spread": spread,
        "spread_pct": spread_pct,
        "bid_liquidity": bid_liquidity,
        "ask_liquidity": ask_liquidity,
        "imbalance": imbalance,
        "bid_levels": len(bid_levels),
        "ask_levels": len(ask_levels),
        "bid_min": bid_min,
        "ask_max": ask_max,
        "lower": lower,
        "upper": upper,
        "coverage_ok": coverage_ok,
        "bid_coverage": bid_coverage,
        "ask_coverage": ask_coverage
    }


def send_telegram(message):
    if not TOKEN or not CHAT_ID:
        raise RuntimeError("Telegram secrets are missing")

    url = (
        f"https://api.telegram.org/bot"
        f"{TOKEN}/sendMessage"
    )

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

    frames = [
        ("1H", "1h"),
        ("15M", "15m"),
        ("5M", "5m")
    ]

    report = [
        "BTC/USDT - التقرير الفني وفحص السيولة",
        "المصدر: Binance Spot",
        "الشموع: مغلقة فقط",
        "VWAP: يوم UTC الحالي",
        "طريقة VWAP: Typical Price من شموع 5m مغلقة"
    ]

    for label, interval in frames:
        data = analyze(interval, daily_vwap)

        report.append(
            f"\n--- {label} ---\n"
            f"الإغلاق: {data['price']:,.2f}\n"
            f"EMA20: {data['ema20']:,.2f}\n"
            f"EMA50: {data['ema50']:,.2f}\n"
            f"EMA200: {data['ema200']:,.2f}\n"
            f"RSI14: {data['rsi']:.2f}\n"
            f"MACD: {data['macd']:.4f}\n"
            f"Signal: {data['signal']:.4f}\n"
            f"Histogram: {data['histogram']:.4f}\n"
            f"Daily VWAP: {data['vwap']:,.2f}\n"
            f"Candle Close Time (UTC): {data['candle_time']}"
        )

    book = analyze_order_book()

    spread_status = (
        "ضمن الحد التجريبي"
        if book["spread_pct"] <= 0.05
        else "مرتفع - يحتاج مراجعة"
    )

    if book["imbalance"] is not None:
        imbalance_text = f"{book['imbalance']:.3f}"
    else:
        imbalance_text = "غير متاح - تغطية النطاق غير مكتملة"

    coverage_text = (
        "مكتملة"
        if book["coverage_ok"]
        else "غير مكتملة - لا تعتمد مقارنة السيولة"
    )

    report.append(
        "\n--- فحص دفتر الأوامر ---\n"
        f"وقت أخذ اللقطة (UTC): "
        f"{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}\n"
        "عدد مستويات دفتر الأوامر المطلوبة: 500\n"
        f"أفضل Bid: {book['bid']:,.2f}\n"
        f"أفضل Ask: {book['ask']:,.2f}\n"
        f"Spread: {book['spread']:.2f} USDT\n"
        f"Spread %: {book['spread_pct']:.5f}%\n"
        f"حالة السبريد: {spread_status}\n"
        "نطاق حساب السيولة المطلوب:\n"
        f"{book['lower']:,.2f} إلى {book['upper']:,.2f}\n"
        f"أقل سعر شراء معروض: {book['bid_min']:,.2f}\n"
        f"أعلى سعر بيع معروض: {book['ask_max']:,.2f}\n"
        f"تغطية الشراء: {'مكتملة' if book['bid_coverage'] else 'ناقصة'}\n"
        f"تغطية البيع: {'مكتملة' if book['ask_coverage'] else 'ناقصة'}\n"
        f"التغطية الإجمالية: {coverage_text}\n"
        "السيولة المحسوبة داخل النطاق:\n"
        f"شراء: {book['bid_liquidity']:,.2f} USDT\n"
        f"بيع: {book['ask_liquidity']:,.2f} USDT\n"
        f"نسبة سيولة الشراء/البيع: {imbalance_text}\n"
        f"مستويات الشراء داخل النطاق: {book['bid_levels']}\n"
        f"مستويات البيع داخل النطاق: {book['ask_levels']}"
    )

    report.append(
        "\nتنبيه: دفتر الأوامر لقطة لحظية قابلة للتغيير "
        "أو إلغاء الأوامر.\n"
        "السبريد 0.05% حد تجريبي وليس معيار قبول نهائيًا.\n"
        "البيانات للفحص والتحليل فقط، "
        "ولا تمثل توصية أو تنفيذ تداول."
    )

    send_telegram("\n".join(report))

    print("Combined market analysis completed")


if __name__ == "__main__":
    main()
