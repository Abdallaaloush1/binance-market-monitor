"""early_trend.py - بنفس الاسم - فلتر مظبوط"""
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
def run_early_trend(send):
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
                c=requests.get("https://api.bitget.com/api/v2/spot/market/candles", params={"symbol":sym,"granularity":"1h","limit":"30"}, timeout=8).json().get("data", [])
                if len(c)<20: continue
                closes=[float(x[4]) for x in reversed(c)]
                r=rsi(closes)
                chg20=(closes[-1]-closes[-10])/closes[-10]*100 if closes[-10]!=0 else 0
                pull=(max(closes[-10:])-closes[-1])/max(closes[-10:])*100 if max(closes[-10:])!=0 else 0
                chg24=float(t.get("change24h","0") or 0)*100
                # POWER: 24h 15% يعني طلع خلاص - مينفعش WATCH - استبعده
                if chg24>10: continue
                if chg20>2 and 1<=pull<=6 and 55<=r<=68:
                    watchlist.append(f"{base}/USDT")
                    send(f"📈 [EARLY TREND - WATCH] {base}/USDT | bitget\nالسعر: {t.get('lastPr')} - 24h: {round(chg24,2)}% - ترييحة: {round(pull,2)}% - RSI: {r}\nالمعنى: ترند صاعد + ترييحة، مستني كسر - مش دخول دلوقتي\nإدارة: 25% بس بعد الكسر المؤكد")
                elif chg20>4 and pull<1 and 55<=r<=65:
                    entries.append(f"{base}/USDT")
                    send(f"✅ [EARLY TREND - ENTRY] {base}/USDT | bitget\nالسعر: {t.get('lastPr')} - RSI: {r} - كسر مؤكد\nإدارة: 25% / 50% / 25%")
            except: continue
    except Exception as e:
        return {"checked":checked,"filtered":filtered,"watchlist":watchlist,"entries":entries,"skipped":str(e)}
    print(f"early_trend DONE checked={checked} filtered={filtered} watch={len(watchlist)} entries={len(entries)}")
    return {"checked":checked,"filtered":filtered,"watchlist":watchlist,"entries":entries}
def run(send): return run_early_trend(send)
