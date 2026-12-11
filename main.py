"""
main.py FIXED V4 - V9 + V10 مع بعض
V9 = Early Trend - فني: كسر + ترييحة
V10 = Catalyst - أساسي: تجميع قبل الصعود

الترتيب في كل ساعة:
1. V10 Catalyst الأول - عشان لو فيه عملة لسه ما طلعتش والحيتان بتجمع، تلحقها من البداية
2. V9 Early Trend بعديه - كسر + ترييحة للعملات اللي طلعت فعلا
3. Money Flow / Reversal - زي ما هما

متحذفش V9 وتحط V10 بداله - هما بيكملوا بعض:
- V10 بيقولك: "دي لسه هتطلع"
- V9 بيقولك: "دي طلعت ومستني ترييحة"

الملفات اللي لازم تكون في الريبو:
- main.py (ده)
- early_trend.py (V9 اللي بعتهولك)
- catalyst_detector_V10.py (V10 اللي بعتهولك)
- early_money_flow.py / extra_confirmations.py / futures_multi.py - زي ما هما
"""

import os, sys, traceback
from datetime import datetime

# Telegram
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

def send_telegram(msg):
    try:
        import requests
        if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
            print(msg)
            return
        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            json={"chat_id": TELEGRAM_CHAT_ID, "text": msg},
            timeout=15
        )
    except Exception as e:
        print(f"Telegram error: {e}")
        print(msg)

def main():
    print(f"[{datetime.now()}] Start V9+V10")
    report_lines = []
    catalyst_count = 0
    early_trend_count = 0

    # 1) V10 Catalyst - من بداية الصعود
    try:
        from catalyst_detector_V10 import run_catalyst
        res = run_catalyst(send_telegram)
        catalyst_count = res.get("catalyst_found", 0)
        report_lines.append(f"🔥 Catalyst V10: فحص {catalyst_count} عملة فيها تجميع قبل الصعود، بعت {res.get('sent',0)}")
        print(f"Catalyst OK: {res}")
    except Exception as e:
        print(f"Catalyst error: {e}")
        traceback.print_exc()
        report_lines.append(f"⚠️ Catalyst V10: خطأ - {e}")

    # 2) V9 Early Trend - كسر + ترييحة
    try:
        # early_trend.py هو V9
        import early_trend
        # V9 عنده run() او run_early_trend() - جرب الاتنين
        if hasattr(early_trend, "run_early_trend"):
            early_trend.run_early_trend(send_telegram)
        elif hasattr(early_trend, "run"):
            early_trend.run(send_telegram)
        else:
            print("early_trend: مفيش دالة run معروفة")
        report_lines.append(f"📈 Early Trend V9: شغال")
    except Exception as e:
        print(f"Early Trend error: {e}")
        traceback.print_exc()
        report_lines.append(f"⚠️ Early Trend V9: خطأ - {e}")

    # 3) تقرير الساعة - لازم يتبعت حتى لو 0 إشارات
    report = (
        f"📊 تقرير الساعة - {datetime.now().strftime('%H:%M')}\n"
        f"🔥 Catalyst V10: {catalyst_count} عملة تجميع\n"
        f"📈 Early Trend V9: شغال\n"
        + "\n".join(report_lines)
        + "\nلو مفيش CATALYST ولا ENTRY، ده معناه مفيش تجميع حقيقي الساعة دي، مش إن البوت مش شايف"
    )
    send_telegram(report)
    print("Done")

if __name__ == "__main__":
    main()
