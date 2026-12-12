"""main.py - بنفس الاسم القديم، بالتعديلات الجديدة
- بيقرا TELEGRAM_TOKEN من env اللي المونيتر بيجيبه من TELEGRAM_BOT_TOKEN
- بيشغل early_trend.py (V9 + V12 MTF جواه) و early_money_flow.py
- مفيش ملفات جديدة، مفيش أسامي جديدة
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
    send(f"✅ البوت اشتغل - {datetime.now().strftime('%H:%M')} - main.py بنفس الاسم القديم")
    lines = []
    # early_trend.py - جواه V9 + V12 MTF (كل الفريمات)
    try:
        import early_trend
        if hasattr(early_trend, "run_early_trend"):
            early_trend.run_early_trend(send)
        elif hasattr(early_trend, "run"):
            early_trend.run(send)
        lines.append("📈 early_trend.py: شغال - V9 + V12 MTF جواه")
    except Exception as e:
        print(f"early_trend err: {e}")
        traceback.print_exc()
        lines.append(f"⚠️ early_trend.py: خطأ - {e}")
    # early_money_flow.py - جواه Catalyst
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
