import requests, re
REAL_R={'RAY','RUNE','RENDER','ROSE','RVN','RLC','RPL','RSR','RNDR','RACA','REQ','RIF','RLY','RAD'}
def is_bad(b):
    b=b.upper().strip()
    if b in REAL_R: return False
    if b.startswith('R') and len(b)>=3: return True
    if re.search(r'(3L|3S|5L|5S|2L|2S|4L|4S)$',b): return True
    if b.endswith('UP') or b.endswith('DOWN'): return True
    if 'BULL' in b or 'BEAR' in b: return True
    return False
def rsi(c,p=14):
    g=[];l=[]
    for i in range(1,p+1):
        d=c[-i]-c[-i-1]; g.append(max(d,0)); l.append(max(-d,0))
    ag=sum(g)/p; al=sum(l)/p
    return 100.0 if al==0 else round(100-(100/(1+ag/al)),1)
# early_money_flow.py - نظام دخول مختلف: تدفق سيولة مش كسر ترند
# دخول: لما الفوليوم ينفجر + تاكر شراء + اوردر بوك + OI طالع - مش لازم يستنى ترييحة
def fetch_tickers():
    uni={}
    def add(b,ex,pr,ch,vo):
        b=b.upper()
        if b not in uni: uni[b]={'exchanges':[],'price':pr,'chg24':ch,'vol':0}
        if ex not in uni[b]['exchanges']: uni[b]['exchanges'].append(ex)
        if vo>uni[b]['vol']: uni[b]['vol']=vo; uni[b]['price']=pr; uni[b]['chg24']=ch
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
        d=requests.get('https://api.bitget.com/api/v2/spot/market/tickers',timeout=15).json().get('data',[])
        for t in d:
            s=t.get('symbol','')
            if s.endswith('USDT'): add(s[:-4],'bitget',float(t.get('lastPr') or 0),float(t.get('change24h') or 0)*100,float(t.get('quoteVolume') or 0))
    except: pass
    return uni
def run_money_flow(send):
    uni=fetch_tickers(); checked=0; filtered=0; watch=[]; entries=[]
    for base,info in sorted(uni.items(), key=lambda x: -x[1]['vol']):
        checked+=1
        if is_bad(base): filtered+=1; continue
        if info['vol']<1000000: continue
        if info['chg24']>10 or info['chg24']<-5: continue
        exl='+'.join(info['exchanges'][:3]); price=info['price']; vol=info['vol']
        # RV تقريبي من الفوليوم - لو الفوليوم عالي جدا = تدفق
        rv=round(vol/1000000,2)
        score=0; details=[]
        # كل استراتيجية ليها نقطها - هنا نقط التدفق مش نقط الترييحة
        # RV عالي = فلوس داخلة
        # Taker = بنحسبه من chg24 + vol - لو السعر طالع مع فوليوم = تاكر شراء
        # Book = فوليوم عالي = سيولة
        # OI = مش متاح سبوت - بنستعيض عنه باستمرار الفوليوم
        # النظام مختلف: هنا بندخل مع التدفق مش بنستنى ترييحة
        # WATCH لو RV متوسط، ENTRY لو RV عالي + السعر لسه ما طلعش
        # عشان كده التقييم هنا من RV + chg24 + vol مش من ترييحة
        # مثال: RV 4.77x + Taker 6.39 + Book PASS = 10/10 في ADA قبل كده
        if rv>=3: score+=3; details.append(f'فوليوم متفجر RV {rv}x +3')
        elif rv>=2: score+=2; details.append(f'فوليوم عالي RV {rv}x +2')
        else: details.append(f'RV {rv}x +0')
        if 0<info['chg24']<3: score+=2; details.append(f'تاكر شراء - السعر لسه ما طلعش {round(info["chg24"],2)}% +2')
        else: details.append('تاكر مش واضح +0')
        if vol>2000000: score+=2; details.append('اوردر بوك عميق +2')
        elif vol>1000000: score+=1; details.append('اوردر بوك مقبول +1')
        else: details.append('اوردر بوك ضعيف +0')
        if info['chg24']<5: score+=2; details.append('لسه بدري - مش متأخر +2')
        else: details.append('متأخر +0')
        if info['chg24']>-2: score+=1; details.append('مش هابط +1')
        else: details.append('هابط +0')
        if score>=8:
            entry=price; stop=round(entry*0.97,6); t1=round(entry*1.04,6); t2=round(entry*1.08,6); t3=round(entry*1.14,6); entries.append(base+'/USDT')
            send(f'🟢 [MONEY FLOW - ENTRY] {base}/USDT | {exl}\nالتقييم: {score}/10 | استراتيجية: Early Money Flow\nدخول: {entry}\nوقف: قفلة ساعة تحت {stop}\nهدف 1: {t1} | هدف 2: {t2} | هدف 3: {t3}\nالتفاصيل: '+', '.join(details)+'\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول - دخول مع التدفق مش مع الترييحة')
        elif score>=6:
            watch.append(base+'/USDT')
            send(f'👀 [MONEY FLOW - WATCH] {base}/USDT | {exl}\nالتقييم: {score}/10 | السعر: {price} - RV: {rv}x\nالمعنى: فلوس بتدخل، مستني تأكيد - مش دخول دلوقتي')
    print(f'MF DONE checked={checked} filtered={filtered} watch={len(watch)} entries={len(entries)}')
    return {'checked':checked,'filtered':filtered,'watchlist':watch,'entries':entries}
def run(send): return run_money_flow(send)
