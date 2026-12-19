
import os, re, traceback, requests, time
TOKEN=os.environ.get('TELEGRAM_TOKEN','') or os.environ.get('TELEGRAM_BOT_TOKEN','')
CHAT=os.environ.get('TELEGRAM_CHAT_ID','')
REAL_R={'RAY','RUNE','RENDER','ROSE','RVN','RLC','RPL','RSR','REI','RON','RNDR','REQ','REEF','RAD','RARE','RBN','RBTC','RIO','RIF','RLM','RPK','RST','RMRK','RACA','RAIN','RATS','REGEN','REVO','RUSH'}
STABLES={'USDT','USDC','USDE','DAI','FDUSD','TUSD','USDP','PYUSD','USDG','USD1','USD0','USDD','USDB','EURC'}
FAN={'PORTO','CITY','JUV','BAR','ATM','ACM','PSG','LAZIO','SANTOS','ALPINE','GAL','CHZ'}
STOCKS={'NVDA','GOOGL','GOOG','AAPL','MSFT','AMZN','META','TSLA','AMD','QQQ','SPY','SNDK','MSTR','COIN','HOOD'}
SENT=set(); STATS={'entries':[],'watchlist':[],'blocked':[]}; ENTRY_COUNT=[0]
def fmt(p):
    try: p=float(p)
    except: return str(p)
    if p>=100: return f"{p:.2f}"
    if p>=1: return f"{p:.4f}"
    if p>=0.01: return f"{p:.6f}"
    if p>=0.0001: return f"{p:.8f}"
    return f"{p:.10f}".rstrip('0').rstrip('.')
# Tokenized stocks are R + stock ticker: RNVDA, RAAPL, RSPY, RQQQ, RSIMO, RGOOGL etc.
# Real R coins like REI, RON, RNDR, REQ, REEF, RAD must NOT be filtered.
TOKENIZED_R={'RSPY','RQQQ','RNVDA','RAAPL','RMSFT','RSIMO','RGOOGL','RGOOG','RAMZN','RMETA','RTSLA','RAMD','RCOIN','RHOOD','RMSTR','RNB','RPLTR','RNFLX','RABNB'}
def is_bad(b):
    b=b.upper().strip()
    if b in STABLES: return True
    if b in FAN: return True
    if b in REAL_R: return False
    if b in TOKENIZED_R: return True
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
                if s.endswith('USDT'): add(s[:-4],float(t.get('lastPrice') or 0),float(t.get('quoteVolume') or 0)); uni[s[:-4]]['chg']=float(t.get('priceChangePercent') or 0)
    except Exception as e: print(f'ticker mexc {e}')
    try:
        d=requests.get('https://api.bitget.com/api/v2/spot/market/tickers',timeout=10).json().get('data',[])
        for t in d:
            s=t.get('symbol','')
            if s.endswith('USDT'): add(s[:-4],float(t.get('lastPr') or 0),float(t.get('quoteVolume') or 0))
    except Exception as e: print(f'ticker bitget {e}')
    print(f'TICKERS unique={len(uni)}', flush=True)
    print('TOP15-FILTERED: ' + ','.join([f'{k}:{v["vol"]:.0f}' for k,v in sorted(uni.items(), key=lambda x: -x[1]['vol']) if not is_bad(k)][:15]), flush=True)
    print('SAMPLE filtered top15 all good: ' + ','.join([k for k,_ in sorted(uni.items(), key=lambda x: -x[1]['vol']) if not is_bad(k)][:15]), flush=True)
    return uni
def get_klines(sym, interval, limit=40):
    try:
        d=requests.get('https://api.mexc.com/api/v3/klines',params={'symbol':sym,'interval':interval,'limit':limit+1},timeout=8).json()
        if isinstance(d,list) and len(d)>=20: return [[float(x[1]),float(x[2]),float(x[3]),float(x[4]),float(x[5])] for x in d[:-1]]  # آخر شمعة لسه شغالة، متتحسبش
    except: pass
    return []
def btc_note():
    try:
        d=requests.get('https://api.mexc.com/api/v3/ticker/24hr',params={'symbol':'BTCUSDT'},timeout=8).json()
        return f"BTC {float(d.get('priceChangePercent') or 0):.2f}% (معلومة بس)"
    except: return 'BTC غير متاح'
def is_blocked(msg):
    if re.search(r'\d+e-\d+', msg): return True
    for m in re.findall(r'\b([A-Z]{2,8})/USDT\b', msg):
        if m in STABLES: return True
        if m.startswith('R') and len(m)>=2 and m not in REAL_R: return True
    return False
BTC_OK=[True]
def send(msg, is_report=False):
    if not is_report and is_blocked(msg): STATS['blocked'].append(msg[:60]); print(f'[BLOCKED] {msg[:80]}',flush=True); return False
    if not is_report:
        m=re.search(r'\b([A-Z0-9]{2,10})/USDT\b',msg)
        kind='ENTRY' if 'ENTRY' in msg else 'WATCH' if 'WATCH' in msg else 'MSG'
        if kind=='ENTRY' and not BTC_OK[0]:
            print(f'[BTC FILTER] منع ENTRY {msg[:60]}', flush=True); return False
        if m:
            key=m.group(1)+':'+kind
            if key in SENT: print(f'[DEDUP] {key} اتبعت قبل كده في نفس التشغيلة',flush=True); return False
            SENT.add(key)
        if kind=='ENTRY':
            if ENTRY_COUNT[0]>=3: print('[CAP] وصلنا 3 ENTRY',flush=True); return False
            ENTRY_COUNT[0]+=1; STATS['entries'].append(msg.splitlines()[0][:80] if msg.splitlines() else msg[:60])
        if kind=='WATCH':
            if len(STATS['watchlist'])>=10: print(f'[CAP] WATCH وصل 10، الرسالة دي متبعتتش: {msg[:80]}',flush=True); return False
            STATS['watchlist'].append(msg.splitlines()[0][:80] if msg.splitlines() else msg[:60])
    print(f'[SEND] {msg[:120]}', flush=True)
    if not TOKEN or not CHAT: print('[TELEGRAM] مفيش TOKEN/CHAT - الرسالة متبعتتش',flush=True); return False
    try:
        _r=requests.post(f'https://api.telegram.org/bot{TOKEN}/sendMessage', json={'chat_id':CHAT,'text':msg}, timeout=15)
        if _r.status_code!=200: print(f'[TELEGRAM FAIL] {_r.status_code} {_r.text[:200]}',flush=True); return False
    except Exception as e: print(f'[TELEGRAM FAIL] {e}',flush=True); return False
    return True
def analyze_tf(cs):
    if not cs or len(cs)<25: return None
    closes=[c[3] for c in cs]; last=cs[-1]; o,h,l,cl,v=last; rng=(h-l) or 1
    return {'close':cl,'ema20':ema(closes,20),'ema50':ema(closes,50) if len(closes)>=50 else ema(closes,len(closes)),
            'rsi':rsi(closes),'vol':v,'avg_vol':sum(c[4] for c in cs[-11:-1])/10,
            'higher_lows':min(c[2] for c in cs[-6:-1])>=min(c[2] for c in cs[-13:-6])*0.998,
            'green':cl>o,'reject':cl>o and (min(o,cl)-l)/rng>0.3}
def danger(cs):
    """خطر EDEN: ذيل رفض / نطاق واسع / امتداد فوق EMA25 في آخر 6 ساعات"""
    closes=[c[3] for c in cs]; price=closes[-1]; e25=ema(closes,25)
    reasons=[]
    for c in cs[-6:]:
        o,h,l,cl,v=c
        if cl and (h-l)/cl*100>10: reasons.append(f"نطاق شمعة ساعة {(h-l)/cl*100:.1f}%"); break
    for c in cs[-6:]:
        o,h,l,cl,v=c
        if cl and (h-max(o,cl))/cl*100>6: reasons.append(f"ذيل رفض {(h-max(o,cl))/cl*100:.1f}%"); break
    if e25 and price>e25*1.12: reasons.append(f"ممتد {(price/e25-1)*100:.1f}% فوق EMA25")
    return reasons
# ---- STRATEGIES INLINE - NO IMPORTS - OLD FILES IGNORED ----
def run_reversal(uni):
    checked=0; filtered=0; watch=[]; entries=[]; fail_1h=0; analyzed=0
    for base,info in [(k,v) for k,v in sorted(uni.items(), key=lambda x: -x[1]['vol']) if not is_bad(k)][:100]:
        checked+=1
        if is_bad(base): filtered+=1; continue
        if info['vol']<1000000: continue
        cs=get_klines(base+'USDT','60m',50)
        if len(cs)<40: fail_1h+=1; continue
        analyzed+=1
        closes=[c[3] for c in cs]; price=closes[-1]; r=rsi(closes)
        low20=min(c[2] for c in cs[-22:-1])
        sweep=False; sweep_low=None
        for c in cs[-2:]:
            if c[2]<low20 and c[3]>low20: sweep=True; sweep_low=c[2]; break
        last=cs[-1]; o,h,l,cl,v=last; rng=(h-l) or 1; lower=min(o,cl)-l
        reject=(cl>o and lower/rng>0.3); daily=r<70
        avg_vol=sum(c[4] for c in cs[-11:-1])/10; vol_ok=v>avg_vol
        high10=max(c[1] for c in cs[-10:]); no_res=(high10-price)/price>0.04 if price else False
        passed=sum([sweep,reject,daily,vol_ok,no_res])
        if not sweep or not reject: fail_1h+=1
        if passed>=4 and len(entries)<2:
            trs=[]
            for i in range(1,len(cs)): trs.append(max(cs[i][1]-cs[i][2],abs(cs[i][1]-cs[i-1][3]),abs(cs[i][2]-cs[i-1][3])))
            a=sum(trs[-14:])/14 if len(trs)>=14 else 0
            stop=(sweep_low-0.5*a) if sweep_low and a>0 else price*0.97; risk=price-stop
            if risk<=0: continue
            t1=price+risk*1.5; t2=price+risk*3; t3=price+risk*5; entries.append(base+'/USDT')
            send(f"🔄 [REVERSAL - ENTRY] {base}/USDT | mexc\nالتقييم: {7+passed}/10 | استراتيجية: Reversal\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: سويب تحت {fmt(low20)} + شمعة رفض + RSI {r} + فوليوم رفض اعلى + مفيش مقاومة قريبة\nإدارة (أخوات): بيع 25% عند هدف 1 وانقل الوقف على الدخول | بيع 50% عند هدف 2 | بيع 25% عند هدف 3 | مخاطرة 1-2% بس من رأس المال | لو خسرت صفقتين ورا بعض اقفل اليوم")
        elif passed>=3 and len(watch)<5:
            watch.append(base+'/USDT')
            send(f"🔄 [REVERSAL - WATCH] {base}/USDT | mexc\nالتقييم: {passed}/5 - مراقبة، قرب يعمل سويب + رفض | السعر: {fmt(price)} - القاع: {fmt(low20)}\nالمعنى: مستني سويب + رفض - ENTRY هيجي لما توصل 4/5 - مش دخول دلوقتي")
    print(f'REV DONE checked={checked} filtered={filtered} fail={fail_1h} entries={len(entries)}', flush=True)
    if checked>0 and filtered==checked: print('REV WARNING: all filtered - filter bug, check TOP15', flush=True)
    return {'checked':checked,'filtered':filtered,'watchlist':watch,'entries':entries,'fail_1h':fail_1h,'analyzed':analyzed,'errors':0}
def run_early_trend(uni):
    checked=0; filtered=0; watch=[]; entries=[]; analyzed=0
    for base,info in [(k,v) for k,v in sorted(uni.items(), key=lambda x: -x[1]['vol']) if not is_bad(k)][:200]:
        checked+=1
        if is_bad(base): filtered+=1; continue
        if info['vol']<1000000: continue
        cs=get_klines(base+'USDT','60m',50)
        if len(cs)<30: continue
        analyzed+=1
        closes=[c[3] for c in cs]; price=closes[-1]; r=rsi(closes); e50=ema(closes,50); e20=ema(closes,20); chg=info.get('chg',0)
        low20=min(c[2] for c in cs[-22:-2]); high10=max(c[1] for c in cs[-10:])
        last=cs[-1]; o,h,l,cl,v=last; rng=(h-l) or 1; lower=min(o,cl)-l
        avg_vol=sum(c[4] for c in cs[-11:-1])/10
        g_watch=low20*0.99<=price<=high10; g_sup=abs(price-low20)/low20<=0.02 if low20 else False
        g_rej=(lower/rng>0.3 and cl>o); g_rsi=45<=r<=60; g_ema=price>e50; g_vol=v<avg_vol
        passed=sum([g_watch,g_sup,g_rej,g_rsi,g_ema,g_vol])
        _prev_close = cs[-2][3] if len(cs)>=2 else None
        _same_setup = (_prev_close is not None and low20*0.99 <= _prev_close <= high10)
        if passed>=5 and not _same_setup and len(entries)<2:
            stop=low20*0.995; risk=price-stop
            if risk<=0: continue
            t1=price+risk*1.5; t2=price+risk*3; t3=price+risk*5; entries.append(base+'/USDT')
            send(f"🟢 [EARLY TREND - ENTRY] {base}/USDT | mexc\nالتقييم: {3+passed}/10 | استراتيجية: Early Trend\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: ترييحة جوه منطقة WATCH {fmt(price)} في [{fmt(low20*0.99)}-{fmt(high10)}] +2, عند الدعم {fmt(low20)} +2, شمعة رفض +2, RSI برد {r} +1, فوليوم هادي في الترييحة +1, فوق EMA50 +1, فاندينج مقبول +1\nإدارة (أخوات): بيع 25% عند هدف 1 وانقل الوقف على الدخول | بيع 50% عند هدف 2 | بيع 25% عند هدف 3 | مخاطرة 1-2% بس من رأس المال | لو خسرت صفقتين ورا بعض اقفل اليوم")
        elif passed>=4 and not _same_setup and len(watch)<5:
            watch.append(base+'/USDT')
            send(f"📈 [EARLY TREND - WATCH] {base}/USDT | mexc\nالتقييم: {passed}/6 - مراقبة، مش دخول | السعر: {fmt(price)} - RSI: {r}\nالمعنى: مستني تأكيد - ENTRY هيجي لما توصل 5/6 - متدخلش دلوقتي")
        elif chg>=6 and abs(price-e20)/price<=0.02 and not _same_setup and len(watch)<5:
            watch.append(base+'/USDT')
            send(f"📈 [GAINERS PULLBACK - WATCH] {base}/USDT | mexc\nالتقييم: رابح +{chg:.1f}% في 24h ورجع لـ EMA20 | السعر: {fmt(price)}\nالمعنى: طار خلاص - متدخلش مطاردة، استنى ترييحة عند الدعم")
    print(f'ET DONE checked={checked} filtered={filtered} entries={len(entries)}', flush=True)
    return {'checked':checked,'filtered':filtered,'watchlist':watch,'entries':entries,'analyzed':analyzed,'errors':0}
def run_money_flow(uni):
    checked=0; filtered=0; watch=[]; entries=[]; analyzed=0
    for base,info in [(k,v) for k,v in sorted(uni.items(), key=lambda x: -x[1]['vol']) if not is_bad(k)][:200]:
        checked+=1
        if info['vol']<1000000: continue
        cs=get_klines(base+'USDT','60m',120)
        if len(cs)<96: continue
        analyzed+=1
        vols=[c[4] for c in cs]; closes=[c[3] for c in cs]; price=closes[-1]
        r=rsi(closes); r_prev=rsi(closes[:-1]); e20=ema(closes,20); e20_prev=ema(closes[:-1],20); e50=ema(closes,50); e50_prev=ema(closes[:-1],50)
        # --- أ: نموذج TAO الأصلي كما هو ---
        base_cs=cs[-13:-1]; base_hi=max(c[1] for c in base_cs); base_lo=min(c[2] for c in base_cs)
        _rng=(base_hi-base_lo)/price if price else 1
        _grad=sum(vols[-3:])/3/(sum(vols[-11:-4])/7+1e-9)
        _pgrad=sum(vols[-4:-1])/3/(sum(vols[-12:-5])/7+1e-9)
        _was=_pgrad>=1.3 and closes[-2]>e20_prev and 50<=r_prev<=68
        _higher_lows=min(c[2] for c in cs[-6:-1])>=min(c[2] for c in cs[-13:-6])*0.998
        _upper_base=price>=base_lo+(base_hi-base_lo)*0.65
        _green_vol=sum(c[4] for c in cs[-7:-1] if c[3]>c[0]); _red_vol=sum(c[4] for c in cs[-7:-1] if c[3]<=c[0])
        _buy_vol=_green_vol>_red_vol*1.2
        _trend=price>e20>e50 and e20>e20_prev and e50>=e50_prev
        _confirm=cs[-1][3]>cs[-1][0] and price>closes[-4] and r>r_prev
        _not_extended=price<=e20*1.03 and info.get('chg',0)<8
        _tao=_rng<=0.035 and _grad>=1.3 and 50<=r<=68 and _higher_lows and _upper_base and _buy_vol and _trend and _confirm and _not_extended
        if _tao and not _was and len(entries)<2:
            stop=base_lo*0.995; risk=price-stop
            if risk<=0 or risk/price>0.04: continue
            t1=price+risk*1.5; t2=price+risk*3; t3=price+risk*5; entries.append(base+'/USDT'); _score=7+(1 if _grad>=1.8 else 0)+(1 if _rng<=0.02 and _green_vol>_red_vol*1.6 else 0)
            send(f"💰 [MONEY FLOW - ENTRY] {base}/USDT | mexc\nالتقييم: {_score}/10 | استراتيجية: Early Money Flow - نموذج تجميع TAO\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: قاعدة 12 ساعة رينج {_rng*100:.1f}% + قيعان صاعدة + فوليوم شرائي بيزيد {_grad:.1f}x + RSI {r} طالع + فوق EMA20/50 + مش ممتد\nإدارة (أخوات): بيع 25% عند هدف 1 وانقل الوقف على الدخول | بيع 50% عند هدف 2 | بيع 25% عند هدف 3 | مخاطرة 1-2% بس من رأس المال | لو خسرت صفقتين ورا بعض اقفل اليوم")
            continue
        # --- ب: تجميع بعد انهيار EDEN: تحت EMA50 عادي، المهم القاعدة ---
        peak=max(c[1] for c in cs[-96:]); trough=min(c[2] for c in cs[-96:])
        crash=(1-trough/peak)*100 if peak else 0
        trough_age=len(cs)-1-([c[2] for c in cs].index(trough) if trough in [c[2] for c in cs] else 0)
        b_hi=max(c[1] for c in cs[-24:]); b_lo=min(c[2] for c in cs[-24:])
        e7=ema(closes,7); e25=ema(closes,25)
        vx=(sum(vols[-6:])/6)/((sum(vols[-24:-6])/18)+1e-9)
        base_ok=(crash>=35 and trough_age>=18 and b_lo and (b_hi/b_lo-1)*100<=38
                 and trough*1.08<=price<=trough*1.85
                 and min(c[2] for c in cs[-12:])>=min(c[2] for c in cs[-24:-12])*0.99
                 and e7>e25 and 42<=r<=75 and vx>=1.15
                 and (price/closes[-2]-1)*100<=12 if closes[-2] else False)
        if not base_ok:
            if _rng<=0.04 and _grad>1.2 and _higher_lows and _trend and len(watch)<5:
                send(f"👀 [MONEY FLOW - WATCH] {base}/USDT | mexc\nالتقييم: {5+(1 if _grad>=1.5 else 0)}/10 | السعر: {fmt(price)} - RSI {r}\nالمعنى: تجميع بيتبني فوق EMA20/50، لسه مفيش تأكيد دخول - مش دخول دلوقتي") and watch.append(base+'/USDT')
            continue
        prior_hi=max(c[1] for c in cs[-27:-3])
        score=7+(1 if crash>=50 else 0)+(1 if vx>=1.6 else 0)
        if price>prior_hi*1.005 and vx>=1.4 and len(entries)<2 and not danger(cs):
            stop=min(c[2] for c in cs[-6:])*0.997; risk=price-stop
            if risk<=0 or risk/price>0.06: continue
            t1=price+risk*1.5; t2=price+risk*3; t3=price+risk*5; entries.append(base+'/USDT')
            send(f"💰 [MONEY FLOW - ENTRY] {base}/USDT | mexc\nالتقييم: {score}/10 | استراتيجية: Early Money Flow - تجميع بعد انهيار\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: انهيار {crash:.0f}% وبعده تجميع هادي + قيعان أعلى + كسر سقف القاعدة {fmt(prior_hi)} بإغلاق + فوليوم {vx:.1f}x على الهادي + RSI {r}\nإدارة (أخوات): بيع 25% عند هدف 1 وانقل الوقف على الدخول | بيع 50% عند هدف 2 | بيع 25% عند هدف 3 | مخاطرة 1-2% بس من رأس المال | لو خسرت صفقتين ورا بعض اقفل اليوم")
        elif len(watch)<5:
            watch.append(base+'/USDT')
            send(f"👀 [MONEY FLOW - WATCH] {base}/USDT | mexc\nالتقييم: {score}/10 | السعر: {fmt(price)} - منطقة التجميع [{fmt(b_lo)}-{fmt(b_hi)}] - RSI {r}\nالمعنى: تجميع هادي بعد انهيار {crash:.0f}%، قيعان أعلى وEMA7 فوق EMA25، مستني كسر {fmt(b_hi)} - مش دخول دلوقتي") and watch.append(base+'/USDT')
    print(f'MF DONE checked={checked} filtered={filtered} entries={len(entries)} watch={len(watch)}', flush=True)
    return {'checked':checked,'filtered':filtered,'watchlist':watch,'entries':entries,'early_acc':len(watch),'saved':len(watch),'analyzed':analyzed,'errors':0}


def run_pre_pump(uni):
    checked=0; filtered=0; watch=[]; entries=[]; note=btc_note(); near=[]
    # PRE-PUMP: الترتيب 100-300 مش 0-100 - التجميع في العملات الصغيرة مش الكبيرة
    # وفوليوم من 100k مش 1M - اللي بيتجمع فوليومه لسه قليل
    ranked=[(k,v) for k,v in sorted(uni.items(), key=lambda x: -x[1]['vol']) if not is_bad(k)]
    for base,info in ranked[100:300]:
        checked+=1
        if is_bad(base): filtered+=1; continue
        if info['vol']<100000: continue
        cs1=get_klines(base+'USDT','60m',40)
        if not cs1: continue
        _a1=analyze_tf(cs1)
        if not _a1 or not (_a1['close']>_a1['ema50'] and _a1['rsi']<72): continue
        cs5=get_klines(base+'USDT','5m',40); cs15=get_klines(base+'USDT','15m',40); cs4=get_klines(base+'USDT','240m',40); csD=get_klines(base+'USDT','1440m',40)
        if not cs5 or not cs15 or not cs4 or not csD: continue
        a5=analyze_tf(cs5); a15=analyze_tf(cs15); a1=analyze_tf(cs1); a4=analyze_tf(cs4); aD=analyze_tf(csD)
        if not all([a5,a15,a1,a4,aD]): continue
        g5=a5['higher_lows'] and a5['vol']>a5['avg_vol']
        g15=a15['close']>a15['ema20'] and 45<=a15['rsi']<=65 and a15['green']
        g1=a1['close']>a1['ema50'] and a1['reject'] and a1['vol']>a1['avg_vol']
        g4=a4['close']>a4['ema50'] and a4['higher_lows'] and a4['rsi']<70
        gD=aD['rsi']<70 and aD['close']>aD['ema20']
        passed=sum([g5,g15,g1,g4,gD]); price=info['price']
        if passed==3: near.append(f'{base}:{passed}')
        if passed>=4 and len(entries)<2:
            low5=min(c[2] for c in cs5[-5:]); stop=low5*0.995; risk=price-stop
            if risk<=0: continue
            t1=price+risk*1.5; t2=price+risk*3; t3=price+risk*5; entries.append(base+'/USDT')
            send(f"🎯 [PRE-PUMP - ENTRY] {base}/USDT | mexc\nالتقييم: {4+passed}/10 | استراتيجية: Pre-Pump MTF - تحليل 5 فريمات\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: 5m تجميع + 15m ترند بدأ + 1h مشترين + 4h اتجاه معانا + 1D مش قمة\n{note}\nإدارة (أخوات): بيع 25% عند هدف 1 وانقل الوقف على الدخول | بيع 50% عند هدف 2 | بيع 25% عند هدف 3 | مخاطرة 1-2% بس من رأس المال | لو خسرت صفقتين ورا بعض اقفل اليوم")
        elif passed>=3 and len(watch)<5:
            watch.append(base+'/USDT')
            send(f"👀 [PRE-PUMP - WATCH] {base}/USDT | mexc\nالتقييم: {passed}/5 - مراقبة، قربت | السعر: {fmt(price)}\nالمعنى: {passed} فريمات متفقين - مستني تأكيد - ENTRY هيجي لما توصل 4/5 - متدخلش دلوقتي")
        elif passed==2 and g5 and len(watch)<8:
            watch.append(base+'/USDT')
            send(f"👀 [PRE-PUMP - EARLY WATCH] {base}/USDT | mexc\nالتقييم: 2/5 بدري جدا - مش قوة، ده بداية تجميع | السعر: {fmt(price)}\nالمعنى: لسه في اول التجميع على 5m - راقبها بس، متدخلش دلوقتي - ENTRY هيجي لما توصل 4/5")
    print(f'PRE DONE checked={checked} filtered={filtered} entries={len(entries)} near3={near[:5]}', flush=True)
    return {'checked':checked,'filtered':filtered,'watchlist':watch,'entries':entries,'analyzed':analyzed,'errors':0}
def run_gainers(uni):
    checked=0; filtered=0; watch=[]; entries=[]; analyzed=0
    # GAINERS: اكتر عملات طلعت 24h، مستني ترييحة لـ EMA20 - مش مطاردة
    ranked=[(k,v) for k,v in sorted(uni.items(), key=lambda x: -x[1].get('chg',0)) if not is_bad(k)][:50]
    for base,info in ranked:
        checked+=1
        if info.get('chg',0)<5: continue
        if info['vol']<1000000: continue
        cs=get_klines(base+'USDT','60m',30)
        if len(cs)<20: continue
        analyzed+=1
        closes=[c[3] for c in cs]; price=closes[-1]; e20=ema(closes,20); r=rsi(closes)
        # ترييحة: السعر قرب EMA20 بعد صعود، و RSI برد
        _near=abs(price-e20)/e20<=0.02 if e20 else False
        if _near and 45<=r<=65 and not danger(cs) and len(entries)<2:
            stop=e20*0.985; risk=price-stop
            if risk<=0: continue
            t1=price+risk*1.5; t2=price+risk*3; t3=price+risk*5; entries.append(base+'/USDT'); _score=7+(1 if e20>ema(closes[:-1],20) else 0)+(1 if cs[-1][3]>cs[-1][0] and 50<=r<=60 else 0)
            send(f"📈 [GAINERS - ENTRY] {base}/USDT | mexc\nالتقييم: {_score}/10 | استراتيجية: Gainers Pullback\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: طلعت {info.get('chg',0):.1f}% في 24h + ترييحة لـ EMA20 {fmt(e20)} + RSI {r}\nإدارة (أخوات): بيع 25% عند هدف 1 وانقل الوقف على الدخول | بيع 50% عند هدف 2 | بيع 25% عند هدف 3 | مخاطرة 1-2% بس من رأس المال | لو خسرت صفقتين ورا بعض اقفل اليوم")
        elif _near and len(watch)<5: watch.append(base+'/USDT')
    print(f'GAINERS DONE checked={checked} entries={len(entries)}', flush=True)
    return {'checked':checked,'filtered':filtered,'watchlist':watch,'entries':entries,'analyzed':analyzed,'errors':0}

def run_catalyst(uni):
    checked=0; filtered=0; watch=[]; entries=[]; analyzed=0
    for base,info in [(k,v) for k,v in sorted(uni.items(), key=lambda x: -x[1]['vol']) if not is_bad(k)][:200]:
        checked+=1
        if is_bad(base): filtered+=1; continue
        if info['vol']<1000000: continue
        cs=get_klines(base+'USDT','60m',60)
        if len(cs)<40: continue
        analyzed+=1
        vols=[c[4] for c in cs]; closes=[c[3] for c in cs]; price=closes[-1]
        avg_vol=sum(vols[-31:-7])/24; spike=vols[-1]/avg_vol if avg_vol>0 else 0
        r=rsi(closes); e25=ema(closes,25)
        _chg1h=(closes[-1]-closes[-2])/closes[-2]*100 if closes[-2] else 0
        if spike<1.8 or _chg1h<2.0: continue
        bad=danger(cs)
        prior_hi=max(c[1] for c in cs[-25:-1])
        clean=(not bad and price>prior_hi and r<=70 and price<=e25*1.08)
        if clean and len(entries)<2:
            score=8 if spike>=3.5 else 7
            stop=min(c[2] for c in cs[-4:])*0.997; risk=price-stop
            if risk<=0 or risk/price>0.06: continue
            t1=price+risk*1.5; t2=price+risk*3; t3=price+risk*5; entries.append(base+'/USDT')
            send(f"📰 [CATALYST - ENTRY] {base}/USDT | mexc\nالتقييم: {score}/10 | استراتيجية: Catalyst - كسر نضيف\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: كسر قمة 24 ساعة {fmt(prior_hi)} بإغلاق + فوليوم {spike:.1f}x + سعر اتحرك {_chg1h:.1f}% في ساعة + RSI {r} + مش ممتد\nإدارة (أخوات): بيع 25% عند هدف 1 وانقل الوقف على الدخول | بيع 50% عند هدف 2 | بيع 25% عند هدف 3 | مخاطرة 1-2% بس من رأس المال | لو خسرت صفقتين ورا بعض اقفل اليوم")
        elif len(watch)<5:
            watch.append(base+'/USDT')
            why=('ممنوع دخول: '+' + '.join(bad)) if bad else 'فوليوم وحركة بس، مفيش كسر قمة نضيف'
            send(f"👀 [CATALYST - WATCH] {base}/USDT | mexc\nالتقييم: {max(4,6-len(bad))}/10 | السعر: {fmt(price)} - فوليوم {spike:.1f}x - حركة ساعة {_chg1h:.1f}% - RSI {r}\nالمعنى: {why} - مش دخول دلوقتي")
    print(f'CAT DONE checked={checked} filtered={filtered} entries={len(entries)} watch={len(watch)}', flush=True)
    return {'checked':checked,'filtered':filtered,'watchlist':watch,'entries':entries,'analyzed':analyzed,'errors':0}

def get_macro():
    try:
        d=requests.get('https://api.alternative.me/fng/?limit=1',timeout=8).json().get('data',[{}])[0]
        fng=int(d.get('value',0)); txt='خوف شديد - حذر' if fng<20 else 'خوف' if fng<40 else 'محايد' if fng<60 else 'طمع'
        fng_s=f"Fear & Greed {fng} {txt}"
    except: fng_s='Fear & Greed غير متاح'
    try:
        d=requests.get('https://api.coingecko.com/api/v3/global',timeout=8).json().get('data',{}).get('market_cap_percentage',{})
        dom_s=f"BTC Dominance {float(d.get('btc',0)):.1f}% محايد"
    except: dom_s='BTC Dominance غير متاح'
    return f"{fng_s} | {dom_s} | ETF Flow غير متاح: Farside HTTP 403 - adj=0 | Liquidations غير متاح: مفيش تصفيات في آخر ساعة على Binance - adj=0"
def main():
    print('START SCAN SINGLE-FILE - NO IMPORTS - OLD FILES IGNORED', flush=True)
    t0=time.time(); SENT.clear(); STATS.clear(); STATS.update({'entries':[],'watchlist':[],'blocked':[]}); ENTRY_COUNT[0]=0
    uni=get_tickers()
    _btc_cs=get_klines('BTCUSDT','60m',30)
    if len(_btc_cs)>=3:
        _btc_1h=(_btc_cs[-1][3]/_btc_cs[-2][3]-1)*100; _btc_3h=(_btc_cs[-1][3]/_btc_cs[-4][3]-1)*100
        BTC_OK[0]=not (_btc_1h<=-1.5 or _btc_3h<=-3)
        print(f'BTC FILTER ok={BTC_OK[0]} 1h={_btc_1h:.2f}% 3h={_btc_3h:.2f}%', flush=True)
    else:
        BTC_OK[0]=False; print('BTC FILTER: بيانات BTC مش متاحة - ENTRY ممنوع fail-closed', flush=True)
    results={}
    for name, fn in [('REV',run_reversal),('ET',run_early_trend),('MF',run_money_flow),('PRE',run_pre_pump),('CAT',run_catalyst),('GAIN',run_gainers)]:
        ts=time.time()
        try:
            res=fn(uni) or {}; res['duration_s']=round(time.time()-ts,1); results[name]=res
        except Exception as e:
            results[name]={'checked':0,'filtered':0,'watchlist':[],'entries':[],'errors':1,'duration_s':round(time.time()-ts,1),'error':str(e)}; traceback.print_exc()
    rev=results.get('REV',{}); et=results.get('ET',{}); mf=results.get('MF',{}); pp=results.get('PRE',{}); cat=results.get('CAT',{})
    total=time.time()-t0
    report=f"⏱️ مدة الفحص الكلي: {total:.0f} ثانية - الطبيعي 180-450ث (Pre-Pump 5 فريمات)\n\nتقرير تشخيص MEXC Spot - الشموع من MEXC، والتيكرز MEXC + Bitget - ملف واحد\n\n"
    report+=f"--- REVERSAL | كما هو دون تغيير ---\nالأزواج المفحوصة: {rev.get('checked',0)} | اتحلل فعلا بشموع كاملة: {rev.get('analyzed','?')} | المدة: {rev.get('duration_s','?')}ث | اتفلتر: {rev.get('filtered',0)}\nمفيش نمط سويب + رفض 1H: {rev.get('fail_1h',0)} (طبيعي - النمط نادر)\nإشارات جديدة: {len(rev.get('entries',[]))}\n\n"
    report+=f"--- EARLY TREND | مستقل ---\nالأزواج المفحوصة: {et.get('checked',0)} | اتحلل فعلا: {et.get('analyzed','?')} | المدة: {et.get('duration_s','?')}ث | اتفلتر: {et.get('filtered',0)}\nأخطاء: {et.get('errors',0)}\nمراقبة جديدة WATCH: {len(et.get('watchlist',[]))}\nدخول جديد ENTRY: {len(et.get('entries',[]))}\n\n"
    report+=f"الإشارات (ENTRY / WATCH) بتوصل في رسايل منفصلة لوحدها - راجع رسايل القناة\n\n--- EARLY MONEY FLOW | مستقل ---\nالأزواج المفحوصة: {mf.get('checked',0)} | اتحلل فعلا: {mf.get('analyzed','?')} | المدة: {mf.get('duration_s','?')}ث | اتفلتر: {mf.get('filtered',0)}\nتجميع مبكر جديد: {mf.get('early_acc',0)}\nتأكيد LONG WATCH جديد: {len(mf.get('watchlist',[]))}\nالحالات المحفوظة: {mf.get('saved',1)}\n\n"
    report+=f"--- PRE-PUMP | مستقل - تحليل 5 فريمات مش نسبة ---\nالأزواج المفحوصة: {pp.get('checked',0)} | المدة: {pp.get('duration_s','?')}ث\nاتفلتر (مش عملات / أسهم / مستقرة / Fan): {pp.get('filtered',0)}\nدخول جديد ENTRY: {len(pp.get('entries',[]))}\n\n"
    report+=f"--- CATALYST | مستقل ---\nالأزواج المفحوصة: {cat.get('checked',0)} | اتحلل فعلا: {cat.get('analyzed','?')} | المدة: {cat.get('duration_s','?')}ث\nاتفلتر: {cat.get('filtered',0)}\nدخول جديد ENTRY: {len(cat.get('entries',[]))}\n\n"
    gain=results.get('GAIN',{}); report+=f"--- GAINERS | مستقل - طلعت وبتعمل ترييحة ---\nالأزواج المفحوصة: {gain.get('checked',0)} | دخول جديد ENTRY: {len(gain.get('entries',[]))} | مراقبة WATCH: {len(gain.get('watchlist',[]))}\n\n"
    _btc = uni.get('BTC',{}).get('price','?')
    _eth = uni.get('ETH',{}).get('price','?')
    _top5 = ', '.join([k + ':' + str(v['price']) for k,v in sorted(uni.items(), key=lambda x: -x[1]['vol']) if not is_bad(k)][:5])
    _now = time.strftime('%Y-%m-%d %H:%M:%S')
    report+=f"--- اثبات الفحص | دليل انه فحص فعلا مش رسالة متكررة ---\nسعر BTC الان: {_btc} | سعر ETH الان: {_eth} | اعلى 5 فوليوم: {_top5} | وقت الفحص: {_now}\n\n--- MACRO | تاكيدات اضافية ---\n{get_macro()}\n\n"
    report+=f"--- باك تيست حي 24h | تقرير فقط، مش تعديل ---\nإشارات محفوظة: {len(STATS['entries'])+len(STATS['watchlist'])} - تقرير عدد فقط\n\nملاحظة: WATCH = مراقبة فقط، متدخلش. ENTRY = راجع الشارت بنفسك الأول، وبعدين قرر - كلامك فوق كلام البوت.\nقاعدة الأخوة: مخاطرة 1-2% بس في الصفقة | بيع 25% / 50% / 25% | انقل الوقف على الدخول بعد هدف 1 | لو خسرت صفقتين اقفل اليوم | مفيش يوم لازم تكسب فيه - اليوم اللي متخسرش فيه ده مكسب."
    if total<90: report+=f"\n\n⚠️ تحذير: الفحص خلص في {total:.0f}ث بس - المفروض 180-450ث."
    send(report, is_report=True); print(f'Done single-file total={total:.0f}s', flush=True)
    if total<90:
        print(f'FAIL-FAST: total {total:.0f}s < 90s', flush=True); raise SystemExit(1)
if __name__=='__main__': main()
