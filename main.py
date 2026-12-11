"""main.py - بنفس الاسم اللي عندك
التعديل الجديد: بوابة أخيرة في main.py نفسه
لو أي ملف قديم (pre_pump أو catalyst أو early_trend) حاول يبعت RSPY / RSIMO / RAAPL ...
الرسالة مش هتوصل تليجرام خالص - هتتلغي هنا
مفيش رسالة بداية
"""
import os, re, traceback
from datetime import datetime

TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
CHAT = os.environ.get("TELEGRAM_CHAT_ID", "")

# نفس قايمة الأسهم المتوكنة - هنا كمان عشان main.py يلغيهم حتى لو الملفات القديمة لسه موجودة
BLOCKED = {"RIWF","RUE","RYSWY","RSIEGY","RSIMO","NVDX","RSPY","RQQQ","RNVDA","RAAPL","RMSFT","RTSLA","RGOOGL","RAMZN","RMETA","RAMD","RCOIN","RSPX","RVOO","MUUB","CYPHB","ZHIPUB","AVGOB","MINIMAXB"}
REAL_R = {"RAY","RUNE","RENDER","ROSE","RVN","RLC","RPL","RSR","RNDR","RACA","RIO","RAD","REQ","RIF","RLY"}

def is_blocked_msg(msg: str) -> bool:
    if not msg: return False
    # دور على أي رمز زي RSPY/USDT أو RAAPL/USDT جوه الرسالة
    for m in re.findall(r"\b([A-Z]{3,8})/USDT\b", msg):
        if m in BLOCKED:
            return True
        # R + اسم سهم/مؤشر + فاندينج None في نفس الرسالة = متوكن
        if m.startswith("R") and len(m) >= 4 and m not in REAL_R:
            if "None" in msg and ("فاندينج" in msg or "Funding" in msg or "OI None" in msg or "فاندينج: None" in msg):
                return True
            if m in ("RSPY","RQQQ","RNVDA","RAAPL","RMSFT"):
                return True
    return False

def send(msg):
    import requests
    # البوابة: لو الرسالة فيها سهم متوكن - الغيها ومتبهتهاش
    if is_blocked_msg(msg):
        print(f"[MAIN GATE] ⛔ رسالة ملغية - فيها سهم متوكن: {msg[:80]}")
        return
    print(f"[SEND] {msg[:120]}")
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
    lines = []
    for mod_name, func_names in [
        ("pre_pump_detector", ["run_pre_pump_mtf","run_pre_pump","run"]),
        ("catalyst_detector", ["run_catalyst","run"]),
        ("early_trend", ["run_early_trend","run"]),
        ("early_money_flow", ["run_money_flow","run"]),
    ]:
        try:
            mod = __import__(mod_name)
            called = False
            for fn in func_names:
                if hasattr(mod, fn):
                    getattr(mod, fn)(send)
                    called = True
                    break
            lines.append(f"✅ {mod_name}.py: شغال")
        except Exception as e:
            print(f"{mod_name} err: {e}")
            lines.append(f"⚠️ {mod_name}.py: خطأ - {e}")
    report = f"📊 تقرير الساعة - {datetime.now().strftime('%H:%M')}\n" + "\n".join(lines)
    send(report)
    print("Done main.py")

if __name__ == "__main__":
    main()
