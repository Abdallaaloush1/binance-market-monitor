"""main.py - بنفس الاسم اللي عندك
التقرير الجديد المفصل زي الأول:
- كام زوج اتفحص
- كام واحد اتفلتر (أسهم متوكنة)
- قايمة المراقبة WATCH
- إشارات ENTRY اللي اتبعتت
- إيه اللي متفحصش وليه
مفيش رسالة بداية
"""
import os, re, traceback
from datetime import datetime

TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
CHAT = os.environ.get("TELEGRAM_CHAT_ID", "")

BLOCKED = {"RIWF","RUE","RYSWY","RSIEGY","RSIMO","NVDX","RSPY","RQQQ","RNVDA","RAAPL","RMSFT","RTSLA","RGOOGL","RAMZN","RMETA","RAMD","RCOIN","RSPX","RVOO","MUUB","CYPHB","ZHIPUB","AVGOB","MINIMAXB"}
REAL_R = {"RAY","RUNE","RENDER","ROSE","RVN","RLC","RPL","RSR","RNDR","RACA","RIO","RAD","REQ","RIF","RLY"}

def is_blocked_msg(msg: str) -> bool:
    if not msg: return False
    for m in re.findall(r"\b([A-Z]{3,8})/USDT\b", msg):
        if m in BLOCKED: return True
        if m.startswith("R") and len(m) >= 4 and m not in REAL_R:
            if "None" in msg and ("فاندينج" in msg or "OI None" in msg): return True
    return False

# إحصائيات التشغيلة دي - كل ملف بيملاها
STATS = {}

def send(msg):
    import requests
    if is_blocked_msg(msg):
        print(f"[MAIN GATE] ⛔ رسالة ملغية - سهم متوكن: {msg[:80]}")
        # عدها في الإحصائيات
        STATS.setdefault("filtered_blocked", []).append(msg[:60])
        return
    print(f"[SEND] {msg[:120]}")
    if "WATCH" in msg or "مراقبة" in msg:
        STATS.setdefault("watchlist", []).append(msg.splitlines()[0][:80] if msg.splitlines() else msg[:60])
    if "ENTRY" in msg or "دخول" in msg:
        STATS.setdefault("entries", []).append(msg.splitlines()[0][:80] if msg.splitlines() else msg[:60])
    if not TOKEN or not CHAT:
        print("Secrets ناقصة"); return
    try:
        r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage",
            json={"chat_id": CHAT, "text": msg}, timeout=15)
        print(f"Telegram: {r.status_code}")
    except Exception as e:
        print(f"Telegram err: {e}")

def fmt_stats(name, res):
    """يحول نتيجة أي ملف لتقرير مفصل"""
    if not isinstance(res, dict):
        return f"✅ {name}.py: شغال - مفيش تفاصيل راجعة من الملف"
    checked = res.get("checked", res.get("scanned", res.get("total", 0)))
    filtered = res.get("filtered", res.get("filtered_tokenized", 0))
    watch = res.get("watchlist", res.get("watch", []))
    entries = res.get("entries", res.get("signals", []))
    skipped = res.get("skipped", res.get("not_checked", ""))
    lines = [f"✅ {name}.py: شغال"]
    lines.append(f"   ├─ اتفحص: {checked} زوج")
    lines.append(f"   ├─ اتفلتر (أسهم متوكنة): {filtered}")
    if isinstance(watch, list):
        lines.append(f"   ├─ قايمة المراقبة WATCH: {len(watch)} - {', '.join(watch[:5]) if watch else 'مفيش'}")
    if isinstance(entries, list):
        lines.append(f"   ├─ إشارات ENTRY: {len(entries)} - {', '.join(entries[:5]) if entries else 'مفيش'}")
    if skipped:
        lines.append(f"   └─ متفحصش: {skipped}")
    return "\n".join(lines)

def main():
    STATS.clear()
    details = []
    for mod_name, func_names in [
        ("pre_pump_detector", ["run_pre_pump_mtf","run_pre_pump","run"]),
        ("catalyst_detector", ["run_catalyst","run"]),
        ("early_trend", ["run_early_trend","run"]),
        ("early_money_flow", ["run_money_flow","run"]),
    ]:
        try:
            mod = __import__(mod_name)
            res = {}
            for fn in func_names:
                if hasattr(mod, fn):
                    res = getattr(mod, fn)(send)
                    break
            details.append(fmt_stats(mod_name, res))
        except Exception as e:
            print(f"{mod_name} err: {e}")
            traceback.print_exc()
            details.append(f"⚠️ {mod_name}.py: خطأ - {e}")

    # التقرير المفصل زي الأول
    report = f"📊 تقرير الساعة - {datetime.now().strftime('%H:%M')}\n"
    report += "\n\n".join(details)
    report += f"\n\n📌 ملخص التشغيلة:"
    report += f"\n- رسايل اتلغت (أسهم متوكنة): {len(STATS.get('filtered_blocked', []))}"
    report += f"\n- إجمالي WATCH: {len(STATS.get('watchlist', []))}"
    report += f"\n- إجمالي ENTRY: {len(STATS.get('entries', []))}"
    if not STATS.get('watchlist') and not STATS.get('entries'):
        report += "\n- مفيش إشارات الساعة دي - السوق مفيهوش تأكيد كافي، استنى الساعة الجاية"
    send(report)
    print("Done main.py")

if __name__ == "__main__":
    main()
