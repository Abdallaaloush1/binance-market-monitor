"""main.py - بنفس الاسم اللي عندك
كل الفلاتر الأربعة بتفحص مع بعض في نفس التشغيلة:
pre_pump + catalyst + early_trend + early_money_flow
+ منع التكرار: نفس العملة لو ظهرت في فلترين، تتبعت مرة واحدة بس
+ بوابة الأسهم المتوكنة: أي RSPY / RSIMO / RAAPL مش هيوصل
+ تقرير مفصل: اتفحص كام، اتفلتر كام، WATCH مين، ENTRY مين
مفيش رسالة بداية
"""
import os, re, traceback
from datetime import datetime
TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
CHAT = os.environ.get("TELEGRAM_CHAT_ID", "")
BLOCKED = {"RIWF","RUE","RYSWY","RSIEGY","RSIMO","NVDX","RSPY","RQQQ","RNVDA","RAAPL","RMSFT","RTSLA","RGOOGL","RAMZN","RMETA","RAMD","RCOIN","RSPX","RVOO","MUUB","CYPHB","ZHIPUB","AVGOB","MINIMAXB"}
REAL_R = {"RAY","RUNE","RENDER","ROSE","RVN","RLC","RPL","RSR","RNDR"}
SENT = set()  # منع التكرار - العملة اللي اتبعتت متتبعتش تاني في نفس التشغيلة
STATS = {}
def is_blocked_msg(msg):
    if not msg: return False
    for m in re.findall(r"\b([A-Z]{3,8})/USDT\b", msg):
        if m in BLOCKED: return True
        if m.startswith("R") and len(m)>=4 and m not in REAL_R:
            if "None" in msg and ("فاندينج" in msg or "OI None" in msg): return True
    return False
def send(msg):
    import requests
    if is_blocked_msg(msg):
        print(f"[MAIN GATE] الغاء سهم متوكن: {msg[:80]}")
        STATS.setdefault("filtered_blocked", []).append(msg[:60])
        return
    # منع التكرار: لو العملة دي اتبعتت قبل كده في نفس التشغيلة، الغيها
    m = re.search(r"\b([A-Z]{3,8})/USDT\b", msg)
    if m:
        coin = m.group(1)
        if coin in SENT:
            print(f"[DEDUP] الغاء تكرار {coin} - اتبعت قبل كده")
            return
        SENT.add(coin)
    print(f"[SEND] {msg[:120]}")
    if "WATCH" in msg or "PRE-PUMP" in msg or "MONEY FLOW" in msg or "TREND" in msg or "CATALYST" in msg:
        STATS.setdefault("watchlist", []).append(msg.splitlines()[0][:90] if msg.splitlines() else msg[:60])
    if "[ENTRY" in msg:
        STATS.setdefault("entries", []).append(msg.splitlines()[0][:90] if msg.splitlines() else msg[:60])
    if not TOKEN or not CHAT:
        print("Secrets ناقصة"); return
    try:
        r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", json={"chat_id": CHAT, "text": msg}, timeout=15)
        print(f"Telegram: {r.status_code}")
    except Exception as e:
        print(f"Telegram err: {e}")
def fmt(name, res):
    if not isinstance(res, dict):
        return f"✅ {name}.py: شغال - مفيش تفاصيل"
    ch=res.get("checked",0); fl=res.get("filtered",0)
    w=res.get("watchlist",[]); e=res.get("entries",[])
    sk=res.get("skipped","")
    out=[f"✅ {name}.py: شغال", f"   ├─ اتفحص: {ch} زوج", f"   ├─ اتفلتر (أسهم متوكنة): {fl}"]
    out.append(f"   ├─ WATCH: {len(w) if isinstance(w,list) else w} - {', '.join(w[:5]) if isinstance(w,list) and w else 'مفيش'}")
    out.append(f"   ├─ ENTRY: {len(e) if isinstance(e,list) else e} - {', '.join(e[:5]) if isinstance(e,list) and e else 'مفيش'}")
    if sk: out.append(f"   └─ متفحصش: {sk}")
    return "\n".join(out)
def main():
    SENT.clear(); STATS.clear()
    details=[]
    for mod_name, fns in [("pre_pump_detector",["run_pre_pump_mtf","run_pre_pump","run"]),("catalyst_detector",["run_catalyst","run"]),("early_trend",["run_early_trend","run"]),("early_money_flow",["run_money_flow","run"])]:
        try:
            mod=__import__(mod_name); res={}
            for fn in fns:
                if hasattr(mod, fn):
                    res=getattr(mod, fn)(send); break
            details.append(fmt(mod_name,res))
        except Exception as e:
            print(f"{mod_name} err: {e}"); traceback.print_exc()
            details.append(f"⚠️ {mod_name}.py: خطأ - {e}")
    report=f"📊 تقرير الساعة - {datetime.now().strftime('%H:%M')} - كل الفلاتر فحصت مع بعض\n\n" + "\n\n".join(details)
    report+=f"\n\n📌 ملخص التشغيلة (بعد منع التكرار):"
    report+=f"\n- رسايل اتلغت (أسهم متوكنة): {len(STATS.get('filtered_blocked',[]))}"
    report+=f"\n- إجمالي WATCH (من غير تكرار): {len(STATS.get('watchlist',[]))}"
    report+=f"\n- إجمالي ENTRY: {len(STATS.get('entries',[]))}"
    if not STATS.get('watchlist') and not STATS.get('entries'):
        report+="\n- مفيش إشارات الساعة دي - السوق مفيهوش تأكيد كافي، استنى الساعة الجاية"
    send(report)
    print("Done main.py - كل الفلاتر مع بعض")
if __name__=="__main__": main()
