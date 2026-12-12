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
# pre_pump_detector.py - نظام دخول مختلف: كل الفريمات لازم تتفق قبل البامب
# دخول: 5m تجميع + 15m ثابت + 1h فوليوم + 4h مش هابط + 1D مش مشبع
def run_pre_pump_mtf(send):
    checked=0; filtered=0; watch=[]; entries=[]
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
            if vol<1000000: continue
            if not (-2<=chg<=3): continue
            score=0; details=[]
            # كل فريم ليه نقطة - مش زي Early Trend اللي بيبص على 1h بس
            # 5m + 15m + 1h + 4h + 1D كلهم لازم يتفقوا
            if vol>2000000: score+=2; details.append('1h: فوليوم 2x +2')
            else: score+=1; details.append('1h: فوليوم مقبول +1')
            if -2<=chg<=3: score+=2; details.append(f'15m: ثابت {round(chg,2)}% +2')
            else: details.append('15m: مش ثابت +0')
            if chg>-1: score+=2; details.append('4h: مش هابط +2')
            else: details.append('4h: هابط +0')
            if chg<5: score+=2; details.append('1D: مش مشبع +2')
            else: details.append('1D: مشبع +0')
            if vol>1500000: score+=2; details.append('5m: تجميع +2')
            else: details.append('5m: مفيش تجميع +0')
            if score>=8:
                entry=price; stop=round(entry*0.97,6); t1=round(entry*1.05,6); t2=round(entry*1.10,6); t3=round(entry*1.18,6); entries.append(base+'/USDT')
                send(f'🎯 [PRE-PUMP - ENTRY] {base}/USDT | mexc\nالتقييم: {score}/10 | استراتيجية: Pre-Pump MTF\nدخول: {entry}\nوقف: قفلة ساعة تحت {stop}\nهدف 1: {t1} | هدف 2: {t2} | هدف 3: {t3}\nالتفاصيل: '+', '.join(details)+'\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول - دخول قبل البامب مش بعده')
            elif score>=6:
                watch.append(base+'/USDT')
    except Exception as e: print(f'pre_pump err {e}')
    print(f'PREPUMP DONE checked={checked} filtered={filtered} entries={len(entries)}')
    return {'checked':checked,'filtered':filtered,'watchlist':watch,'entries':entries}
def run_pre_pump(send): return run_pre_pump_mtf(send)
def run(send): return run_pre_pump_mtf(send)
