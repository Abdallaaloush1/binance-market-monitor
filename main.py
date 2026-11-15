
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

def get_order_book():
    return binance_get(
        "/api/v3/depth",
        {"symbol": "BTCUSDT", "limit": 100}
    )

def analyze_liquidity():
    book = get_order_book()

    bids = [
        (float(price), float(qty))
        for price, qty in book["bids"]
    ]

    asks = [
        (float(price), float(qty))
        for price, qty in book["asks"]
    ]

    if not bids or not asks:
        raise RuntimeError("Order book is empty")

    best_bid = bids[0][0]
    best_ask = asks[0][0]

    midpoint = (best_bid + best_ask) / 2
    spread = best_ask - best_bid
    spread_pct = (spread / midpoint) * 100

    # السيولة ضمن نطاق 0.10% من منتصف السعر
    lower = midpoint * 0.999
    upper = midpoint * 1.001

    bid_liquidity = sum(
        price * qty
        for price, qty in bids
        if price >= lower
    )

    ask_liquidity = sum(
        price * qty
        for price, qty in asks
        if price <= upper
    )

    return {
        "bid": best_bid,
        "ask": best_ask,
        "midpoint": midpoint,
        "spread": spread,
        "spread_pct": spread_pct,
        "bid_liquidity": bid_liquidity,
        "ask_liquidity": ask_liquidity,
        "bid_levels": len(bids),
        "ask_levels": len(asks)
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
    data = analyze_liquidity()

    # حد تجريبي للفحص فقط وليس معيار قبول نهائي
    spread_limit = 0.05

    if data["spread_pct"] <= spread_limit:
        spread_status = "ضمن الحد التجريبي"
    else:
        spread_status = "مرتفع - رفض مبدئي"

    imbalance = (
        data["bid_liquidity"] / data["ask_liquidity"]
        if data["ask_liquidity"] > 0 else None
    )

    report = (
        "BTC/USDT - فحص جودة السوق\n"
        "المصدر: Binance Spot Order Book\n\n"
        f"أفضل شراء Bid: {data['bid']:,.2f}\n"
        f"أفضل بيع Ask: {data['ask']:,.2f}\n"
        f"منتصف السعر: {data['midpoint']:,.2f}\n"
        f"فرق السعر: {data['spread']:.2f} USDT\n"
        f"Spread: {data['spread_pct']:.5f}%\n"
        f"الحالة: {spread_status}\n\n"
        "السيولة ضمن نطاق 0.10%:\n"
        f"شراء: {data['bid_liquidity']:,.2f} USDT\n"
        f"بيع: {data['ask_liquidity']:,.2f} USDT\n"
        f"نسبة شراء/بيع: "
        f"{imbalance:.3f}" if imbalance is not None else
        "نسبة شراء/بيع: غير متاحة"
    )

    report += (
        "\n\n"
        f"مستويات الشراء: {data['bid_levels']}\n"
        f"مستويات البيع: {data['ask_levels']}\n"
        "\nهذا فحص سيولة لحظي، وليس توصية تداول."
    )

    send_telegram(report)
    print("Order book quality test completed")

if __name__ == "__main__":
    main()
