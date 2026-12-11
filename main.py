"""main.py - بنفس الاسم اللي عندك، بينده على الملفات بنفس أساميها اللي في صورتك
الملفات اللي عندك (8 ملفات):
- catalyst_detector.py
- early_money_flow.py
- early_trend.py
- extra_confirmations.py
- futures_multi.py
- main.py (ده)
- monitor.yml
- pre_pump_detector.py

مفيش V10 ولا V12 ولا FINAL في الاسم - الأسامي دي هي اللي عندك بالظبط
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
    send(f"✅ البوت اشتغل - {datetime.now().strftime('%H:%M')} - main.py بنفس الاسم")
    lines = []
    # 1) pre_pump_detector.py - قبل الصعود، كل الفريمات - بنفس اسمه اللي عندك
    try:
        import pre_pump_detector
        if hasattr(pre_pump_detector, "run_pre_pump_mtf"):
            res = pre_pump_detector.run_pre_pump_mtf(send)
        elif hasattr(pre_pump_detector, "run_pre_pump"):
            res = pre_pump_detector.run_pre_pump(send)
        elif hasattr(pre_pump_detector, "run"):
            res = pre_pump_detector.run(send)
        else:
            res = {}
        lines.append(f"🎯 pre_pump_detector.py: شغال - لقى {res.get('found',0) if isinstance(res, dict) else 0}")
    except Exception as e:
        print(f"pre_pump err: {e}")
        traceback.print_exc()
        lines.append(f"⚠️ pre_pump_detector.py: خطأ - {e}")
    # 2) catalyst_detector.py - بنفس اسمه اللي عندك
    try:
        import catalyst_detector
        if hasattr(catalyst_detector, "run_catalyst"):
            res = catalyst_detector.run_catalyst(send)
        elif hasattr(catalyst_detector, "run"):
            res = catalyst_detector.run(send)
        else:
            res = {}
        lines.append(f"🔥 catalyst_detector.py: شغال")
    except Exception as e:
        print(f"catalyst err: {e}")
        lines.append(f"⚠️ catalyst_detector.py: خطأ - {e}")
    # 3) early_trend.py - بنفس اسمه
    try:
        import early_trend
        if hasattr(early_trend, "run_early_trend"):
            early_trend.run_early_trend(send)
        elif hasattr(early_trend, "run"):
            early_trend.run(send)
        lines.append("📈 early_trend.py: شغال")
    except Exception as e:
        print(f"early_trend err: {e}")
        lines.append(f"⚠️ early_trend.py: خطأ - {e}")
    # 4) early_money_flow.py
    try:
        import early_money_flow
        if hasattr(early_money_flow, "run_money_flow"):
            early_money_flow.run_money_flow(send)
        elif hasattr(early_money_flow, "run"):
            early_money_flow.run(send)
        lines.append("💰 early_money_flow.py: شغال")
    except Exception as e:
        print(f"money_flow err: {e}")
        lines.append(f"⚠️ early_money_flow.py: خطأ - {e}")

    report = f"📊 تقرير الساعة - {datetime.now().strftime('%H:%M')}\n" + "\n".join(lines)
    send(report)
    print("Done main.py")

if __name__ == "__main__":
    main()
