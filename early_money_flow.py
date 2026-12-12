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
# early_money_flow.py - صارم: STABLES + R* بحرفين + X/ON + BTC + حد اقصى 2 ENTRY
def run_generic(send, strat_name, emoji):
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
            if not btc_good: continue
            if strat_name=='Reversal':
                if not (-6<=chg<=-1): continue
            else:
                if not (-1<=chg<=3): continue
            if len(entries)>=2: break
            entry=price; stop=round(entry*0.97,6); t1=round(entry*1.04,6); t2=round(entry*1.08,6); t3=round(entry*1.14,6); entries.append(base+'/USDT')
            send(f'{emoji} [{strat_name.upper()} - ENTRY] {base}/USDT | mexc\nالتقييم: 9/10 | استراتيجية: {strat_name}\nدخول: {fmt(entry)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: فوليوم عالي {fmt(vol)} + BTC مظبوط + الشروط الصارمة عدت\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول')
    except Exception as e: print(f'{strat_name} err {e}')
    print(f'{strat_name} DONE checked={checked} filtered={filtered} entries={len(entries)} btc={btc_good}')
    return {'checked':checked,'filtered':filtered,'watchlist':watch,'entries':entries,'btc_ok':btc_good}
def run_money_flow(send): return run_generic(send,'Early Money Flow','💰')
def run(send): return run_money_flow(send)
