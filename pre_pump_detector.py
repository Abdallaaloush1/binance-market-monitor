"""pre_pump_detector.py - بنفس الاسم - فلتر مظبوط"""
import requests

# الفلتر الصح - قايمة صريحة بس، مش أي R*
TOKENIZED_EXPLICIT = {"RIWF","RUE","RYSWY","RSIEGY","RSIMO","NVDX","RSPY","RQQQ","RNVDA","RAAPL","RMSFT","RTSLA","RGOOGL","RAMZN","RMETA","RAMD","RCOIN","RSPX","RVOO","RBEAR","RBULL"}
# أسهم أمريكية معروفة لو جت بعد R
US_STOCKS = {"AAPL","NVDA","MSFT","TSLA","GOOGL","AMZN","META","AMD","COIN","SPY","QQQ","VOO","IWF","UE","YSWY","SIEGY","SIMO","NFLX","AVGO","PLTR","HOOD"}
STABLES = {"USDC","USDT","DAI","USDE","TUSD","FDUSD","USDP","PYUSD","USDG","USD1"}
REAL_R_KEEP = {"RAY","RUNE","RENDER","ROSE","RVN","RLC","RPL","RSR","RNDR","RACA","RIO","RAD","REQ","RIF","RLY","RKD","RCC","RBE","RMP","RATS","RAT","RDNT","RBN"}

def is_tokenized(base):
    base=base.upper().strip()
    if base in TOKENIZED_EXPLICIT: return True
    if base in STABLES: return True  # عملة مستقرة مش صفقة
    if base in REAL_R_KEEP: return False
    # R + سهم أمريكي معروف بس - زي RAAPL = R + AAPL
    if base.startswith("R") and len(base)>=4:
        rest = base[1:]
        if rest in US_STOCKS: return True
        # R + سهم من القايمة الصريحة
        if rest in {"SPY","QQQ","NVDA","AAPL","MSFT"}: return True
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

def run_pre_pump_mtf(send):
    checked=0; filtered=0; watchlist=[]; entries=[]
    try:
        tickers = requests.get("https://api.bitget.com/api/v2/spot/market/tickers", timeout=20).json().get("data", [])
        seen=set()
        for t in tickers:
            sym=t.get("symbol","")
            if not sym.endswith("USDT"): continue
            base=sym[:-4]
            if base in seen: continue
            seen.add(base); checked+=1
            if is_tokenized(base):
                filtered+=1; continue
            try: vol=float(t.get("quoteVolume","0") or 0)
            except: vol=0
            if vol<500000: continue
            try:
                c=requests.get("https://api.bitget.com/api/v2/spot/market/candles", params={"symbol":sym,"granularity":"5m","limit":"30"}, timeout=8).json().get("data", [])
                if len(c)<15: continue
                closes=[float(x[4]) for x in reversed(c)]
                vols=[float(x[5]) for x in reversed(c)]
                avg=sum(vols[:-1])/max(1,len(vols)-1)
                vx=round(vols[-1]/avg,1) if avg else 0
                r=rsi(closes)
                chg=float(t.get("change24h","0") or 0)*100
                if vx>=3.0 and abs(chg)<3.0 and 30<=r<=65:
                    watchlist.append(f"{base}/USDT")
                    send(f"🎯 [PRE-PUMP - WATCH] {base}/USDT | bitget\nالسعر: {t.get('lastPr')} - 24h: {round(chg,2)}% - 5m فوليوم: {vx}x - RSI: {r}\nمشاهدة مش دخول - مستني كسر مؤكد")
            except: continue
    except Exception as e:
        return {"checked":checked,"filtered":filtered,"watchlist":watchlist,"entries":entries,"skipped":str(e)}
    print(f"pre_pump DONE checked={checked} filtered={filtered} watch={len(watchlist)}")
    return {"checked":checked,"filtered":filtered,"watchlist":watchlist,"entries":entries}
def run_pre_pump(send): return run_pre_pump_mtf(send)
def run(send): return run_pre_pump_mtf(send)
