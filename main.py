import os
import time
import json
import urllib.request
import urllib.parse

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")

if not TOKEN:
    raise RuntimeError("Missing TELEGRAM_BOT_TOKEN environment variable")

BASE_URL = f"https://api.telegram.org/bot{TOKEN}/"

def telegram(method, data=None):
    payload = urllib.parse.urlencode(data or {}).encode()
    request = urllib.request.Request(BASE_URL + method, data=payload)

    with urllib.request.urlopen(request, timeout=40) as response:
        return json.loads(response.read().decode())

def send_message(chat_id, text):
    telegram("sendMessage", {
        "chat_id": chat_id,
        "text": text
    })

def main():
    offset = None
    print("Telegram bot started")

    while True:
        try:
            params = {"timeout": 30}
            if offset is not None:
                params["offset"] = offset

            updates = telegram("getUpdates", params)

            for update in updates.get("result", []):
                offset = update["update_id"] + 1

                message = update.get("message", {})
                chat = message.get("chat", {})
                chat_id = chat.get("id")
                text = message.get("text", "").strip()

                if not chat_id:
                    continue

                if text == "/start":
                    send_message(
                        chat_id,
                        "تم تشغيل نظام مراقبة Binance بنجاح. "
                        "انتظر تجهيز خدمة التحليل."
                    )
                elif text == "/status":
                    send_message(chat_id, "البوت يعمل ويستقبل الأوامر.")
                elif text == "/help":
                    send_message(
                        chat_id,
                        "الأوامر المتاحة:\n/start\n/status\n/help"
                    )

        except Exception as error:
            print("Connection error:", str(error))
            time.sleep(5)

if __name__ == "__main__":
    main()
