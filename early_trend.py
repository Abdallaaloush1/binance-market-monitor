# early_trend.py - MULTI
import requests
REAL_R={'RAY','RUNE','RENDER','ROSE','RVN','RLC','RPL','RSR','RNDR','RACA','REQ','RIF','RLY','RAD'}
def is_tokenized(b):
    b=b.upper().strip()
    if b in REAL_R: return False
    if b.startswith('R') and len(b)>=3: return True
    return False
def rsi(c,p=14):
    g=[];l=[]
    for i in range(1,p+1):
        d=c[-i]-c[-i-1]; g.append(max(d,0)); l.append(max(-d,0))
    ag=sum(g)/p; al=sum(l)/p
    return 100.0 if al==0 else round(100-(100/(1+ag/al)),1)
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
    except Exception as e: print(e)
    try:
        d=requests.get('https://api.mexc.com/api/v3/ticker/24hr',timeout=15).json()
        if isinstance(d,list):
            for t in d:
                s=t.get('symbol','')
                if s.endswith('USDT'): add(s[:-4],'mexc',float(t.get('lastPrice') or 0),float(t.get('priceChangePercent') or 0),float(t.get('quoteVolume') or 0))
    except Exception as e: print(e)
    try:
        d=requests.get('https://api.kucoin.com/api/v1/market/allTickers',timeout=15).json().get('data',{}).get('ticker',[])
        for t in d:
            s=t.get('symbol','')
            if s.endswith('-USDT'): add(s[:-5],'kucoin',float(t.get('last') or 0),float(t.get('changeRate') or 0)*100,float(t.get('volValue') or 0))
    except Exception as e: print(e)
    try:
        d=requests.get('https://api.gateio.ws/api/v4/spot/tickers',timeout=15).json()
        if isinstance(d,list):
            for t in d:
                s=t.get('currency_pair','')
                if s.endswith('_USDT'): add(s[:-5],'gate',float(t.get('last') or 0),float(t.get('change_percentage') or 0),float(t.get('quote_volume') or 0))
    except Exception as e: print(e)
    try:
        d=requests.get('https://api.bybit.com/v5/market/tickers',params={'category':'spot'},timeout=15).json().get('result',{}).get('list',[])
        for t in d:
            s=t.get('symbol','')
            if s.endswith('USDT'): add(s[:-4],'bybit',float(t.get('lastPrice') or 0),float(t.get('price24hPcnt') or 0)*100,float(t.get('turnover24h') or 0))
    except Exception as e: print(e)
    try:
        d=requests.get('https://www.okx.com/api/v5/market/tickers',params={'instType':'SPOT'},timeout=15).json().get('data',[])
        for t in d:
            s=t.get('instId','')
            if s.endswith('-USDT'): add(s[:-5],'okx',float(t.get('last') or 0),float(t.get('chg24') or 0)*100,float(t.get('volCcy24h') or 0))
    except Exception as e: print(e)
    return uni
def fetch_closes(base, exs):
    for ex in exs:
        try:
            if ex=='bitget':
                d=requests.get('https://api.bitget.com/api/v2/spot/market/candles',params={'symbol':base+'USDT','granularity':'1h','limit':'30'},timeout=8).json().get('data',[])
                if len(d)>=20: return [float(x[4]) for x in reversed(d)]
            elif ex=='mexc':
                d=requests.get('https://api.mexc.com/api/v3/klines',params={'symbol':base+'USDT','interval':'60m','limit':'30'},timeout=8).json()
                if isinstance(d,list) and len(d)>=20: return [float(x[4]) for x in d]
            elif ex=='kucoin':
                d=requests.get('https://api.kucoin.com/api/v1/market/candles',params={'symbol':base+'-USDT','type':'1hour'},timeout=8).json().get('data',[])
                if len(d)>=20: return [float(x[4]) for x in reversed(d)]
            elif ex=='gate':
                d=requests.get('https://api.gateio.ws/api/v4/spot/candlesticks',params={'currency_pair':base+'_USDT','interval':'1h','limit':'30'},timeout=8).json()
                if isinstance(d,list) and len(d)>=20: return [float(x[4]) for x in d]
            elif ex=='bybit':
                d=requests.get('https://api.bybit.com/v5/market/kline',params={'category':'spot','symbol':base+'USDT','interval':'60','limit':'30'},timeout=8).json().get('result',{}).get('list',[])
                if len(d)>=20: return [float(x[4]) for x in reversed(d)]
            elif ex=='okx':
                d=requests.get('https://www.okx.com/api/v5/market/candles',params={'instId':base+'-USDT','bar':'1H','limit':'30'},timeout=8).json().get('data',[])
                if len(d)>=20: return [float(x[4]) for x in reversed(d)]
        except: continue
    return []
def run_early_trend(send):
    uni=fetch_tickers(); checked=0; filtered=0; watch=[]; entries=[]; per={}
    nw=0
    for base,info in sorted(uni.items(), key=lambda x: -x[1]["vol"]):
        checked+=1
        for ex in info["exchanges"]: per[ex]=per.get(ex,0)+1
        if is_tokenized(base): filtered+=1; continue
        if info["vol"]<500000: continue
        if info["chg24"]>10: continue
        closes=fetch_closes(base, info["exchanges"])
        if len(closes)<20: continue
        r=rsi(closes); chg20=(closes[-1]-closes[-10])/closes[-10]*100; pull=(max(closes[-10:])-closes[-1])/max(closes[-10:])*100; price=closes[-1]; exl="+".join(info["exchanges"][:3])
        if chg20>2 and 1<=pull<=6 and 55<=r<=68 and nw<5:
            watch.append(base+'/USDT'); send('WATCH '+base+'/USDT | '+exl+' price '+str(price)+' chg24 '+str(round(info['chg24'],2))+' pull '+str(round(pull,2))+' RSI '+str(r))
            nw+=1
        elif chg20>4 and pull<1 and 55<=r<=65:
            e=price; st=round(e*0.98,6); t1=round(e*1.03,6); t2=round(e*1.06,6); t3=round(e*1.10,6); entries.append(base+"/USDT")
            send('ENTRY '+base+'/USDT | '+exl+' ENTRY '+str(e)+' STOP '+str(st)+' T1 '+str(t1)+' T2 '+str(t2)+' T3 '+str(t3)+' REASON trend '+str(round(chg20,2))+'% + breakout + RSI '+str(r)+' + vol '+str(round(info['vol']))+' - on '+exl)
    print(f"DONE checked={checked} filtered={filtered} watch={len(watch)} entries={len(entries)} per={per}")
    return {'checked':checked,'filtered':filtered,'watchlist':watch,'entries':entries,'per_exchange':per}
def run(send): return run_early_trend(send)
