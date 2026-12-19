
"""early_money_flow.py - نفس الاسم ونفس الدوال
إصلاح EDEN: التجميع الهادي بعد انهيار (Post-Crash Base)
القديم كان مستني فوليوم 5m ينفجر 4x والسعر ثابت، فالتجميع التدريجي عمره ما يعدي.
الجديد بيفحص 1h: انهيار سابق + قاعدة هادية + قيعان أعلى + EMA7>EMA25
حتى لو لسه تحت EMA99، وفوليوم بيزيد على الهادي.
WATCH وهي في القاعدة، ENTRY بس بكسر سقف القاعدة بإغلاق ساعة.
"""
import requests
BLOCKED = {"RIWF","RUE","RYSWY","RSIEGY","RSIMO","NVDX","RSPY","RQQQ","RNVDA","RAAPL","RMSFT","RTSLA","RGOOGL","RAMZN","RMETA","RAMD","RCOIN","RSPX","RVOO","MUUB","CYPHB","ZHIPUB","AVGOB","MINIMAXB"}
REAL_R = {"RAY","RUNE","RENDER","ROSE","RVN","RLC","RPL","RSR","RNDR"}
def is_tokenized(b):
    if b in BLOCKED: return True
    if b in REAL_R: return False
    if b.startswith("R") and len(b)>=4: return True
    return False

def _ema(vals, n):
    k=2/(n+1); e=vals[0]
    for v in vals[1:]: e=v*k+e*(1-k)
    return e

def _rsi(closes, n=14):
    if len(closes)<=n: return 50.0
    g=sum(max(closes[i]-closes[i-1],0) for i in range(-n,0))
    lo=sum(max(closes[i-1]-closes[i],0) for i in range(-n,0))
    if lo==0: return 100.0
    return 100-100/(1+(g/n)/(lo/n))

def evaluate_money_flow(candles):
    """candles 1h مغلقة قديم->جديد. بيرجع dict أو None."""
    if len(candles) < 96: return None
    h=[c[2] for c in candles]; l=[c[3] for c in candles]
    cl=[c[4] for c in candles]; v=[c[5] for c in candles]
    price=cl[-1]
    if price<=0: return None
    # 1) كان فيه انهيار قبل القاعدة؟ أعلى 4 أيام مقابل أقل قاع
    peak=max(h[-96:]); trough=min(l[-96:])
    crash=(1-trough/peak)*100 if peak else 0
    if crash < 35: return None
    # القاع لازم يكون عدى عليه وقت، مش لسه بينهار دلوقتي
    trough_idx = len(l)-96 + l[-96:].index(trough)
    if len(cl)-1-trough_idx < 18: return None
    # 2) قاعدة آخر 24 ساعة: نطاق مش واسع أوي، والسعر رجع فوق القاع
    base_h=max(h[-24:]); base_l=min(l[-24:])
    base_range=(base_h/base_l-1)*100 if base_l else 99
    if base_range > 38: return None
    if price < trough*1.08: return None          # لسه لازق في القاع
    if price > trough*1.85: return None          # طلع خلاص، فاتت
    # 3) قيعان أعلى: قاع آخر 12 ساعة أعلى من قاع اللي قبلها
    if min(l[-12:]) < min(l[-24:-12]) * 0.99: return None
    # 4) EMA7 فوق EMA25 (حتى لو تحت EMA99، ده مقصود)
    ema7=_ema(cl[-40:],7); ema25=_ema(cl[-60:],25)
    if ema7 <= ema25: return None
    # 5) RSI طالع من تحت ومش مشبع
    rsi=_rsi(cl); rsi_old=_rsi(cl[:-12])
    if not (42 <= rsi <= 75) or rsi < rsi_old - 2: return None
    # 6) فوليوم بيزيد على الهادي: آخر 6 ساعات مقابل اللي قبلهم
    recent=sum(v[-6:])/6; prior=sum(v[-24:-6])/18
    vx=recent/prior if prior else 0
    if vx < 1.15: return None
    # 7) مش شمعة انفجار واحدة: آخر ساعة مش طالعة أكتر من 9%
    if cl[-2] and (price/cl[-2]-1)*100 > 12: return None
    score=7
    if crash>=50: score+=1
    if vx>=1.6: score+=1
    if min(l[-12:]) > min(l[-24:-12])*1.03: score+=1
    score=min(score,9)
    # ENTRY: إغلاق فوق سقف القاعدة اللي قبل آخر 3 ساعات + فوليوم
    prior_base_h=max(h[-27:-3])
    if price > prior_base_h*1.005 and vx>=1.4:
        stop=min(l[-6:])*0.997
        return {"action":"ENTRY","score":score,"price":price,"stop":stop,
                "t1":price*1.05,"t2":price*1.10,"t3":price*1.17,
                "crash":round(crash,1),"vx":round(vx,2),"rsi":round(rsi,1),
                "base_l":base_l,"base_h":prior_base_h,
                "reason":f"تجميع بعد انهيار {crash:.0f}% + كسر سقف القاعدة {prior_base_h:.6g} بإغلاق + فوليوم {vx:.1f}x على الهادي"}
    return {"action":"WATCH","score":score,"price":price,
            "crash":round(crash,1),"vx":round(vx,2),"rsi":round(rsi,1),
            "base_l":base_l,"base_h":base_h,
            "reason":f"تجميع هادي بعد انهيار {crash:.0f}%، قيعان أعلى وEMA7 فوق EMA25، مستني كسر {base_h:.6g}"}

def _candles(sym):
    r=requests.get("https://api.bitget.com/api/v2/spot/market/candles",
                   params={"symbol":sym,"granularity":"1h","limit":"120"},timeout=10)
    out=[]
    for x in (r.json().get("data",[]) or []):
        try: out.append([int(x[0]),float(x[1]),float(x[2]),float(x[3]),float(x[4]),float(x[5])])
        except Exception: pass
    out.sort(key=lambda z:z[0])
    return out[:-1]

def run_money_flow(send):
    checked=0; filtered=0; watchlist=[]; entries=[]; found=[]
    try:
        tickers=requests.get("https://api.bitget.com/api/v2/spot/market/tickers",timeout=20).json().get("data",[])
        cands=[]
        for t in tickers:
            sym=t.get("symbol","")
            if not sym.endswith("USDT"): continue
            base=sym[:-4]; checked+=1
            if is_tokenized(base): filtered+=1; continue
            try: vol=float(t.get("quoteVolume","0") or 0)
            except Exception: vol=0
            if vol>=1000000: cands.append((vol,sym,base))
        for vol,sym,base in sorted(cands,reverse=True)[:150]:
            try: sig=evaluate_money_flow(_candles(sym))
            except Exception: continue
            if sig: found.append((sig["score"],base,sig))
        for score,base,s in sorted(found,reverse=True)[:3]:
            if s["action"]=="ENTRY":
                entries.append(f"{base}/USDT")
                msg=(f"💰 [MONEY FLOW - ENTRY] {base}/USDT | bitget\n"
                     f"التقييم: {s['score']}/10 | استراتيجية: Early Money Flow - تجميع بعد انهيار\n"
                     f"دخول: {s['price']:.6g}\nوقف: قفلة ساعة تحت {s['stop']:.6g}\n"
                     f"هدف 1: {s['t1']:.6g} | هدف 2: {s['t2']:.6g} | هدف 3: {s['t3']:.6g}\n"
                     f"التفاصيل: {s['reason']} + RSI {s['rsi']}\n"
                     f"إدارة: بيع 25% عند هدف 1 وانقل الوقف على الدخول | بيع 50% عند هدف 2 | بيع 25% عند هدف 3")
            else:
                watchlist.append(f"{base}/USDT")
                msg=(f"👀 [MONEY FLOW - WATCH] {base}/USDT | bitget\n"
                     f"التقييم: {s['score']}/10 | السعر: {s['price']:.6g} - منطقة التجميع [{s['base_l']:.6g}-{s['base_h']:.6g}] - RSI {s['rsi']}\n"
                     f"المعنى: {s['reason']} - مش دخول دلوقتي")
            send(msg)
    except Exception as e:
        return {"checked":checked,"filtered":filtered,"watchlist":watchlist,"entries":entries,"skipped":str(e)}
    print(f"money_flow DONE: checked={checked} filtered={filtered} watch={len(watchlist)} entry={len(entries)}")
    return {"checked":checked,"filtered":filtered,"watchlist":watchlist,"entries":entries}
def run(send): return run_money_flow(send)
