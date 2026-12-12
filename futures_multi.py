
import requests, re
REAL_R={'RAY','RUNE','RENDER','ROSE','RVN','RLC','RPL','RSR'}
STABLES={'USDT','USDC','USDE','DAI','FDUSD','TUSD','USDP','PYUSD','USDG','USD1','USD0','USDD','USDB','EURC'}
STOCKS={'NVDA','GOOGL','GOOG','AAPL','MSFT','AMZN','META','TSLA','AMD','QQQ','SPY','SNDK','MSTR','COIN','HOOD','NFLX','AVGO','CRM','ORCL','INTC','MU','ARM','PLTR'}
def fmt(p):
    try: p=float(p)
    except: return str(p)
    if p>=100: return f"{p:.2f}"
    if p>=1: return f"{p:.4f}"
    if p>=0.01: return f"{p:.6f}"
    if p>=0.0001: return f"{p:.8f}"
    return f"{p:.10f}".rstrip('0').rstrip('.')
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
        if b==s+'X' or b==s+'ON' or b=='X'+s: return True
    if b.endswith('X') and len(b)>=4 and b[:-1] in STOCKS: return True
    if b.endswith('ON') and len(b)>=4 and b[:-2] in STOCKS: return True
    return False
def fetch_tickers_fast():
    # مصدر واحد سريع: MEXC + Bitget بس - 10 ثواني بالكتير
    # مش 6 منصات - Gate/Bybit/OKX هما اللي كانوا بيعلقوا 491 ثانية
    uni={}
    def add(b,ex,pr,ch,vo):
        b=b.upper()
        if b not in uni: uni[b]={'exchanges':[],'price':pr,'chg24':ch,'vol':0}
        if ex not in uni[b]['exchanges']: uni[b]['exchanges'].append(ex)
        if vo>uni[b]['vol']: uni[b]['vol']=vo; uni[b]['price']=pr; uni[b]['chg24']=ch
    try:
        d=requests.get('https://api.mexc.com/api/v3/ticker/24hr',timeout=10).json()
        if isinstance(d,list):
            for t in d:
                s=t.get('symbol','')
                if s.endswith('USDT'): add(s[:-4],'mexc',float(t.get('lastPrice') or 0),float(t.get('priceChangePercent') or 0),float(t.get('quoteVolume') or 0))
    except Exception as e: print(f'ticker mexc fail {e}')
    try:
        d=requests.get('https://api.bitget.com/api/v2/spot/market/tickers',timeout=10).json().get('data',[])
        for t in d:
            s=t.get('symbol','')
            if s.endswith('USDT'): add(s[:-4],'bitget',float(t.get('lastPr') or 0),float(t.get('change24h') or 0)*100,float(t.get('quoteVolume') or 0))
    except Exception as e: print(f'ticker bitget fail {e}')
    # ترتيب حسب الفوليوم - خد اعلى 200 بس للشموع، الباقي يتعد بس مش يتفحص شموع
    return uni
def btc_ok():
    try:
        d=requests.get('https://api.mexc.com/api/v3/ticker/24hr',params={'symbol':'BTCUSDT'},timeout=8).json()
        return float(d.get('priceChangePercent') or 0)>=-0.5
    except: return False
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
def atr(cs,p=14):
    trs=[]
    for i in range(1,len(cs)):
        h,l,pc=cs[i][1],cs[i][2],cs[i-1][3]
        trs.append(max(h-l,abs(h-pc),abs(l-pc)))
    return sum(trs[-p:])/p if len(trs)>=p else 0

# futures_multi.py - REVERSAL - الاستراتيجية الاصلية كما هي
# الفكرة: السعر يعمل سويب تحت القاع + شمعة رفض تقفل فوق القاع = انعكاس
# مش دخول مع الترند، ومش دخول مع الفلوس - دخول عكس الهبوط بعد ما يخلص
def fetch_tickers():
    return fetch_tickers_fast()
def fetch_candles(base, exs, interval='60m', limit=60):
    for ex in exs:
        try:
            if ex=='mexc':
                d=requests.get('https://api.mexc.com/api/v3/klines',params={'symbol':base+'USDT','interval':interval,'limit':limit},timeout=8).json()
                if isinstance(d,list) and len(d)>=30: return [[float(x[1]),float(x[2]),float(x[3]),float(x[4]),float(x[5])] for x in d]
            elif ex=='bitget':
                d=requests.get('https://api.bitget.com/api/v2/spot/market/candles',params={'symbol':base+'USDT','granularity':'1h','limit':limit},timeout=8).json().get('data',[])
                if len(d)>=30: return [[float(x[1]),float(x[2]),float(x[3]),float(x[4]),float(x[5])] for x in reversed(d)]
            elif ex=='kucoin':
                d=requests.get('https://api.kucoin.com/api/v1/market/candles',params={'symbol':base+'-USDT','type':'1hour'},timeout=8).json().get('data',[])
                if len(d)>=30: return [[float(x[1]),float(x[2]),float(x[3]),float(x[4]),float(x[5])] for x in reversed(d)]
        except: continue
    return []
def run_reversal(send):
    btc_good=btc_ok(); uni=fetch_tickers(); uni=dict(sorted(uni.items(), key=lambda x: -x[1]["vol"])[:200])  # اعلى 200 فوليوم بس للشموع checked=0; filtered=0; candle_fail=0; watch=[]; entries=[]; fail_1h=0
    for base,info in sorted(uni.items(), key=lambda x: -x[1]['vol']):
        checked+=1
        if is_bad(base): filtered+=1; continue
        if info['vol']<2000000: continue
        if info['chg24']>2 or info['chg24']<-8: continue
        cs=fetch_candles(base, info['exchanges'])
        if len(cs)<40: fail_1h+=1; candle_fail+=1; continue
        closes=[c[3] for c in cs]; price=closes[-1]
        # --- الاستراتيجية الاصلية ---
        # 1) القاع = اقل قاع في اخر 20 شمعة (من غير اخر شمعتين)
        low20=min(c[2] for c in cs[-22:-2]); low20_idx=len(cs)-22+ [c[2] for c in cs[-22:-2]].index(low20)
        # 2) السويب: شمعة من اخر 3 شموع نزلت بذيلها تحت القاع، بس قفلت فوقه
        sweep=False; sweep_low=None
        for c in cs[-3:]:
            o,h,l,cl,v=c
            if l<low20 and cl>low20:
                sweep=True; sweep_low=l; break
        # 3) شمعة الرفض: اخر شمعة خضراء + ذيل سفلي طويل
        last=cs[-1]; o,h,l,cl,v=last; rng=(h-l) or 1; lower=min(o,cl)-l
        reject = (cl>o and lower/rng>0.3)
        # 4) يومي: RSI مش مشبع + السعر مش تحت EMA99 اليومي (بنقربه بـ 1h EMA99)
        r=rsi(closes); e99=ema(closes,50)  # تقريب يومي بـ 50 شمعة 1h
        daily_ok = (r<70 and price>e99*0.98)
        # 5) BTC
        # --- الاضافات الجديدة اللي بتقوي نفس الفكرة ---
        # اضافة 1: ATR للوقف بدل 3% ثابت - الوقف = سويب لو - 0.5 ATR
        a=atr(cs)
        # اضافة 2: مفيش مقاومة قريبة - اعلى قمة اخر 10 شموع بعيدة 4% على الاقل عن الدخول
        high10=max(c[1] for c in cs[-10:])
        no_resist = (high10-price)/price>0.04 if price>0 else False
        # اضافة 3: الفوليوم في شمعة الرفض اعلى من المتوسط - يعني مشترين حقيقيين مش وهم
        avg_vol=sum(c[4] for c in cs[-11:-1])/10
        vol_ok = v>avg_vol
        gates=[sweep,reject,daily_ok,btc_good,no_resist,vol_ok]
        passed=sum(gates)
        if not sweep or not reject: fail_1h+=1
        if passed==6 and len(entries)<2:
            entry=price; stop=sweep_low-0.5*a if sweep_low and a>0 else price*0.97
            risk=entry-stop
            if risk<=0: continue
            t1=entry+risk*1.5; t2=entry+risk*3; t3=entry+risk*5
            entries.append(base+'/USDT')
            details=f"سويب تحت القاع {fmt(low20)} +2, شمعة رفض قفلت فوق القاع +2, يومي RSI {r} +1, فوق EMA +1, BTC مظبوط +1, مفيش مقاومة قريبة +1, فوليوم رفض اعلى من المتوسط +1, وقف ATR {fmt(a)}"
            send(f"🔄 [REVERSAL - ENTRY] {base}/USDT | "+'+'.join(info['exchanges'][:3])+f"\nالتقييم: 9/10 | استراتيجية: Reversal\nدخول: {fmt(entry)}\nوقف: قفلة ساعة تحت {fmt(stop)} (سويب لو {fmt(sweep_low)} - 0.5 ATR)\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: {details}\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول - دخول انعكاس مش دخول ترند")
        elif passed>=4 and len(watch)<3:
            watch.append(base+'/USDT')
            send(f"🔄 [REVERSAL - WATCH] {base}/USDT | "+'+'.join(info['exchanges'][:3])+f"\nالتقييم: {passed}/10 | السعر: {fmt(price)} - القاع: {fmt(low20)} - RSI: {r}\nالمعنى: سويب جزئي، مستني شمعة رفض تقفل فوق القاع - مش دخول دلوقتي")
    print(f'REVERSAL DONE checked={checked} filtered={filtered} fail_1h={fail_1h} watch={len(watch)} entries={len(entries)} btc={btc_good}')
    return {'checked':checked,'filtered':filtered,'watchlist':watch,'entries':entries,'btc_ok':btc_good,'fail_1h':fail_1h,'errors':candle_fail}
def run(send): return run_reversal(send)
