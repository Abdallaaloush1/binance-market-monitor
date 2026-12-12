# early_trend.py - بنفس الاسم
# الشكل المطلوب: LIT - تقييم 10/10 + دخول + وقف قفلة ساعة + 3 اهداف + تفاصيل بالنقط + ادارة 50%
# فلتر: R* اسهم متوكنة + توكنات رافعة 3L/3S/5L/5S/UP/DOWN
# منصات: bitget + mexc + kucoin + gate + bybit + okx
import requests, re
REAL_R={'RAY','RUNE','RENDER','ROSE','RVN','RLC','RPL','RSR','RNDR','RACA','REQ','RIF','RLY','RAD'}
def is_tokenized(b):
    b=b.upper().strip()
    if b in REAL_R: return False
    if b.startswith('R') and len(b)>=3: return True
    return False
def is_leveraged(b):
    b=b.upper()
    if re.search(r'(3L|3S|5L|5S|2L|2S|4L|4S)$', b): return True
    if b.endswith('UP') or b.endswith('DOWN'): return True
    if 'BULL' in b or 'BEAR' in b: return True
    return False
def is_bad(b): return is_tokenized(b) or is_leveraged(b)
def rsi(c,p=14):
    g=[];l=[]
    for i in range(1,p+1):
        d=c[-i]-c[-i-1]; g.append(max(d,0)); l.append(max(-d,0))
    ag=sum(g)/p; al=sum(l)/p
    return 100.0 if al==0 else round(100-(100/(1+ag/al)),1)
def ema(c,p):
    e=c[0]
    k=2/(p+1)
    for x in c[1:]: e=x*k+e*(1-k)
    return e
def fetch_tickers():
    uni={}
    def add(b,ex,pr,ch,vo):
        b=b.upper()
        if b not in uni: uni[b]={'exchanges':[],'price':pr,'chg24':ch,'vol':0}
        if ex not in uni[b]['exchanges']: uni[b]['exchanges'].append(ex)
        if vo>uni[b]['vol']: uni[b]['vol']=vo; uni[b]['price']=pr; uni[b]['chg24']=ch
    try:
        d=requests.get('https://api.bitget.com/api/v2/spot/market/tickers',timeout=15).json().get('data',[])
        for t in d:
            s=t.get('symbol','')
            if s.endswith('USDT'): add(s[:-4],'bitget',float(t.get('lastPr') or 0),float(t.get('change24h') or 0)*100,float(t.get('quoteVolume') or 0))
    except: pass
    try:
        d=requests.get('https://api.mexc.com/api/v3/ticker/24hr',timeout=15).json()
        if isinstance(d,list):
            for t in d:
                s=t.get('symbol','')
                if s.endswith('USDT'): add(s[:-4],'mexc',float(t.get('lastPrice') or 0),float(t.get('priceChangePercent') or 0),float(t.get('quoteVolume') or 0))
    except: pass
    try:
        d=requests.get('https://api.kucoin.com/api/v1/market/allTickers',timeout=15).json().get('data',{}).get('ticker',[])
        for t in d:
            s=t.get('symbol','')
            if s.endswith('-USDT'): add(s[:-5],'kucoin',float(t.get('last') or 0),float(t.get('changeRate') or 0)*100,float(t.get('volValue') or 0))
    except: pass
    try:
        d=requests.get('https://api.gateio.ws/api/v4/spot/tickers',timeout=15).json()
        if isinstance(d,list):
            for t in d:
                s=t.get('currency_pair','')
                if s.endswith('_USDT'): add(s[:-5],'gate',float(t.get('last') or 0),float(t.get('change_percentage') or 0),float(t.get('quote_volume') or 0))
    except: pass
    try:
        d=requests.get('https://api.bybit.com/v5/market/tickers',params={'category':'spot'},timeout=15).json().get('result',{}).get('list',[])
        for t in d:
            s=t.get('symbol','')
            if s.endswith('USDT'): add(s[:-4],'bybit',float(t.get('lastPrice') or 0),float(t.get('price24hPcnt') or 0)*100,float(t.get('turnover24h') or 0))
    except: pass
    try:
        d=requests.get('https://www.okx.com/api/v5/market/tickers',params={'instType':'SPOT'},timeout=15).json().get('data',[])
        for t in d:
            s=t.get('instId','')
            if s.endswith('-USDT'): add(s[:-5],'okx',float(t.get('last') or 0),float(t.get('chg24') or 0)*100,float(t.get('volCcy24h') or 0))
    except: pass
    return uni
def fetch_candles(base, exs):
    for ex in exs:
        try:
            if ex=='bitget':
                d=requests.get('https://api.bitget.com/api/v2/spot/market/candles',params={'symbol':base+'USDT','granularity':'1h','limit':'50'},timeout=8).json().get('data',[])
                if len(d)>=30: return [[float(x[1]),float(x[2]),float(x[3]),float(x[4]),float(x[5])] for x in reversed(d)]
            elif ex=='mexc':
                d=requests.get('https://api.mexc.com/api/v3/klines',params={'symbol':base+'USDT','interval':'60m','limit':'50'},timeout=8).json()
                if isinstance(d,list) and len(d)>=30: return [[float(x[1]),float(x[2]),float(x[3]),float(x[4]),float(x[5])] for x in d]
            elif ex=='kucoin':
                d=requests.get('https://api.kucoin.com/api/v1/market/candles',params={'symbol':base+'-USDT','type':'1hour'},timeout=8).json().get('data',[])
                if len(d)>=30: return [[float(x[1]),float(x[2]),float(x[3]),float(x[4]),float(x[5])] for x in reversed(d)]
            elif ex=='gate':
                d=requests.get('https://api.gateio.ws/api/v4/spot/candlesticks',params={'currency_pair':base+'_USDT','interval':'1h','limit':'50'},timeout=8).json()
                if isinstance(d,list) and len(d)>=30: return [[float(x[1]),float(x[2]),float(x[3]),float(x[4]),float(x[5])] for x in d]
            elif ex=='bybit':
                d=requests.get('https://api.bybit.com/v5/market/kline',params={'category':'spot','symbol':base+'USDT','interval':'60','limit':'50'},timeout=8).json().get('result',{}).get('list',[])
                if len(d)>=30: return [[float(x[1]),float(x[2]),float(x[3]),float(x[4]),float(x[5])] for x in reversed(d)]
            elif ex=='okx':
                d=requests.get('https://www.okx.com/api/v5/market/candles',params={'instId':base+'-USDT','bar':'1H','limit':'50'},timeout=8).json().get('data',[])
                if len(d)>=30: return [[float(x[1]),float(x[2]),float(x[3]),float(x[4]),float(x[5])] for x in reversed(d)]
        except: continue
    return []
def run_early_trend(send):
    uni=fetch_tickers(); checked=0; filtered=0; watch=[]; entries=[]; per={}
    for base,info in sorted(uni.items(), key=lambda x: -x[1]["vol"]):
        checked+=1
        for ex in info["exchanges"]: per[ex]=per.get(ex,0)+1
        if is_bad(base): filtered+=1; continue
        if info["vol"]<500000: continue
        if info["chg24"]>10: continue
        cs=fetch_candles(base, info["exchanges"])
        if len(cs)<30: continue
        closes=[c[3] for c in cs]; price=closes[-1]; r=rsi(closes); e50=ema(closes,50)
        high10=max(c[1] for c in cs[-10:]); low20=min(c[2] for c in cs[-20:]); support=low20
        z_low=round(support*0.99,6); z_high=round(high10,6)
        last=cs[-1]; o,h,l,cl,v=last; rng=(h-l) or 1; lower_wick=min(o,cl)-l; body=abs(cl-o)
        avg_vol=sum(c[4] for c in cs[-11:-1])/10 if len(cs)>=11 else v
        score=0; details=[]
        if z_low<=price<=z_high: score+=2; details.append(f"ترييحة جوه منطقة WATCH {price} في [{z_low}-{z_high}] +2")
        elif abs(price-support)/support<=0.02: score+=2; details.append(f"عند الدعم {round(support,6)} +2")
        else: details.append("ترييحة بره منطقة WATCH +0")
        if abs(price-support)/support<=0.02: score+=2; details.append(f"عند الدعم {round(support,6)} +2")
        else: details.append("بعيد عن الدعم +0")
        if lower_wick/rng>0.3 and cl>o: score+=2; details.append("شمعة رفض +2")
        else: details.append("مفيش شمعة رفض واضحة +0")
        if 50<=r<=60: score+=1; details.append(f"RSI برد {r} +1")
        else: details.append(f"RSI {r} +0")
        if v<avg_vol: score+=1; details.append("فوليوم هادي في الترييحة +1")
        else: details.append("فوليوم عالي في الترييحة +0")
        if price>e50: score+=1; details.append("فوق EMA50 +1")
        else: details.append("تحت EMA50 +0")
        if info["chg24"]<5: score+=1; details.append("فاندينج مقبول +1")
        else: details.append("24h سخن +0")
        exl="+".join(info["exchanges"][:3])
        if score>=8:
            entry=price; risk=entry-support; stop=round(support*0.98,6)
            t1=round(entry+risk*1.5,6); t2=round(entry+risk*3,6); t3=round(entry+risk*5,6)
            entries.append(base+"/USDT")
            msg=f'🟢 [EARLY TREND - ENTRY] {base}/USDT | {exl}\nالتقييم: {score}/10 | استراتيجية: Early Trend\nدخول: {entry}\nوقف: قفلة ساعة تحت {stop}\nهدف 1: {t1} | هدف 2: {t2} | هدف 3: {t3}\nالتفاصيل: '+', '.join(details)+'\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول'
            send(msg)
        elif score>=6:
            watch.append(base+"/USDT")
            send(f'📈 [EARLY TREND - WATCH] {base}/USDT | {exl}\nالتقييم: {score}/10 | السعر: {price} - منطقة WATCH: [{z_low}-{z_high}] - RSI: {r}\nالمعنى: ترييحة، مستني كسر - مش دخول دلوقتي')
    print(f'DONE checked={checked} filtered={filtered} watch={len(watch)} entries={len(entries)} per={per}')
    return {'checked':checked,'filtered':filtered,'watchlist':watch,'entries':entries,'per_exchange':per}
def run(send): return run_early_trend(send)
