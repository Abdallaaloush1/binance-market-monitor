"""Early Money Flow detector. Signals are informational; this module never places orders."""
import os, json
from datetime import datetime, timezone, timedelta
import ccxt
from market_utils import collect_global_universe, closed_ohlcv, atomic_json_write, ema, rsi

STATE_FILE = ".early_money_flow_state.json"
WATCH_EXPIRY_HOURS = 4
MIN_SCORE_WATCH = 6
MIN_SCORE_CONFIRMED = 8
MIN_QUOTE_VOLUME = 2_000_000
UNIVERSE_SIZE = 150
OI_MAX_AGE_HOURS = 2


def _now(): return datetime.now(timezone.utc)
def _load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f: data=json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception: return {}
def _save_state(state): atomic_json_write(STATE_FILE, state)

def calc_atr(rows, period=14):
    if len(rows)<period+1: return None
    tr=[]
    for i in range(1,len(rows)):
        h,l,pc=rows[i][2],rows[i][3],rows[i-1][4]
        tr.append(max(h-l,abs(h-pc),abs(l-pc)))
    return sum(tr[-period:])/period

def classify_move(price_change_1h, oi_change, taker_ratio, spot_change, futures_change, funding):
    if funding is not None and funding > .001: return "Funding مرتفع", "ازدحام LONG محتمل", True
    if price_change_1h < -2 and oi_change is not None and oi_change > 3: return "Price Down + OI Up", "ضغط بيع محتمل - تجنب LONG", True
    if abs(price_change_1h)<1 and oi_change is not None and oi_change>3: return "Price Flat + OI Up", "احتمال امتصاص/تجميع - يحتاج تأكيد", False
    if price_change_1h>2 and oi_change is not None and oi_change < -5: return "Price Up + OI Down", "احتمال تغطية شورت", True
    if futures_change is not None and spot_change is not None and futures_change>4 and spot_change<1: return "Futures Outperform Spot", "مضاربة عقود - مخاطرة مرتفعة", True
    if spot_change is not None and spot_change>1 and oi_change is not None and oi_change>3: return "Spot Up + OI Up", "شراء فوري مع توسع المراكز", False
    if oi_change is not None and oi_change>3 and taker_ratio is not None and taker_ratio>1.5: return "Taker Buy + OI Up", "نشاط شراء مع مراكز جديدة", False
    return "غير محدد", "مراقبة", False

def score_money_flow(rv, oi_change, taker_ratio, spot_confirmed, compression, breakout_hold, btc_ok):
    score=0; details=[]
    if rv is not None:
        if rv>=3: score+=2; details.append(f"RV {rv:.1f}x +2")
        elif rv>=2: score+=1; details.append(f"RV {rv:.1f}x +1")
    if oi_change is not None:
        if oi_change>=8: score+=2; details.append(f"OI +{oi_change:.1f}% +2")
        elif oi_change>=4: score+=1; details.append(f"OI +{oi_change:.1f}% +1")
    if taker_ratio is not None:
        if taker_ratio>=1.8: score+=2; details.append(f"Taker {taker_ratio:.2f} +2")
        elif taker_ratio>=1.3: score+=1; details.append(f"Taker {taker_ratio:.2f} +1")
    for ok,label in [(spot_confirmed,"Spot + Futures"),(compression,"Compression"),(breakout_hold,"Breakout hold"),(btc_ok,"BTC alignment")]:
        if ok: score+=1; details.append(label+" +1")
    strong=sum([rv is not None and rv>=2, oi_change is not None and oi_change>=4, taker_ratio is not None and taker_ratio>=1.3])
    if strong<2 and score>=MIN_SCORE_CONFIRMED:
        score=7; details.append("Score capped: أقل من عاملين سيولة قويين")
    return score,details

def _fetch_oi(ex,symbol,state,key,now):
    """Compare current OI with persisted prior observation; never fabricate a delta."""
    if not ex.has.get("fetchOpenInterest"): return None
    try:
        data=ex.fetch_open_interest(symbol)
        value=data.get("openInterestAmount") or data.get("openInterestValue") or data.get("openInterest")
        value=float(value)
        if value<=0: return None
        old=state.get("oi",{}).get(key)
        state.setdefault("oi",{})[key]={"value":value,"timestamp":now.isoformat()}
        if not old: return None
        old_time=datetime.fromisoformat(old["timestamp"])
        age=(now-old_time).total_seconds()/3600
        if age<=0 or age>OI_MAX_AGE_HOURS or float(old["value"])<=0: return None
        return (value/float(old["value"])-1)*100
    except Exception: return None

def _taker_ratio(ex,symbol,window_minutes=15):
    if not ex.has.get("fetchTrades"): return None
    try:
        since=ex.milliseconds()-window_minutes*60*1000
        trades=ex.fetch_trades(symbol,since=since,limit=1000)
        cutoff=ex.milliseconds()-window_minutes*60*1000
        buy=sell=0.0
        for t in trades:
            if t.get("timestamp") is None or t["timestamp"]<cutoff: continue
            cost=t.get("cost")
            if cost is None: cost=float(t.get("amount") or 0)*float(t.get("price") or 0)
            if t.get("side")=="buy": buy+=float(cost or 0)
            elif t.get("side")=="sell": sell+=float(cost or 0)
        return buy/sell if buy>0 and sell>0 else None
    except Exception: return None

def _market_symbol(ex,base,kind):
    matches=[]
    for s,m in (ex.markets or {}).items():
        if m.get("base")==base and m.get("quote")=="USDT" and m.get("active") is not False:
            if kind=="spot" and m.get("spot"): matches.append(s)
            if kind=="swap" and m.get("swap"): matches.append(s)
    return matches[0] if matches else None

def _change_1h(ex,symbol):
    try:
        rows=closed_ohlcv(ex,symbol,"1h",limit=3)
        if len(rows)<2 or rows[-2][4]<=0: return None
        return (rows[-1][4]/rows[-2][4]-1)*100
    except Exception: return None

def check_compression(rows):
    if len(rows)<22: return False
    a=calc_atr(rows[-11:]); b=calc_atr(rows[-21:-10])
    cs=[x[4] for x in rows[-6:]]
    return bool(a and b and a<b*.95 and min(cs)>0 and (max(cs)-min(cs))/min(cs)*100<2.5)

def check_book_health(ex,symbol):
    if not ex.has.get("fetchOrderBook"): return None,"دفتر الأوامر غير مدعوم"
    try:
        book=ex.fetch_order_book(symbol,limit=20); bids=book.get("bids") or []; asks=book.get("asks") or []
        if not bids or not asks: return False,"دفتر فارغ/غير مكتمل"
        mid=(bids[0][0]+asks[0][0])/2
        spread=(asks[0][0]-bids[0][0])/mid*100 if mid else 100
        db=sum(p*q for p,q in bids[:10]); da=sum(p*q for p,q in asks[:10])
        if spread>.2: return False,f"سبريد {spread:.2f}%"
        if db<20000 or da<20000: return False,f"عمق ضعيف Bid ${db:.0f} Ask ${da:.0f}"
        return True,f"سبريد {spread:.2f}% وعمق مناسب"
    except Exception as e: return None,f"تعذر التحقق من الدفتر: {type(e).__name__}"

def _format(item,confirmed=False):
    if confirmed:
        return (f"🟢 [EARLY MONEY FLOW - CONFIRMED WATCH] {item['symbol']} | {item['exchange']}\nالتقييم: {item['score']}/10 | مراقبة LONG وليست أمر دخول\n"
                f"السعر المرجعي: {item['price']:.8g} | مقاومة مرجعية: {item['resistance']:.8g}\nإلغاء المتابعة: إغلاق ساعة تحت {item['invalidation']:.8g}\n"
                f"RV: {item['rv']} | OI: {item['oi']} | Taker: {item['taker']}\nالنمط: {item['pattern']}\n{item['details']}\nتحقق من إعادة الاختبار يدويًا قبل أي قرار.")
    return (f"👀 [EARLY MONEY FLOW - EARLY WATCH] {item['symbol']} | {item['exchange']}\nالتقييم: {item['score']}/10 | مراقبة فقط\n"
            f"RV: {item['rv']} | OI: {item['oi']} | Taker: {item['taker']}\nالنمط: {item['pattern']}\n{item['details']}\nلا تعتبر هذه الرسالة توصية دخول.")

def run_early_money_flow(send_func,btc_trend=None):
    now=_now(); state=_load_state(); state.setdefault("oi",{})
    exchanges,markets,universe_count=collect_global_universe(["okx","bitget","gate"],MIN_QUOTE_VOLUME,UNIVERSE_SIZE)
    checked=early=confirmed=failed=0
    for name,ex in exchanges.items():
        for sym,vol,ticker in markets.get(name,[]):
            checked+=1
            try:
                market=ex.market(sym); base=market.get("base")
                swap=_market_symbol(ex,base,"swap")
                spot=_market_symbol(ex,base,"spot")
                # Analyze derivatives only when a real swap market exists; do not silently relabel spot as futures.
                analysis_symbol=swap or spot
                if not analysis_symbol: continue
                rows=closed_ohlcv(ex,analysis_symbol,"1h",limit=80)
                rows5=closed_ohlcv(ex,analysis_symbol,"5m",limit=80)
                if len(rows)<30 or len(rows5)<25: continue
                closes=[x[4] for x in rows]
                price=rows5[-1][4]
                prior=closes[-2]
                change=(closes[-1]/prior-1)*100 if prior else 0
                # Relative volume is measured on the latest CLOSED 5m candle, so the 5m scheduler has value.
                vols5=[x[5] for x in rows5]
                baseline=sum(vols5[-21:-1])/20 if len(vols5)>=21 else 0
                rv=vols5[-1]/baseline if baseline>0 else None
                key=f"{name}|{analysis_symbol}"
                oi=_fetch_oi(ex,analysis_symbol,state,key,now) if swap else None
                taker=_taker_ratio(ex,analysis_symbol) if swap else None
                spot_change=_change_1h(ex,spot) if spot else None
                futures_change=_change_1h(ex,swap) if swap else None
                spot_confirmed=bool(spot_change is not None and futures_change is not None and spot_change>.5 and futures_change>.5)
                market_type="Spot + Perpetual" if spot_confirmed else ("Perpetual" if swap else "Spot only")
                funding=None
                if swap and ex.has.get("fetchFundingRate"):
                    try: funding=ex.fetch_funding_rate(swap).get("fundingRate")
                    except Exception: pass
                pattern,action,warning=classify_move(change,oi,taker,spot_change,futures_change,funding)
                compression=check_compression(rows)
                resistance=max(x[2] for x in rows5[-13:-1])
                # Hold requires two completed 5m closes above prior 60m resistance.
                breakout=bool(len(rows5)>=13 and rows5[-1][4]>resistance and rows5[-2][4]>resistance)
                btc_ok=btc_trend is True
                score,details=score_money_flow(rv,oi,taker,spot_confirmed,compression,breakout,btc_ok)
                if warning: score=min(score,5); details.append("تم تعطيل التأكيد بسبب تحذير تدفق/تمويل")
                if market_type=="Spot only": score=min(score,7); details.append("Spot فقط: لا تأكيد عقود")
                if score<MIN_SCORE_WATCH: continue
                book_ok,book_msg=check_book_health(ex,analysis_symbol)
                if book_ok is not True: details.append("الدفتر غير مؤكد: "+book_msg)
                invalidation=min(x[3] for x in rows[-6:])
                item={"symbol":sym,"exchange":name,"score":score,"price":price,"resistance":resistance,"invalidation":invalidation,
                      "rv":f"{rv:.2f}x" if rv is not None else "N/A","oi":f"{oi:+.2f}%" if oi is not None else "N/A",
                      "taker":f"{taker:.2f}" if taker is not None else "N/A","pattern":f"{pattern} — {action}","details":" | ".join(details+[book_msg])}
                old=state.get("signals",{}).get(key,{})
                old_stage=old.get("stage")
                if old_stage=="confirmed": continue
                if old_stage=="early" and score<MIN_SCORE_CONFIRMED: continue
                if score>=MIN_SCORE_CONFIRMED and book_ok is True and swap:
                    send_func(_format(item,True)); state.setdefault("signals",{})[key]={"stage":"confirmed","expires_at":(now+timedelta(hours=WATCH_EXPIRY_HOURS)).isoformat()}; confirmed+=1
                elif old_stage is None:
                    send_func(_format(item,False)); state.setdefault("signals",{})[key]={"stage":"early","expires_at":(now+timedelta(hours=WATCH_EXPIRY_HOURS)).isoformat()}; early+=1
            except Exception as e:
                failed+=1; print(f"MoneyFlow {name} {sym}: {type(e).__name__}: {e}")
    # Expire signal cooldowns and retain OI snapshots for a maximum age of 48h.
    signals=state.get("signals",{})
    for key,value in list(signals.items()):
        try:
            if now>=datetime.fromisoformat(value["expires_at"]): del signals[key]
        except Exception: del signals[key]
    for key,value in list(state["oi"].items()):
        try:
            if now-datetime.fromisoformat(value["timestamp"])>timedelta(hours=48): del state["oi"][key]
        except Exception: del state["oi"][key]
    _save_state(state)
    return {"checked":checked,"new_early":early,"new_confirmed":confirmed,"failed":failed,"universe":universe_count,"state_total":len(signals)}
