
import os
import json
import urllib.request
import urllib.parse

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

def get_binance_data():
    url = (
        "https://data-api.binance.vision"
        "/api/v3/ticker/24hr?symbol=BTCUSDT"
    )

    request = urllib.request.Request(
        url,
        headers={"User-Agent": "BinanceMarketMonitor/1.0"}
    )

    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode())

def send_telegram(text):
    if not TOKEN or not CHAT_ID:
        raise RuntimeError("Telegram secrets are missing")

    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"

    data = urllib.parse.urlencode({
        "chat_id": CHAT_ID,
        "text": text
    }).encode()

    request = urllib.request.Request(url, data=data)

    with urllib.request.urlopen(request, timeout=20) as response:
        result = json.loads(response.read().decode())

    if not result.get("ok"):
        raise RuntimeError("Telegram delivery failed")

def main():
    market = get_binance_data()

    price = float(market["lastPrice"])
    change = float(market["priceChangePercent"])
    high = float(market["highPrice"])
    low = float(market["lowPrice"])
    volume = float(market["volume"])

    message = (
        "اختبار الاتصال ببيانات Binance نجح\n\n"
        "الزوج: BTC/USDT\n"
        f"السعر الحالي: {price:,.2f} USDT\n"
        f"التغير خلال 24 ساعة: {change:+.2f}%\n"
        f"أعلى سعر: {high:,.2f}\n"
        f"أقل سعر: {low:,.2f}\n"
        f"حجم التداول: {volume:,.4f} BTC\n\n"
        "هذه بيانات سوق Spot، وليست توصية تداول."
    )

    send_telegram(message)
    print("Binance market data test completed")

if __name__ == "__main__":
    main()
