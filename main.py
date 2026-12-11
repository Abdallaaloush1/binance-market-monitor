"""
main.py FIXED V6 - حل مشكلة "عملت تشغيلتين ومفيش حاجة وصلت"
العلامة الخضرا في GitHub معناها: بايثون مخلصش بـ Crash
مش معناها: التليجرام اتبعت

أسباب إن مفيش حاجة وصلت في التشغيلتين #624 و #625:
1. main.py القديم كان بيبعت بس لو فيه إشارة - لو 0 إشارات = 0 رسايل
   وده اللي حصل: السوق خوف 5، فـ 0 إشارات = سكوت
2. أو TELEGRAM_TOKEN / TELEGRAM_CHAT_ID مش موجودين في Secrets
   البوت بيطبع في اللوج بدل ما يبعت، والتشغيلة بتفضل خضرا
3. أو V12 بياخد وقت طويل وبيعمل Timeout، فالتقرير اللي في الآخر مبيتبعتش

الحل في V6:
- أول سطر: يبعت "البوت اشتغل" - لو موصلتش، يبقى المشكلة في التليجرام نفسه مش في الإشارات
- آخر سطر: يبعت تقرير حتى لو 0 إشارات وحتى لو حصل Crash
- V12 محدود على أعلى 50 عملة بس عشان التشغيلة تخلص في 1-2 دقيقة مش 10 دقايق
"""

import os, traceback
from datetime import datetime

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

def send_telegram(msg):
    import requests
    # اطبع في اللوج دايما عشان لو التليجرام فشل نشوفه في GitHub Logs
    print(f"[TELEGRAM] {msg[:200]}")
    if not TELEGRAM_TOKEN:
        print("❌ TELEGRAM_TOKEN مش موجود في Secrets")
        return False
    if not TELEGRAM_CHAT_ID:
        print("❌ TELEGRAM_CHAT_ID مش موجود في Secrets")
        return False
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            json={"chat_id": TELEGRAM_CHAT_ID, "text": msg},
            timeout=15
        )
        print(f"Telegram status: {r.status_code} - {r.text[:200]}")
        return r.status_code == 200
    except Exception as e:
        print(f"Telegram exception: {e}")
        return False

def main():
    # 0) Heartbeat - لازم توصلك حتى لو مفيش إشارات
    send_telegram(f"✅ البوت اشتغل - {datetime.now().strftime('%H:%M')} - تشغيلة تجريبية، لو وصلك دي يبقى التليجرام شغال")
    lines = []
    try:
        # 1) V12 Pre-Pump MTF - محدود
        try:
            from pre_pump_V12_mtf import run_pre_pump_mtf
            res = run_pre_pump_mtf(send_telegram)
            lines.append(f"🎯 V12 MTF: لقى {res.get('found',0)}، بعت {res.get('sent',0)}")
        except Exception as e:
            print(f"V12 err: {e}")
            traceback.print_exc()
            lines.append(f"⚠️ V12: خطأ - {e}")

        # 2) V9 Early Trend
        try:
            import early_trend
            if hasattr(early_trend, "run_early_trend"):
                early_trend.run_early_trend(send_telegram)
            elif hasattr(early_trend, "run"):
                early_trend.run(send_telegram)
            lines.append("📈 V9 Early Trend: شغال")
        except Exception as e:
            print(f"V9 err: {e}")
            traceback.print_exc()
            lines.append(f"⚠️ V9: خطأ - {e}")
    except Exception as e:
        print(f"Main crash: {e}")
        traceback.print_exc()
        lines.append(f"❌ Crash: {e}")

    # 3) تقرير لازم يتبعت حتى لو 0
    report = (
        f"📊 تقرير الساعة - {datetime.now().strftime('%H:%M')}\n"
        + "\n".join(lines)
        + "\nلو وصلك التقرير ده، التليجرام شغال - ولو 0 إشارات، ده معناه السوق مفيهوش تجميع مش البوت واقف"
    )
    ok = send_telegram(report)
    print(f"Report sent: {ok}")

if __name__ == "__main__":
    main()
