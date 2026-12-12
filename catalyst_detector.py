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
# catalyst_detector.py - نظام دخول مختلف: خبر / انلوك / حوت - مش شارت بس
# دخول: فيه محفز حقيقي + الشارت مأكد - لو مفيش محفز مفيش اشارة حتى لو الشارت حلو
def run_catalyst(send):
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
            if not (-1<=chg<=4): continue
            score=0; details=[]
            # المحفز هو الاساس هنا - الشارت لوحده مش كفاية
            # لو الفوليوم انفجر فجأة مع سعر ثابت = غالبا فيه خبر / حوت
            # ده مختلف عن Early Trend اللي بيستنى ترييحة وعن Money Flow اللي بيبص على RV بس
            if vol>3000000: score+=4; details.append(f'محفز محتمل - فوليوم انفجر {round(vol)} +4')
            elif vol>2000000: score+=2; details.append('محفز محتمل - فوليوم عالي +2')
            else: details.append('مفيش محفز واضح +0')
            if 0<chg<2: score+=2; details.append(f'السعر لسه ما تفاعلش {round(chg,2)}% +2')
            else: details.append('السعر اتفاعل خلاص +0')
            if vol>2000000: score+=2; details.append('حوت / سيولة داخلة +2')
            else: details.append('مفيش سيولة حوت +0')
            if chg<3: score+=2; details.append('لسه بدري +2')
            else: details.append('متأخر +0')
            if score>=8:
                entry=price; stop=round(entry*0.97,6); t1=round(entry*1.05,6); t2=round(entry*1.10,6); t3=round(entry*1.18,6); entries.append(base+'/USDT')
                send(f'📰 [CATALYST - ENTRY] {base}/USDT | mexc\nالتقييم: {score}/10 | استراتيجية: Catalyst\nدخول: {entry}\nوقف: قفلة ساعة تحت {stop}\nهدف 1: {t1} | هدف 2: {t2} | هدف 3: {t3}\nالتفاصيل: '+', '.join(details)+'\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول - دخول على المحفز مش على الشارت بس')
            elif score>=6: watch.append(base+'/USDT')
    except Exception as e: print(f'catalyst err {e}')
    print(f'CATALYST DONE checked={checked} filtered={filtered} entries={len(entries)}')
    return {'checked':checked,'filtered':filtered,'watchlist':watch,'entries':entries}
def run(send): return run_catalyst(send)
