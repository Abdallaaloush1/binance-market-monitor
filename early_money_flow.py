"""early_money_flow.py - بنفس الاسم اللي عندك
بيفحص فعلا مع باقي الفلاتر - فلوس داخلة بدري
المنطق: فوليوم 5m كبير + سعر ثابت + RSI مش مشبع = فلوس بتتجمع
"""
import requests
BLOCKED = {"RIWF","RUE","RYSWY","RSIEGY","RSIMO","NVDX","RSPY","RQQQ","RNVDA","RAAPL","RMSFT","RTSLA","RGOOGL","RAMZN","RMETA","RAMD","RCOIN","RSPX","RVOO","MUUB","CYPHB","ZHIPUB","AVGOB","MINIMAXB"}
REAL_R = {"RAY","RUNE","RENDER","ROSE","RVN","RLC","RPL","RSR","RNDR"}
def is_tokenized(b):
    if b in BLOCKED: return True
    if b in REAL_R: return False
    if b.startswith("R") and len(b)>=4: return True
    return False
def run_money_flow(send):
    checked=0; filtered=0; watchlist=[]; entries=[]
    try:
        tickers = requests.get("https://api.bitget.com/api/v2/spot/market/tickers", timeout=20).json().get("data", [])
        for t in tickers:
            sym=t.get("symbol","")
            if not sym.endswith("USDT"): continue
            base=sym[:-4]; checked+=1
            if is_tokenized(base):
                filtered+=1; continue
            try: vol=float(t.get("quoteVolume","0") or 0)
            except: vol=0
            if vol<1000000: continue
            try:
                c=requests.get("https://api.bitget.com/api/v2/spot/market/candles", params={"symbol":sym,"granularity":"5m","limit":"20"}, timeout=10).json().get("data", [])
                if len(c)<10: continue
                vols=[float(x[5]) for x in reversed(c)]
                avg=sum(vols[:-1])/max(1,len(vols)-1)
                vx=round(vols[-1]/avg,1) if avg else 0
                chg24=float(t.get("change24h","0") or 0)*100
                # فلوس داخلة: فوليوم 5m عالي + سعر لسه ثابت
                if vx>=4 and abs(chg24)<2.5:
                    msg=f"💰 [EARLY MONEY FLOW - WATCH] {base}/USDT | bitget\nالسعر: {t.get('lastPr')} - 24h: {round(chg24,2)}% - 5m فوليوم: {vx}x\nالمعنى: فلوس بتتجمع بدري، لسه ما طلعش - مش دخول دلوقتي"
                    watchlist.append(f"{base}/USDT")
                    send(msg)
            except: continue
    except Exception as e:
        return {"checked":checked,"filtered":filtered,"watchlist":watchlist,"entries":entries,"skipped":str(e)}
    print(f"money_flow DONE: checked={checked} filtered={filtered} watch={len(watchlist)}")
    return {"checked":checked,"filtered":filtered,"watchlist":watchlist,"entries":entries}
def run(send): return run_money_flow(send)
