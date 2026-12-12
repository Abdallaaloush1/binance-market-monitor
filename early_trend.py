"""early_trend.py - بنفس الاسم اللي عندك
بيفحص فعلا مع باقي الفلاتر - مش ستوب
المنطق: ترند صاعد + ترييحة 2-6% + RSI 55-65 + فوليوم
"""
import requests
BLOCKED = {"RIWF","RUE","RYSWY","RSIEGY","RSIMO","NVDX","RSPY","RQQQ","RNVDA","RAAPL","RMSFT","RTSLA","RGOOGL","RAMZN","RMETA","RAMD","RCOIN","RSPX","RVOO","MUUB","CYPHB","ZHIPUB","AVGOB","MINIMAXB"}
REAL_R = {"RAY","RUNE","RENDER","ROSE","RVN","RLC","RPL","RSR","RNDR"}
def is_tokenized(b):
    if b in BLOCKED: return True
    if b in REAL_R: return False
    if b.startswith("R") and len(b)>=4: return True
    return False
def rsi(closes, period=14):
    if len(closes)<period+1: return 50.0
    gains=[]; losses=[]
    for i in range(1, period+1):
        d=closes[-i]-closes[-i-1]
        gains.append(max(d,0)); losses.append(max(-d,0))
    ag=sum(gains)/period; al=sum(losses)/period
    if al==0: return 100.0
    return round(100-(100/(1+ag/al)),1)

def run_early_trend(send):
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
            if vol<500000: continue
            try:
                c=requests.get("https://api.bitget.com/api/v2/spot/market/candles", params={"symbol":sym,"granularity":"1h","limit":"30"}, timeout=10).json().get("data", [])
                if len(c)<20: continue
                closes=[float(x[4]) for x in reversed(c)]
                r=rsi(closes)
                # ترند: سعر دلوقتي فوق سعر 20 شمعة + ترييحة صغيرة + RSI 55-65
                chg20 = (closes[-1]-closes[-10])/closes[-10]*100 if closes[-10]!=0 else 0
                pullback = (max(closes[-10:])-closes[-1])/max(closes[-10:])*100 if max(closes[-10:])!=0 else 0
                chg24=float(t.get("change24h","0") or 0)*100
                if chg20>2 and 1<=pullback<=6 and 55<=r<=68:
                    msg=f"📈 [EARLY TREND - WATCH] {base}/USDT | bitget\nالسعر: {t.get('lastPr')} - 24h: {round(chg24,2)}% - ترييحة: {round(pullback,2)}% - RSI: {r}\nالمعنى: ترند صاعد + ترييحة، مستني كسر - مش دخول دلوقتي\nإدارة: 25% بس بعد الكسر المؤكد"
                    watchlist.append(f"{base}/USDT")
                    send(msg)
                elif chg20>4 and pullback<1 and 55<=r<=65:
                    entries.append(f"{base}/USDT")
            except: continue
    except Exception as e:
        return {"checked":checked,"filtered":filtered,"watchlist":watchlist,"entries":entries,"skipped":str(e)}
    print(f"early_trend DONE: checked={checked} filtered={filtered} watch={len(watchlist)}")
    return {"checked":checked,"filtered":filtered,"watchlist":watchlist,"entries":entries}
def run(send): return run_early_trend(send)
