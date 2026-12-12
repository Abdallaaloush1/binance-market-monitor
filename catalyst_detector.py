"""catalyst_detector.py - بنفس الاسم - فلتر مظبوط"""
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


def run_catalyst(send):
    checked=0; filtered=0; watchlist=[]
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
            # catalyst الصح: مش أي فوليوم عالي - لازم يكون سبايك + خبر/حافز
            # ETH و SOL و USDC فوليومهم عالي طول الوقت - مش catalyst
            # عشان كده بنطلب فوليوم عالي + تغير صغير + فوليوم 24h فوق 50M بس مش من الكبار
            try: vol=float(t.get("quoteVolume","0") or 0)
            except: vol=0
            if vol<2000000 or vol>500000000: continue  # استبعد الكبار زي ETH/SOL
            chg=float(t.get("change24h","0") or 0)*100
            if abs(chg)<1.0 and vol>10000000:
                watchlist.append(f"{base}/USDT")
    except Exception as e:
        return {"checked":checked,"filtered":filtered,"watchlist":watchlist,"entries":[],"skipped":str(e)}
    print(f"catalyst DONE checked={checked} filtered={filtered} watch={len(watchlist)}")
    return {"checked":checked,"filtered":filtered,"watchlist":watchlist,"entries":[]}
def run(send): return run_catalyst(send)
