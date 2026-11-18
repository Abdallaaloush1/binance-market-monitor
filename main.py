"""
main.py - المنسق
يشغل النظامين بشكل مستقل:
- Reversal كما هو (futures_multi.py)
- Early Trend مستقل (early_trend.py)
لو واحد فشل، التاني يكمل
"""

import os
import requests
from datetime import datetime, timezone

from futures_multi import run_reversal
from early_trend import run_early_trend

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")


def send_telegram(msg: str):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print(f"[TELEGRAM SKIP] {msg[:200]}")
        return
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        requests.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": msg}, timeout=15)
    except Exception as e:
        print(f"Telegram error: {e}")


def main():
    print(f"Start {datetime.now(timezone.utc).isoformat()}")
    # 1. Reversal - دون تغيير
    try:
        rev = run_reversal(send_telegram)
    except Exception as e:
        print(f"Reversal error: {e}")
        rev = {"checked": 0, "failed_1h": 0, "new_signals": 0}

    # 2. Early Trend - مستقل
    try:
        trend = run_early_trend(send_telegram)
    except Exception as e:
        print(f"Early Trend error: {e}")
        trend = {"checked": 0, "failed": 0, "watchlist_total": 0, "new_watches": 0, "new_entries": 0}

    diag = (
        "تقرير تشخيص Binance Spot + Multi-Exchange Perpetuals\n\n"
        "--- REVERSAL | كما هو دون تغيير ---\n"
        f"الأزواج المفحوصة: {rev.get('checked')}\n"
        f"فشل اتجاه 1H: {rev.get('failed_1h')}\n"
        f"إشارات جديدة: {rev.get('new_signals')}\n\n"
        "--- EARLY TREND | مستقل ---\n"
        f"الأزواج المفحوصة: {trend.get('checked')}\n"
        f"أخطاء: {trend.get('failed')}\n"
        f"قايمة المراقبة الحالية: {trend.get('watchlist_total')}\n"
        f"مراقبة جديدة WATCH: {trend.get('new_watches')}\n"
        f"دخول جديد ENTRY: {trend.get('new_entries')}\n\n"
        "ملاحظة: WATCH = مراقبة فقط، متدخلش. ENTRY = دخول بعد التأكيد."
    )
    send_telegram(diag)
    print(diag)


if __name__ == "__main__":
    main()
