import os
import json
import urllib.request
import urllib.parse

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

def send_message(text):
    if not TOKEN or not CHAT_ID:
        raise RuntimeError("Telegram secrets are not configured")

    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"

    data = urllib.parse.urlencode({
        "chat_id": CHAT_ID,
        "text": text
    }).encode()

    request = urllib.request.Request(url, data=data)

    with urllib.request.urlopen(request, timeout=20) as response:
        result = json.loads(response.read().decode())

    if not result.get("ok"):
        raise RuntimeError("Telegram message failed")

def main():
    send_message(
        "تم تشغيل نظام Binance Market Monitor بنجاح.\n"
        "الاتصال بتيليجرام يعمل.\n"
        "مرحلة تحليل السوق لم تبدأ بعد."
    )
    print("Test message sent successfully")

if __name__ == "__main__":
    main()
