"""
main.py FIXED V5 - تشخيص التقرير اللي بعته
التقرير بتاعك:
- REVERSAL: 53 فحص، 53 فشل اتجاه 1H -> كل العملات هابطة على الساعة
- EARLY TREND: 53 فحص، 0 WATCH -> نسخة قديمة، V8 كان بيلغي المراقبة في Bear Mode
- MONEY FLOW: 320 فحص، 0 تجميع -> السوق في خوف شديد، مفيش تجميع
- Fear & Greed 5 خوف شديد -> ده يفسر كل الأصفار
- ETF 403 + Liquidations غير متاح -> مشكلة API مش مشكلة إشارات

الحل:
1. ركب V9 + V12 - V9 بيسمح بـ WATCH في Bear Mode، V12 بيفحص كل الفريمات
2. Early Trend لازم يفحص 170 مش 53 - الـ 53 دي عشان Binance محظور على سيرفر GitHub US
3. ETF: Farside محظور 403، نستخدم بديل CoinGlass أو نلغي adj
4. Liquidations: Binance API مفيش تصفيات آخر ساعة، نستخدم Coinglass أو نلغي adj
"""

import os, traceback
from datetime import datetime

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
        print(f"Telegram err: {e}")
        print(msg)

def main():
    print(f"[{datetime.now()}] Start V5 - V9 + V12 MTF")
    lines = []

    # 1) V12 Pre-Pump MTF - الأول، قبل الصعود، كل الفريمات
    try:
        from pre_pump_V12_mtf import run_pre_pump_mtf
        res = run_pre_pump_mtf(send_telegram)
        lines.append(f"🎯 Pre-Pump V12 MTF: فحص كل المنصات، لقى {res.get('found',0)}، بعت {res.get('sent',0)}")
    except Exception as e:
        print(f"V12 err: {e}")
        traceback.print_exc()
        lines.append(f"⚠️ Pre-Pump V12: خطأ - {e} - اتأكد إن ملف pre_pump_V12_mtf.py موجود جنب main.py")

    # 2) V9 Early Trend - كسر + ترييحة
    try:
        import early_trend
        if hasattr(early_trend, "run_early_trend"):
            early_trend.run_early_trend(send_telegram)
        elif hasattr(early_trend, "run"):
            early_trend.run(send_telegram)
        lines.append("📈 Early Trend V9: شغال - لازم يفحص 170 مش 53")
    except Exception as e:
        print(f"V9 err: {e}")
        traceback.print_exc()
        lines.append(f"⚠️ Early Trend V9: خطأ - {e}")

    # 3) تقرير الساعة - لازم يتبعت حتى لو 0
    report = (
        f"📊 تقرير الساعة - {datetime.now().strftime('%H:%M')}\n"
        + "\n".join(lines)
        + "\nملاحظة: لو Fear & Greed 5 خوف شديد، 0 إشارات صح - أحسن من صفقة غلط في سوق هابط"
    )
    send_telegram(report)
    print("Done V5")

if __name__ == "__main__":
    main()
