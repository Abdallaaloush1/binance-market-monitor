
import requests, re
REAL_R={'RAY','RUNE','RENDER','ROSE','RVN','RLC','RPL','RSR'}
STABLES={'USDT','USDC','USDE','DAI','FDUSD','TUSD','USDP','PYUSD','USDG','USD1','USD0','USDD','USDB','EURC'}
FAN={'PORTO','CITY','JUV','BAR','ATM','ACM','PSG','LAZIO','SANTOS','ALPINE','GAL','CHZ'}
STOCKS={'NVDA','GOOGL','GOOG','AAPL','MSFT','AMZN','META','TSLA','AMD','QQQ','SPY','SNDK'}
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
    if b in FAN: return True
    if b in REAL_R: return False
    if b.startswith('R') and len(b)>=2: return True
    if re.search(r'(3L|3S|5L|5S|2L|2S|4L|4S)$',b): return True
    if b.endswith('UP') or b.endswith('DOWN'): return True
    if b in STOCKS: return True
    for s in STOCKS:
        if b==s+'X' or b==s+'ON' or b=='X'+s: return True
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
def get_klines(symbol, interval, limit=50):
    try:
        d=requests.get('https://api.mexc.com/api/v3/klines',params={'symbol':symbol,'interval':interval,'limit':limit},timeout=8).json()
        if isinstance(d,list) and len(d)>=20:
            return [[float(x[1]),float(x[2]),float(x[3]),float(x[4]),float(x[5])] for x in d]
    except: pass
    return []
def analyze_tf(cs):
    # تحليل فريم واحد من الشموع - مش من النسبة
    if len(cs)<20: return None
    closes=[c[3] for c in cs]; vols=[c[4] for c in cs]
    last=cs[-1]; o,h,l,cl,v=last; rng=(h-l) or 1; lower=min(o,cl)-l
    return {
        'close':cl,'rsi':rsi(closes),'ema20':ema(closes,20),'ema50':ema(closes,50),
        'vol':v,'avg_vol':sum(vols[-11:-1])/10,
        'higher_lows': cs[-1][2]>cs[-2][2]>cs[-3][2],
        'reject': (cl>o and lower/rng>0.3),
        'green': cl>o,
        'lows':[c[2] for c in cs[-4:]],
    }
# pre_pump - تحليل مش نسبة - كل الفريمات لازم تتفق
# مفيش chg% خالص - مفيش منع BTC - BTC معلومة بس مش بوابة
def run_pre_pump_mtf(send):
    checked=0; filtered=0; watch=[]; entries=[]
    # BTC معلومة بس - مش بوابة منع
    btc_note=''
    try:
        d=requests.get('https://api.mexc.com/api/v3/ticker/24hr',params={'symbol':'BTCUSDT'},timeout=8).json()
        btc_chg=float(d.get('priceChangePercent') or 0)
        btc_note=f"BTC {btc_chg:.2f}% (معلومة بس - مش بوابة منع)"
    except: btc_note='BTC غير متاح'
    uni={}
    def add(b,ex,pr,vo):
        b=b.upper()
        if b not in uni: uni[b]={'exchanges':[],'price':pr,'vol':0}
        if ex not in uni[b]['exchanges']: uni[b]['exchanges'].append(ex)
        if vo>uni[b]['vol']: uni[b]['vol']=vo; uni[b]['price']=pr
    try:
        d=requests.get('https://api.mexc.com/api/v3/ticker/24hr',timeout=10).json()
        if isinstance(d,list):
            for t in d:
                s=t.get('symbol','')
                if s.endswith('USDT'): add(s[:-4],'mexc',float(t.get('lastPrice') or 0),float(t.get('quoteVolume') or 0))
    except: pass
    try:
        d=requests.get('https://api.bitget.com/api/v2/spot/market/tickers',timeout=10).json().get('data',[])
        for t in d:
            s=t.get('symbol','')
            if s.endswith('USDT'): add(s[:-4],'bitget',float(t.get('lastPr') or 0),float(t.get('quoteVolume') or 0))
    except: pass
    for base,info in sorted(uni.items(), key=lambda x: -x[1]['vol'])[:200]:
        checked+=1
        if is_bad(base): filtered+=1; continue
        if info['vol']<1000000: continue
        sym=base+'USDT'; price=info['price']
        # جيب كل الفريمات - 5m / 15m / 1h / 4h / 1D - كلهم شموع حقيقية
        cs5=get_klines(sym,'5m',40); cs15=get_klines(sym,'15m',40); cs1=get_klines(sym,'60m',40); cs4=get_klines(sym,'240m',40); csD=get_klines(sym,'1440m',40)
        if not cs5 or not cs15 or not cs1 or not cs4 or not csD: continue
        a5=analyze_tf(cs5); a15=analyze_tf(cs15); a1=analyze_tf(cs1); a4=analyze_tf(cs4); aD=analyze_tf(csD)
        if not all([a5,a15,a1,a4,aD]): continue
        # --- 5 بوابات تحليل - كل واحدة من الشموع مش من النسبة ---
        # 5m: قيعان صاعدة + فوليوم اعلى من المتوسط = تجميع حقيقي
        g5 = a5['higher_lows'] and a5['vol']>a5['avg_vol']
        # 15m: فوق EMA20 + RSI 45-65 + شمعة خضراء = ترند صاعد صغير بدأ
        g15 = a15['close']>a15['ema20'] and 45<=a15['rsi']<=65 and a15['green']
        # 1h: فوق EMA50 + شمعة رفض + فوليوم اعلى من المتوسط = مشترين دخلوا
        g1 = a1['close']>a1['ema50'] and a1['reject'] and a1['vol']>a1['avg_vol']
        # 4h: فوق EMA50 + قيعان صاعدة + RSI مش مشبع = الاتجاه الكبير معانا مش ضدنا
        g4 = a4['close']>a4['ema50'] and a4['higher_lows'] and a4['rsi']<70
        # 1D: RSI مش مشبع + فوق EMA20 = مش في قمة يومية
        gD = aD['rsi']<70 and aD['close']>aD['ema20']
        passed=sum([g5,g15,g1,g4,gD])
        if passed==5 and len(entries)<2:
            # الدخول من التحليل: وقف تحت قاع 5m - مش نسبة ثابتة
            low5=min(c[2] for c in cs5[-5:]); stop=low5*0.995
            risk=price-stop
            if risk<=0: continue
            t1=price+risk*1.5; t2=price+risk*3; t3=price+risk*5
            entries.append(base+'/USDT')
            details=f"5m: قيعان صاعدة + فوليوم {a5['vol']:.0f} > متوسط {a5['avg_vol']:.0f} = تجميع +2, 15m: فوق EMA20 + RSI {a15['rsi']} + شمعة خضراء = ترند بدأ +2, 1h: فوق EMA50 + شمعة رفض + فوليوم اعلى = مشترين +2, 4h: فوق EMA50 + قيعان صاعدة + RSI {a4['rsi']} = اتجاه كبير معانا +2, 1D: RSI {aD['rsi']} مش مشبع + فوق EMA20 = مش قمة +2"
            send(f"🎯 [PRE-PUMP - ENTRY] {base}/USDT | mexc\nالتقييم: 10/10 | استراتيجية: Pre-Pump MTF - تحليل 5 فريمات\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(stop)} (تحت قاع 5m)\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: {details}\n{btc_note}\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول - دخول تحليل مش نسبة")
        elif passed==4 and len(watch)<5:
            watch.append(base+'/USDT')
            missing=[]
            if not g5: missing.append('5m')
            if not g15: missing.append('15m')
            if not g1: missing.append('1h')
            if not g4: missing.append('4h')
            if not gD: missing.append('1D')
            send(f"👀 [PRE-PUMP - WATCH] {base}/USDT | mexc\nالتقييم: {passed}/10 | السعر: {fmt(price)} - الفريم الناقص: {', '.join(missing)}\nالمعنى: 4 فريمات متفقين، فريم واحد لسه - مستني تأكيد - مش دخول دلوقتي")
    print(f'PRE DONE checked={checked} filtered={filtered} watch={len(watch)} entries={len(entries)}')
    return {'checked':checked,'filtered':filtered,'watchlist':watch,'entries':entries,'btc_ok':True}
def run_pre_pump(send): return run_pre_pump_mtf(send)
def run(send): return run_pre_pump_mtf(send)
