"""catalyst_detector.py - بنفس الاسم
بيمسح فعلا و بيرجع أرقام - مش True
"""
import requests
BLOCKED = {"RIWF","RUE","RYSWY","RSIEGY","RSIMO","NVDX","RSPY","RQQQ","RNVDA","RAAPL","RMSFT","RTSLA","RGOOGL","RAMZN","RMETA","RAMD","RCOIN","RSPX","RVOO"}
REAL_R = {"RAY","RUNE","RENDER","ROSE","RVN","RLC","RPL","RSR","RNDR"}
def is_tokenized(base):
    if base in BLOCKED: return True
    if base in REAL_R: return False
    if base.startswith("R") and len(base) >= 4: return True
    return False
def run_catalyst(send):
    checked=0; filtered=0; watchlist=[]
    try:
        r = requests.get("https://api.bitget.com/api/v2/spot/market/tickers", timeout=20)
        tickers = r.json().get("data", [])
        for t in tickers:
            sym=t.get("symbol","")
            if not sym.endswith("USDT"): continue
            base=sym[:-4]; checked+=1
            if is_tokenized(base):
                filtered+=1; continue
            # catalyst: فوليوم عالي جدا + سعر ثابت
            try: vol=float(t.get("quoteVolume","0") or 0)
            except: vol=0
            if vol > 20000000:
                chg=float(t.get("change24h","0") or 0)*100
                if abs(chg) < 2.0:
                    watchlist.append(f"{base}/USDT")
    except Exception as e:
        return {"checked": checked, "filtered": filtered, "watchlist": watchlist, "entries": [], "skipped": str(e)}
    print(f"catalyst DONE: checked={checked} filtered={filtered} watch={len(watchlist)}")
    return {"checked": checked, "filtered": filtered, "watchlist": watchlist, "entries": []}
def run(send):
    return run_catalyst(send)
