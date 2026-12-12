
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

def run_reversal(send):
    uni=get_tickers(); checked=0; filtered=0; watch=[]; entries=[]; fail_1h=0
    for base,info in sorted(uni.items(), key=lambda x: -x[1]['vol'])[:200]:
        checked+=1
        if is_bad(base): filtered+=1; continue
        if info['vol']<1000000: continue
        cs=get_klines(base+'USDT','60m',50)
        if len(cs)<40: fail_1h+=1; continue
        closes=[c[3] for c in cs]; price=closes[-1]; r=rsi(closes)
        low20=min(c[2] for c in cs[-22:-2])
        sweep=False; sweep_low=None
        for c in cs[-3:]:
            if c[2]<low20 and c[3]>low20: sweep=True; sweep_low=c[2]; break
        last=cs[-1]; o,h,l,cl,v=last; rng=(h-l) or 1; lower=min(o,cl)-l
        reject=(cl>o and lower/rng>0.3); daily=r<70
        avg_vol=sum(c[4] for c in cs[-11:-1])/10; vol_ok=v>avg_vol
        high10=max(c[1] for c in cs[-10:]); no_res=(high10-price)/price>0.04 if price else False
        passed=sum([sweep,reject,daily,vol_ok,no_res])
        if not sweep or not reject: fail_1h+=1
        if passed==5 and len(entries)<2:
            trs=[]
            for i in range(1,len(cs)):
                trs.append(max(cs[i][1]-cs[i][2],abs(cs[i][1]-cs[i-1][3]),abs(cs[i][2]-cs[i-1][3])))
            a=sum(trs[-14:])/14 if len(trs)>=14 else 0
            stop=(sweep_low-0.5*a) if sweep_low and a>0 else price*0.97; risk=price-stop
            if risk<=0: continue
            t1=price+risk*1.5; t2=price+risk*3; t3=price+risk*5; entries.append(base+'/USDT')
            send(f"🔄 [REVERSAL - ENTRY] {base}/USDT | mexc\nالتقييم: 9/10 | استراتيجية: Reversal\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: سويب تحت {fmt(low20)} + شمعة رفض + RSI {r} + فوليوم رفض اعلى + مفيش مقاومة قريبة\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول")
        elif passed>=3 and len(watch)<5:
            watch.append(base+'/USDT')
            send(f"🔄 [REVERSAL - WATCH] {base}/USDT | mexc\nالتقييم: {passed}/10 | السعر: {fmt(price)} - القاع: {fmt(low20)}\nالمعنى: مستني سويب + رفض - مش دخول دلوقتي")
    print(f'REV DONE checked={checked} filtered={filtered} fail={fail_1h} entries={len(entries)}')
    return {'checked':checked,'filtered':filtered,'watchlist':watch,'entries':entries,'fail_1h':fail_1h,'errors':0}
def run(send): return run_reversal(send)
