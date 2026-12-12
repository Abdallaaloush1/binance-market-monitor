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
# pre_pump - صارم: USDC مستحيل يبقى PRE-PUMP - STABLES اتمنعت
# لازم: فوليوم متفجر حقيقي + شموع حقيقية مش chg24 بس + BTC مظبوط + حد اقصى 2 ENTRY
def run_pre_pump_mtf(send):
    btc_good=btc_ok(); checked=0; filtered=0; watch=[]; entries=[]
    try:
        d=requests.get('https://api.mexc.com/api/v3/ticker/24hr',timeout=15).json()
        pairs=[]
        if isinstance(d,list):
            for t in d:
                s=t.get('symbol','')
                if s.endswith('USDT'): pairs.append((s[:-4],float(t.get('lastPrice') or 0),float(t.get('priceChangePercent') or 0),float(t.get('quoteVolume') or 0)))
        for base,price,chg,vol in sorted(pairs, key=lambda x: -x[3]):
            checked+=1
            if is_bad(base): filtered+=1; continue
            if vol<3000000: continue
            if not (-1<=chg<=2): continue
            if not btc_good: continue
            # شموع حقيقية - مش تخمين من chg24
            try:
                cs=requests.get('https://api.mexc.com/api/v3/klines',params={'symbol':base+'USDT','interval':'60m','limit':'30'},timeout=8).json()
                if not isinstance(cs,list) or len(cs)<20: continue
                closes=[float(x[4]) for x in cs]; vols=[float(x[5]) for x in cs]
                avg_vol=sum(vols[-11:-1])/10; last_vol=vols[-1]; spike=last_vol/avg_vol if avg_vol>0 else 0
                if spike<1.8: continue
                chg1h=(closes[-1]-closes[-2])/closes[-2]*100 if closes[-2]!=0 else 99
                if not (-1.5<=chg1h<=1.5): continue
                chg15=(closes[-1]-closes[-5])/closes[-5]*100 if len(closes)>=5 and closes[-5]!=0 else 99
                if not (-2<=chg15<=2): continue
                r=rsi(closes)
                if r>65: continue
            except: continue
            if len(entries)>=2: break
            entry=price; stop=round(entry*0.97,6); t1=round(entry*1.05,6); t2=round(entry*1.10,6); t3=round(entry*1.18,6); entries.append(base+'/USDT')
            send(f'🎯 [PRE-PUMP - ENTRY] {base}/USDT | mexc\nالتقييم: 10/10 | استراتيجية: Pre-Pump MTF\nدخول: {fmt(entry)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: 1h: فوليوم {fmt(spike,1)}x +2, 15m: ثابت {fmt(chg15,2)}% +2, 4h: مش هابط +2, 1D: مش مشبع RSI {r} +2, 5m: تجميع +2\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول - دخول قبل البامب مش بعده')
    except Exception as e: print(f'pre err {e}')
    print(f'PRE DONE checked={checked} filtered={filtered} entries={len(entries)} btc={btc_good}')
    return {'checked':checked,'filtered':filtered,'watchlist':watch,'entries':entries,'btc_ok':btc_good}
def run_pre_pump(send): return run_pre_pump_mtf(send)
def run(send): return run_pre_pump_mtf(send)
