"""main.py FINAL - الملفات الأخيرة كلها تشتغل مع بعض
المشكلة اللي كانت: الأسامي كانت غلط
انت عندك في الريبو ملفات بأسماء زي:
- early_trend_FIXED_V9.py
- catalyst_detector_V10.py
- pre_pump_V12_mtf.py
لكن main.py كان بينده على:
- import early_trend
فكان بيفشل لأنه مش لاقي early_trend.py

الحل: الأسامي لازم تبقى بالظبط كده، من غير FIXED ولا V9 في الاسم:
1. early_trend.py  -> ده V9
2. catalyst_detector_V10.py -> ده V10
3. pre_pump_V12_mtf.py -> ده V12 (ده اللي بيجمع كل الفريمات)
4. main.py -> ده FINAL اللي بينده عليهم كلهم
5. monitor.yml -> سليم زي ما هو

لو أي ملف ناقص، البوت هيكمل بالباقي ومش هيقف، والتقرير هيتبعت
"""

import os, traceback
from datetime import datetime

TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
CHAT = os.environ.get("TELEGRAM_CHAT_ID", "")

def send(msg):
    import requests
    print(f"[SEND] {msg[:150]}")
    if not TOKEN or not CHAT:
        print("Secrets ناقصة")
        return
    try:
        r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage",
            json={"chat_id": CHAT, "text": msg}, timeout=15)
        print(f"Telegram: {r.status_code}")
    except Exception as e:
        print(f"Telegram err: {e}")

def main():
    send(f"✅ البوت اشتغل FINAL - {datetime.now().strftime('%H:%M')} - V9 + V10 + V12 كلهم")
    lines = []

    # 1) V12 Pre-Pump MTF - قبل الصعود، كل الفريمات 5m + 15m + 1h + 4h + 1D
    try:
        from pre_pump_V12_mtf import run_pre_pump_mtf
        res = run_pre_pump_mtf(send)
        lines.append(f"🎯 V12 Pre-Pump MTF: لقى {res.get('found',0)}، بعت {res.get('sent',0)}")
    except Exception as e:
        print(f"V12 err: {e}")
        traceback.print_exc()
        lines.append(f"⚠️ V12 مش موجود أو فيه خطأ - اتأكد إن اسمه pre_pump_V12_mtf.py بالظبط: {e}")

    # 2) V10 Catalyst - تجميع قبل الصعود
    try:
        from catalyst_detector_V10 import run_catalyst
        res = run_catalyst(send)
        lines.append(f"🔥 V10 Catalyst: لقى {res.get('catalyst_found',0)}، بعت {res.get('sent',0)}")
    except Exception as e:
        print(f"V10 err: {e}")
        traceback.print_exc()
        lines.append(f"⚠️ V10 مش موجود - اتأكد إن اسمه catalyst_detector_V10.py: {e}")

    # 3) V9 Early Trend - كسر + ترييحة
    try:
        import early_trend
        if hasattr(early_trend, "run_early_trend"):
            early_trend.run_early_trend(send)
        elif hasattr(early_trend, "run"):
            early_trend.run(send)
        lines.append("📈 V9 Early Trend: شغال - WATCH مسموح في Bear Mode")
    except Exception as e:
        print(f"V9 err: {e}")
        traceback.print_exc()
        lines.append(f"⚠️ V9 مش موجود - اتأكد إن اسمه early_trend.py مش early_trend_FIXED_V9.py: {e}")

    report = (
        f"📊 تقرير الساعة FINAL - {datetime.now().strftime('%H:%M')}\n"
        + "\n".join(lines)
        + "\nلو V12 جاب 0، ده معناه مفيش تجميع على كل الفريمات الساعة دي، مش إن البوت واقف"
    )
    send(report)
    print("Done FINAL")

if __name__ == "__main__":
    main()
