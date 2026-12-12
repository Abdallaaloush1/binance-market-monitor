
import requests, re
REAL_R={'RAY','RUNE','RENDER','ROSE','RVN','RLC','RPL','RSR'}
STABLES={'USDT','USDC','USDE','DAI','FDUSD','TUSD','USDP','PYUSD','USDG','USD1','USD0','USDD','USDB','EURC'}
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
    if b in REAL_R: return False
    if b.startswith('R') and len(b)>=2: return True
    if re.search(r'(3L|3S|5L|5S|2L|2S|4L|4S)$',b): return True
    if b.endswith('UP') or b.endswith('DOWN'): return True
    if b in STOCKS: return True
    for s in STOCKS:
        if b==s+'X' or b==s+'ON' or b=='X'+s: return True
    return False
def btc_ok():
    try:
        d=requests.get('https://api.mexc.com/api/v3/ticker/24hr',params={'symbol':'BTCUSDT'},timeout=8).json()
        return float(d.get('priceChangePercent') or 0)>=-0.5
    except: return False
def run_catalyst(send):
    btc_good=btc_ok(); checked=0; filtered=0; watch=[]; entries=[]
    # نفس مصدر التيكرز السريع - MEXC + Bitget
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
    except: pass
    try:
        d=requests.get('https://api.bitget.com/api/v2/spot/market/tickers',timeout=10).json().get('data',[])
        for t in d:
            s=t.get('symbol','')
            if s.endswith('USDT'): add(s[:-4],'bitget',float(t.get('lastPr') or 0),float(t.get('change24h') or 0)*100,float(t.get('quoteVolume') or 0))
    except: pass
    # عد العملات الفريدة بس - مش التيكرز
    for base,info in sorted(uni.items(), key=lambda x: -x[1]['vol']):
        checked+=1
        if is_bad(base): filtered+=1; continue
        if info['vol']<3000000: continue
        if not btc_good: continue
        if not (-1<=info['chg24']<=3): continue
        # لازم شمعة حقيقية - مش 3 ازواج يطلع منهم 2 دخول
        try:
            cs=requests.get('https://api.mexc.com/api/v3/klines',params={'symbol':base+'USDT','interval':'60m','limit':'30'},timeout=8).json()
            if not isinstance(cs,list) or len(cs)<20: continue
            closes=[float(x[4]) for x in cs]; vols=[float(x[5]) for x in cs]
            avg_vol=sum(vols[-11:-1])/10; spike=vols[-1]/avg_vol if avg_vol>0 else 0
            if spike<1.8: continue
        except: continue
        if len(entries)>=2: continue
        entry=info['price']; stop=round(entry*0.97,10); t1=entry*1.05; t2=entry*1.10; t3=entry*1.18; entries.append(base+'/USDT')
        send(f"📰 [CATALYST - ENTRY] {base}/USDT | mexc\nالتقييم: 9/10 | استراتيجية: Catalyst\nدخول: {fmt(entry)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: محفز محتمل - فوليوم انفجر + BTC مظبوط + شمعة حقيقية\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول")
    print(f'CATALYST DONE checked={checked} filtered={filtered} entries={len(entries)} btc={btc_good}')
    return {'checked':checked,'filtered':filtered,'watchlist':watch,'entries':entries,'btc_ok':btc_good}
def run(send): return run_catalyst(send)
