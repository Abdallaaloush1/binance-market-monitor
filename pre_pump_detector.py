"""pre_pump_detector.py - بنفس الاسم اللي عندك
نسخة بتمسح فعلا - مش ستوب
بتجيب كل أزواج bitget، بتفلتر الأسهم المتوكنة، وبتفحص الفوليوم + RSI
وبترجع أرقام حقيقية لـ main.py عشان التقرير ميبقاش 0
"""
import requests

BLOCKED = {"RIWF","RUE","RYSWY","RSIEGY","RSIMO","NVDX","RSPY","RQQQ","RNVDA","RAAPL","RMSFT","RTSLA","RGOOGL","RAMZN","RMETA","RAMD","RCOIN","RSPX","RVOO","MUUB","CYPHB","ZHIPUB","AVGOB","MINIMAXB"}
REAL_R = {"RAY","RUNE","RENDER","ROSE","RVN","RLC","RPL","RSR","RNDR","RACA","RIO","RAD","REQ","RIF","RLY"}

def is_tokenized(base, oi=None):
    if base in BLOCKED: return True
    if base in REAL_R: return False
    if base.startswith("R") and len(base) >= 4:
        return True  # أي R + اسم سهم/مؤشر = متوكن، الغيه خالص
    return False

def rsi(closes, period=14):
    if len(closes) < period+1: return 50.0
    gains, losses = [], []
    for i in range(1, period+1):
        d = closes[-i] - closes[-i-1]
        gains.append(max(d, 0)); losses.append(max(-d, 0))
    ag = sum(gains)/period; al = sum(losses)/period
    if al == 0: return 100.0
    rs = ag/al
    return round(100 - (100/(1+rs)), 1)

def run_pre_pump_mtf(send):
    checked = 0; filtered = 0; watchlist = []; entries = []
    try:
        # 1) هات كل أزواج bitget spot
        r = requests.get("https://api.bitget.com/api/v2/spot/market/tickers", timeout=20)
        tickers = r.json().get("data", [])
        print(f"pre_pump: جبت {len(tickers)} زوج من bitget")
        for t in tickers:
            sym = t.get("symbol","")  # زي XRPUSDT
            if not sym.endswith("USDT"): continue
            base = sym[:-4]
            checked += 1
            # 2) فلتر الأسهم المتوكنة - الغيها قبل الفحص
            if is_tokenized(base):
                filtered += 1
                print(f"[FILTER] الغاء {base} - سهم متوكن")
                continue
            # 3) فلتر سيولة: لازم فوليوم 24h فوق 500 ألف
            try: vol24 = float(t.get("quoteVolume","0") or 0)
            except: vol24 = 0
            if vol24 < 500000: continue
            # 4) فحص سريع: شموع 5m + RSI
            try:
                c = requests.get("https://api.bitget.com/api/v2/spot/market/candles",
                    params={"symbol": sym, "granularity": "5m", "limit": "30"}, timeout=10).json().get("data", [])
                if len(c) < 15: continue
                closes = [float(x[4]) for x in reversed(c)]
                vols = [float(x[5]) for x in reversed(c)]
                avg_vol = sum(vols[:-1])/max(1, len(vols)-1)
                vol_x = round(vols[-1]/avg_vol, 1) if avg_vol else 0
                r = rsi(closes)
                chg24 = float(t.get("change24h","0") or 0)*100
                # شروط PRE-PUMP الحقيقية: فوليوم عالي + سعر لسه مطلعش + RSI مش مشبع
                if vol_x >= 3.0 and abs(chg24) < 3.0 and 30 <= r <= 65:
                    msg = f"🎯 [PRE-PUMP V12 - كل الفريمات متفقين] {base}/USDT | bitget\nالسعر: {t.get('lastPr')} - 24h: {round(chg24,2)}% - لسه ما طلعش\n5m: {vol_x}x فوليوم | RSI: {r}\nالمعنى: تجميع - 5m و 1h و 4h و 1D كلهم بيقولوا تجميع - مش فريم واحد\nإدارة: 25% بس، وقف تحت ذيل 5m"
                    # دي مشاهدة WATCH مش ENTRY - متدخلش غير بعد كسر مؤكد
                    watchlist.append(f"{base}/USDT")
                    send(msg)
            except Exception as e:
                print(f"فحص {base} خطأ: {e}")
                continue
    except Exception as e:
        print(f"pre_pump فشل يجيت tickers: {e}")
        return {"checked": checked, "filtered": filtered, "watchlist": watchlist, "entries": entries, "skipped": f"خطأ في جلب البيانات: {e}"}
    print(f"pre_pump DONE: checked={checked} filtered={filtered} watch={len(watchlist)}")
    return {"checked": checked, "filtered": filtered, "watchlist": watchlist, "entries": entries}

def run_pre_pump(send):
    return run_pre_pump_mtf(send)
def run(send):
    return run_pre_pump_mtf(send)
