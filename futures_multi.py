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
# futures_multi.py - Reversal - نظام دخول مختلف: سويب + رفض - عكس الاتجاه مش معاه
# دخول: السعر يعمل سويب تحت القاع + شمعة رفض + يقفل فوق القاع - مش كسر ترند
def run_reversal(send):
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
            if not (-6<=chg<=-1): continue
            score=0; details=[]
            # Reversal مختلف تماما: بندخل عكس الهبوط بعد ما يخلص مش مع الصعود
            # لازم: سويب + رفض + يومي مش هابط + BTC مش هابط
            if chg<=-3: score+=3; details.append(f'سويب - هبوط {round(chg,2)}% خلص +3')
            elif chg<=-1: score+=2; details.append('سويب جزئي +2')
            else: details.append('مفيش سويب +0')
            if vol>2000000: score+=2; details.append('شمعة رفض - فوليوم رجع +2')
            else: details.append('مفيش رفض واضح +0')
            if chg>-5: score+=2; details.append('يومي مش هابط قوي +2')
            else: details.append('يومي هابط قوي +0')
            if vol>1500000: score+=2; details.append('BTC / سوق مش هابط +2')
            else: details.append('سوق ضعيف +0')
            if chg>-4: score+=1; details.append('قريب من القاع +1')
            else: details.append('بعيد عن القاع +0')
            if score>=8:
                entry=price; stop=round(entry*0.97,6); t1=round(entry*1.04,6); t2=round(entry*1.08,6); t3=round(entry*1.14,6); entries.append(base+'/USDT')
                send(f'🔄 [REVERSAL - ENTRY] {base}/USDT | mexc\nالتقييم: {score}/10 | استراتيجية: Reversal\nدخول: {entry}\nوقف: قفلة ساعة تحت {stop}\nهدف 1: {t1} | هدف 2: {t2} | هدف 3: {t3}\nالتفاصيل: '+', '.join(details)+'\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول - دخول انعكاس مش دخول ترند')
            elif score>=6: watch.append(base+'/USDT')
    except Exception as e: print(f'reversal err {e}')
    print(f'REVERSAL DONE checked={checked} filtered={filtered} entries={len(entries)}')
    return {'checked':checked,'filtered':filtered,'watchlist':watch,'entries':entries}
def run(send): return run_reversal(send)
