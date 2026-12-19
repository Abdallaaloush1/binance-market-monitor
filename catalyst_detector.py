
"""catalyst_detector.py - نفس الاسم ونفس الدوال
إصلاح EDEN 15 ديسمبر:
- ممنوع ENTRY بعد ذيل رفض كبير / شمعة ساعة نطاقها واسع / سعر ممتد فوق EMA25
- فوليوم + حركة لوحدهم سقفهم 6/10 WATCH، مش 9/10 ENTRY
- ENTRY بس بهيكل نضيف: إغلاق فوق قمة سابقة + فوليوم + RSI مش مشبع + مش ممتد
"""
import requests

BLOCKLIST = {"RIWF","RUE","RYSWY","RSIEGY","RSIMO","NVDX","RSPY","RQQQ","RNVDA","RAAPL","RMSFT","RTSLA","RGOOGL","RAMZN","RMETA","RAMD","RCOIN","RSPX","RVOO","RMUUB","RCYPHB","RZHIPUB","RAVGOB","RMINIMAXB","MUUB","CYPHB","ZHIPUB","AVGOB","MINIMAXB"}
REAL_R = {"RAY","RUNE","RENDER","ROSE","RVN","RLC","RPL","RSR","RNDR","RACA","RIO","RAD","REQ","RIF","RLY","RMRK","RSS3","RDT","RBN","RDNT"}

def is_tokenized(symbol, funding=None):
    if not symbol: return True
    base = symbol.split("/")[0].split(":")[0].strip().upper()
    if base in BLOCKLIST: return True
    if base in REAL_R: return False
    if base.startswith("R") and len(base) >= 4:
        if funding is None or str(funding) == "None":
            return True
    return False

def should_show(symbol, funding=None):
    if is_tokenized(symbol, funding):
        print(f"[CATALYST FILTER] إلغاء {symbol} - سهم متوكن")
        return False
    return True

def _ema(vals, n):
    k = 2/(n+1); e = vals[0]
    for v in vals[1:]: e = v*k + e*(1-k)
    return e

def _rsi(closes, n=14):
    if len(closes) <= n: return 50.0
    gains = losses = 0.0
    for i in range(-n, 0):
        d = closes[i] - closes[i-1]
        gains += max(d, 0); losses += max(-d, 0)
    if losses == 0: return 100.0
    rs = (gains/n) / (losses/n)
    return 100 - 100/(1+rs)

def evaluate_catalyst(candles):
    """candles: list of [ts,open,high,low,close,vol] مرتبة قديم->جديد، آخر شمعة مغلقة.
    بيرجع dict أو None. دي اللي اتختبرت على EDEN."""
    if len(candles) < 60: return None
    o = [c[1] for c in candles]; h = [c[2] for c in candles]
    l = [c[3] for c in candles]; cl = [c[4] for c in candles]; v = [c[5] for c in candles]
    price = cl[-1]
    if price <= 0: return None
    ema25 = _ema(cl[-60:], 25)
    extension = (price/ema25 - 1) * 100 if ema25 else 0
    # خطر EDEN: نطاق واسع أو ذيل رفض في آخر 6 ساعات
    ranges = [(h[i]-l[i])/cl[i]*100 if cl[i] else 0 for i in range(-6, 0)]
    max_range = max(ranges)
    wicks = [ (h[i]-max(o[i], cl[i]))/cl[i]*100 if cl[i] else 0 for i in range(-6, 0)]
    max_wick = max(wicks)
    avg_vol = sum(v[-31:-7]) / 24 if sum(v[-31:-7]) else 0  # قبل موجة الانفجار، مش جواها
    vx = v[-1]/avg_vol if avg_vol else 0
    move1h = (cl[-1]/cl[-2]-1)*100 if cl[-2] else 0
    rsi = _rsi(cl)
    danger = []
    if max_range > 10: danger.append(f"نطاق شمعة ساعة {max_range:.1f}%")
    if max_wick > 6: danger.append(f"ذيل رفض {max_wick:.1f}% في آخر 6 ساعات")
    if extension > 12: danger.append(f"ممتد {extension:.1f}% فوق EMA25")
    if rsi > 72: danger.append(f"RSI {rsi:.0f} مشبع")
    # إشارة اهتمام أصلاً؟
    if vx < 2.2 or move1h < 1.5:
        return None
    prior_high = max(h[-25:-1])
    clean_break = price > prior_high and not danger
    if danger:
        return {"action":"WATCH", "score":6, "price":price, "vx":round(vx,1),
                "move1h":round(move1h,2), "rsi":round(rsi,1),
                "reason":"ممنوع دخول: " + " + ".join(danger)}
    if clean_break and vx >= 2.5 and 50 <= rsi <= 70 and extension <= 8:
        score = 8 if vx >= 3.5 else 7
        stop = min(l[-4:]) * 0.997
        return {"action":"ENTRY", "score":score, "price":price, "vx":round(vx,1),
                "move1h":round(move1h,2), "rsi":round(rsi,1), "stop":stop,
                "t1":price*1.04, "t2":price*1.08, "t3":price*1.13,
                "reason":f"كسر قمة 24 ساعة بإغلاق + فوليوم {vx:.1f}x + مش ممتد ({extension:.1f}% فوق EMA25)"}
    return {"action":"WATCH", "score":6, "price":price, "vx":round(vx,1),
            "move1h":round(move1h,2), "rsi":round(rsi,1),
            "reason":"فوليوم وحركة بس، مفيش كسر هيكل نضيف - مش دخول"}

def _candles(sym):
    r = requests.get("https://api.bitget.com/api/v2/spot/market/candles",
                     params={"symbol":sym,"granularity":"1h","limit":"100"}, timeout=10)
    rows = r.json().get("data", []) or []
    out = []
    for x in rows:
        try: out.append([int(x[0]), float(x[1]), float(x[2]), float(x[3]), float(x[4]), float(x[5])])
        except Exception: pass
    out.sort(key=lambda z: z[0])
    return out[:-1]  # شمعات مغلقة بس، الشمعة الجارية متتحسبش

def run_catalyst(send):
    checked = filtered = 0; watchlist = []; entries = []; found = []
    try:
        tickers = requests.get("https://api.bitget.com/api/v2/spot/market/tickers", timeout=20).json().get("data", [])
        cands = []
        for t in tickers:
            sym = t.get("symbol","")
            if not sym.endswith("USDT"): continue
            base = sym[:-4]; checked += 1
            if is_tokenized(base): filtered += 1; continue
            try: vol = float(t.get("quoteVolume","0") or 0)
            except Exception: vol = 0
            if vol >= 2000000: cands.append((vol, sym, base))
        for vol, sym, base in sorted(cands, reverse=True)[:120]:
            try:
                sig = evaluate_catalyst(_candles(sym))
            except Exception:
                continue
            if sig: found.append((sig["score"], base, sig))
        # أعلى 3 بس في الساعة، عشان منغرقش تليجرام
        for score, base, s in sorted(found, reverse=True)[:3]:
            if s["action"] == "ENTRY":
                entries.append(f"{base}/USDT")
                msg = (f"📰 [CATALYST - ENTRY] {base}/USDT | bitget\n"
                       f"التقييم: {s['score']}/10 | استراتيجية: Catalyst - كسر نضيف\n"
                       f"دخول: {s['price']:.6g}\nوقف: قفلة ساعة تحت {s['stop']:.6g}\n"
                       f"هدف 1: {s['t1']:.6g} | هدف 2: {s['t2']:.6g} | هدف 3: {s['t3']:.6g}\n"
                       f"التفاصيل: {s['reason']} + RSI {s['rsi']}\n"
                       f"إدارة: بيع 25% عند هدف 1 وانقل الوقف على الدخول | بيع 50% عند هدف 2 | بيع 25% عند هدف 3")
            else:
                watchlist.append(f"{base}/USDT")
                msg = (f"👀 [CATALYST - WATCH] {base}/USDT | bitget\n"
                       f"التقييم: {s['score']}/10 | السعر: {s['price']:.6g} - فوليوم {s['vx']}x - حركة ساعة {s['move1h']}% - RSI {s['rsi']}\n"
                       f"المعنى: {s['reason']}")
            send(msg)
    except Exception as e:
        return {"checked":checked,"filtered":filtered,"watchlist":watchlist,"entries":entries,"skipped":str(e)}
    print(f"catalyst DONE: checked={checked} filtered={filtered} watch={len(watchlist)} entry={len(entries)}")
    return {"checked":checked,"filtered":filtered,"watchlist":watchlist,"entries":entries}

def run(send):
    return run_catalyst(send)
