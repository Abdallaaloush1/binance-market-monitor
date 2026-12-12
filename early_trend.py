import requests, re
REAL_R={'RAY','RUNE','RENDER','ROSE','RVN','RLC','RPL','RSR'}
STABLES={'USDT','USDC','USDE','DAI','FDUSD','TUSD','USDP','PYUSD','USDG','USD1','USD0','USDD','USDB','EURC','EURS','USDC.E','WBTC','STETH'}
STOCKS={'NVDA','GOOGL','GOOG','AAPL','MSFT','AMZN','META','TSLA','AMD','QQQ','SPY','SNDK','MSTR','COIN','HOOD','NFLX','AVGO','CRM','ORCL','INTC','MU','ARM','PLTR','APP','RDDT','SHOP','ABNB','UBER','LYFT','DASH','SNAP','PINS','SQ','PYPL','V','MA','JPM','BAC','XOM','CVX','UNH','JNJ','WMT','COST','HD','PG','KO','PEP','MCD','SBUX','NKE','DIS','ADBE','CRM','NOW','INTU','TXN','QCOM','AMAT','LRCX','KLAC','MRVL','SMCI','DELL','HPQ','SONY','BABA','TCEHY','ASML','TSM','NVO','LLY','UNH'}
def is_bad(b):
    b=b.upper().strip()
    if b in STABLES: return True
    if b in REAL_R: return False
    if b.startswith('R') and len(b)>=2: return True
    if re.search(r'(3L|3S|5L|5S|2L|2S|4L|4S)$',b): return True
    if b.endswith('UP') or b.endswith('DOWN'): return True
    if 'BULL' in b or 'BEAR' in b: return True
    if b in STOCKS: return True
    for s in STOCKS:
        if b==s+'X' or b==s+'ON' or b=='X'+s or b==s+'X2' or b==s+'ONX': return True
    if b.endswith('X') and len(b)>=4 and b[:-1] in STOCKS: return True
    if b.endswith('ON') and len(b)>=4 and b[:-2] in STOCKS: return True
    return False
def fmt(p):
    try: p=float(p)
    except: return str(p)
    if p>=100: return f"{p:.2f}"
    if p>=1: return f"{p:.4f}"
    if p>=0.01: return f"{p:.6f}"
    if p>=0.0001: return f"{p:.8f}"
    return f"{p:.10f}".rstrip('0').rstrip('.') if '.' in f"{p:.10f}" else f"{p:.10f}"
def btc_ok():
    try:
        d=requests.get('https://api.mexc.com/api/v3/ticker/24hr',params={'symbol':'BTCUSDT'},timeout=8).json()
        chg=float(d.get('priceChangePercent') or 0)
        return chg>=-0.5
    except:
        try:
            d=requests.get('https://api.bitget.com/api/v2/spot/market/tickers',timeout=8).json().get('data',[])
            for t in d:
                if t.get('symbol')=='BTCUSDT': return float(t.get('change24h') or 0)*100>=-0.5
        except: pass
    return False
def rsi(c,p=14):
    g=[];l=[]
    for i in range(1,p+1):
        d=c[-i]-c[-i-1]; g.append(max(d,0)); l.append(max(-d,0))
    ag=sum(g)/p; al=sum(l)/p
    return 100.0 if al==0 else round(100-(100/(1+ag/al)),1)
def ema(c,p):
    e=c[0]; k=2/(p+1)
    for x in c[1:]: e=x*k+e*(1-k)
    return e
# early_trend - صارم: لازم كل الشروط تعدي، مش تجميع نقط
# ENTRY بس لو: جوه WATCH + عند الدعم + شمعة رفض + RSI 45-60 + فوق EMA50 + فوليوم هادي + BTC مظبوط
# غير كده WATCH او مفيش حاجة - مش 10/10 لأي حد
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
    btc_good=btc_ok(); uni=fetch_tickers(); checked=0; filtered=0; watch=[]; entries=[]
    cands=[]
    for base,info in sorted(uni.items(), key=lambda x: -x[1]['vol']):
        checked+=1
        if is_bad(base): filtered+=1; continue
        if info['vol']<2000000: continue
        if info['chg24']>6 or info['chg24']<-3: continue
        cs=fetch_candles(base, info['exchanges'])
        if len(cs)<30: continue
        closes=[c[3] for c in cs]; price=closes[-1]; r=rsi(closes); e50=ema(closes,50)
        high10=max(c[1] for c in cs[-10:]); low20=min(c[2] for c in cs[-20:]); support=low20
        z_low=round(support*0.99,6); z_high=round(high10,6)
        last=cs[-1]; o,h,l,cl,v=last; rng=(h-l) or 1; lower=min(o,cl)-l
        avg_vol=sum(c[4] for c in cs[-11:-1])/10
        # بوابات صارمة - لو واحدة وقعت مفيش ENTRY
        g_watch = z_low<=price<=z_high
        g_support = abs(price-support)/support<=0.02
        g_reject = (lower/rng>0.3 and cl>o)
        g_rsi = 45<=r<=60
        g_ema = price>e50
        g_vol = v<avg_vol
        g_btc = btc_good
        passed = sum([g_watch,g_support,g_reject,g_rsi,g_ema,g_vol,g_btc])
        score = passed+3 if passed==7 else passed
        if passed==7 and len(entries)<2:
            entry=price; risk=entry-support; stop=round(support*0.98,6); t1=round(entry+risk*1.5,6); t2=round(entry+risk*3,6); t3=round(entry+risk*5,6); entries.append(base+'/USDT')
            details=f'ترييحة جوه منطقة WATCH {fmt(price)} في [{fmt(z_low)}-{fmt(z_high)}] +2, عند الدعم {fmt(support)} +2, شمعة رفض +2, RSI برد {r} +1, فوليوم هادي في الترييحة +1, فوق EMA50 +1, BTC مظبوط +1'
            send(f'🟢 [EARLY TREND - ENTRY] {base}/USDT | '+'+'.join(info['exchanges'][:3])+f'\nالتقييم: 10/10 | استراتيجية: Early Trend\nدخول: {fmt(entry)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: {details}\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول')
        elif passed>=5 and len(watch)<3:
            watch.append(base+'/USDT')
            reason='BTC مش مظبوط - WATCH بس' if not btc_good else 'مستني تأكيد'
            send(f'📈 [EARLY TREND - WATCH] {base}/USDT | '+'+'.join(info['exchanges'][:3])+f'\nالتقييم: {passed}/10 | السعر: {fmt(price)} - منطقة WATCH: [{fmt(z_low)}-{fmt(z_high)}] - RSI: {r}\nالمعنى: {reason} - مش دخول دلوقتي')
    print(f'ET DONE checked={checked} filtered={filtered} watch={len(watch)} entries={len(entries)} btc_good={btc_good}')
    return {'checked':checked,'filtered':filtered,'watchlist':watch,'entries':entries,'btc_ok':btc_good}
def run(send): return run_early_trend(send)
