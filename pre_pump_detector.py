
import requests, re
REAL_R={'RAY','RUNE','RENDER','ROSE','RVN','RLC','RPL','RSR'}
STABLES={'USDT','USDC','USDE','DAI','FDUSD','TUSD','USDP','PYUSD','USDG','USD1','USD0','USDD','USDB','EURC'}
FAN={'PORTO','CITY','JUV','BAR','ATM','ACM','PSG','LAZIO','SANTOS','ALPINE','GAL','CHZ'}
STOCKS={'NVDA','GOOGL','GOOG','AAPL','MSFT','AMZN','META','TSLA','AMD','QQQ','SPY','SNDK','MSTR','COIN','HOOD'}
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
    if 'BULL' in b or 'BEAR' in b: return True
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
def get_tickers():
    # مصدر واحد موحد للكل: MEXC + Bitget - 10 ثواني - عد فريد مش تيكرز
    uni={}
    def add(b,pr,vo):
        b=b.upper()
        if b not in uni: uni[b]={'price':pr,'vol':0}
        if vo>uni[b]['vol']: uni[b]['vol']=vo; uni[b]['price']=pr
    try:
        d=requests.get('https://api.mexc.com/api/v3/ticker/24hr',timeout=10).json()
        if isinstance(d,list):
            for t in d:
                s=t.get('symbol','')
                if s.endswith('USDT'): add(s[:-4],float(t.get('lastPrice') or 0),float(t.get('quoteVolume') or 0))
    except Exception as e: print(f'ticker mexc {e}')
    try:
        d=requests.get('https://api.bitget.com/api/v2/spot/market/tickers',timeout=10).json().get('data',[])
        for t in d:
            s=t.get('symbol','')
            if s.endswith('USDT'): add(s[:-4],float(t.get('lastPr') or 0),float(t.get('quoteVolume') or 0))
    except Exception as e: print(f'ticker bitget {e}')
    return uni
def get_klines(sym, interval, limit=40):
    try:
        d=requests.get('https://api.mexc.com/api/v3/klines',params={'symbol':sym,'interval':interval,'limit':limit},timeout=8).json()
        if isinstance(d,list) and len(d)>=20: return [[float(x[1]),float(x[2]),float(x[3]),float(x[4]),float(x[5])] for x in d]
    except: pass
    return []
def btc_note():
    try:
        d=requests.get('https://api.mexc.com/api/v3/ticker/24hr',params={'symbol':'BTCUSDT'},timeout=8).json()
        return f"BTC {float(d.get('priceChangePercent') or 0):.2f}% (معلومة بس)"
    except: return 'BTC غير متاح'

def analyze(cs):
    if len(cs)<20: return None
    closes=[c[3] for c in cs]; vols=[c[4] for c in cs]
    last=cs[-1]; o,h,l,cl,v=last; rng=(h-l) or 1; lower=min(o,cl)-l
    return {'close':cl,'rsi':rsi(closes),'ema20':ema(closes,20),'ema50':ema(closes,50),'vol':v,'avg_vol':sum(vols[-11:-1])/10,'higher_lows':cs[-1][2]>cs[-2][2]>cs[-3][2],'reject':(cl>o and lower/rng>0.3),'green':cl>o}
def run_pre_pump_mtf(send):
    uni=get_tickers(); checked=0; filtered=0; watch=[]; entries=[]; note=btc_note()
    for base,info in sorted(uni.items(), key=lambda x: -x[1]['vol'])[:200]:
        checked+=1
        if is_bad(base): filtered+=1; continue
        if info['vol']<1000000: continue
        cs5=get_klines(base+'USDT','5m',40); cs15=get_klines(base+'USDT','15m',40); cs1=get_klines(base+'USDT','60m',40); cs4=get_klines(base+'USDT','240m',40); csD=get_klines(base+'USDT','1440m',40)
        if not cs5 or not cs15 or not cs1 or not cs4 or not csD: continue
        a5=analyze(cs5); a15=analyze(cs15); a1=analyze(cs1); a4=analyze(cs4); aD=analyze(csD)
        if not all([a5,a15,a1,a4,aD]): continue
        g5=a5['higher_lows'] and a5['vol']>a5['avg_vol']
        g15=a15['close']>a15['ema20'] and 45<=a15['rsi']<=65 and a15['green']
        g1=a1['close']>a1['ema50'] and a1['reject'] and a1['vol']>a1['avg_vol']
        g4=a4['close']>a4['ema50'] and a4['higher_lows'] and a4['rsi']<70
        gD=aD['rsi']<70 and aD['close']>aD['ema20']
        passed=sum([g5,g15,g1,g4,gD]); price=info['price']
        if passed==5 and len(entries)<2:
            low5=min(c[2] for c in cs5[-5:]); stop=low5*0.995; risk=price-stop
            if risk<=0: continue
            t1=price+risk*1.5; t2=price+risk*3; t3=price+risk*5; entries.append(base+'/USDT')
            send(f"🎯 [PRE-PUMP - ENTRY] {base}/USDT | mexc\nالتقييم: 10/10 | استراتيجية: Pre-Pump MTF - تحليل 5 فريمات\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: 5m تجميع + 15m ترند بدأ + 1h مشترين + 4h اتجاه معانا + 1D مش قمة\n{note}\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول")
        elif passed==4 and len(watch)<5:
            watch.append(base+'/USDT')
            send(f"👀 [PRE-PUMP - WATCH] {base}/USDT | mexc\nالتقييم: 4/10 | السعر: {fmt(price)}\nالمعنى: 4 فريمات متفقين، فريم واحد لسه - مش دخول دلوقتي")
    print(f'PRE DONE checked={checked} filtered={filtered} entries={len(entries)}')
    return {'checked':checked,'filtered':filtered,'watchlist':watch,'entries':entries,'errors':0}
def run_pre_pump(send): return run_pre_pump_mtf(send)
def run(send): return run_pre_pump_mtf(send)
