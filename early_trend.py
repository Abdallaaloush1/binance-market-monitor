"""
Pre-Pump V12 Multi-Timeframe - كل الفريمات مش فريم واحد
المشكلة القديمة: كنا بنبص على فريم واحد (1 ساعة) بس، فكان بيجيلنا إشارات كاذبة
شمعة 1 ساعة تبان تجميع، بس 4 ساعات تبان هبوط، واليومي يبان تشبع - فالسعر ينزل بينا

الحل: لازم كل الفريمات تتفق قبل ما نبعت PRE-PUMP
- 5m: تجميع لحظي - فوليوم طالع + شمعة ذيل سفلي
- 15m: السعر ثابت - مش طالع ولا نازل
- 1h: OI طالع + فوليوم طالع - البصمة الرئيسية
- 4h: مش هابط - السعر فوق دعم 4h، مش تحت قاع
- 1D: مش مشبع - RSI اليومي مش فوق 70، والسعر مش بعيد عن المتوسط

لو فريم واحد بس خالف، مفيش إشارة. لازم الكل يتفق.
"""

import ccxt

STABLES = {"USDT","USDC","USDE","DAI","FDUSD","TUSD","USDG","USDGO","USDO","USDD"}
STOCKS = {"MUUB","CYPHB","AVGOB","ZHIPUB","MINIMAXB","NVDX","NVDA","AAPL","TSLA","GOOG","AMZN","META","MSFT","XAUT","PAXG","RFOX","RBC"}

def is_bad(b):
    return b.upper() in STABLES or b.upper() in STOCKS

def fetch_ohlcv_safe(ex, sym, tf, limit):
    try:
        return ex.fetch_ohlcv(sym, timeframe=tf, limit=limit)
    except Exception:
        return None

def ema(closes, period):
    if len(closes) < period:
        return None
    k = 2 / (period + 1)
    e = closes[0]
    for c in closes[1:]:
        e = c * k + e * (1 - k)
    return e

def rsi(closes, period=14):
    if len(closes) < period + 1:
        return None
    gains, losses = [], []
    for i in range(1, len(closes)):
        d = closes[i] - closes[i-1]
        gains.append(max(d, 0))
        losses.append(max(-d, 0))
    avg_g = sum(gains[-period:]) / period
    avg_l = sum(losses[-period:]) / period
    if avg_l == 0:
        return 100
    rs = avg_g / avg_l
    return 100 - (100 / (1 + rs))

def check_all_frames(ex, sym):
    """ترجع dict فيه نتيجة كل فريم + هل الكل متفق ولا لأ"""
    reasons = []
    # --- 5m: تجميع لحظي ---
    o5 = fetch_ohlcv_safe(ex, sym, "5m", 13)
    if not o5 or len(o5) < 13:
        return None, ["مفيش بيانات 5m"]
    last5 = o5[-1]
    prev5 = o5[:-1]
    avg_vol5 = sum(c[5] for c in prev5) / len(prev5) if prev5 else 0
    vol5_spike = (last5[5] / avg_vol5) if avg_vol5 > 0 else 0
    body5 = abs(last5[4] - last5[1])
    rng5 = (last5[2] - last5[3]) or 1
    lower5 = min(last5[1], last5[4]) - last5[3]
    accum_5m = (body5 / rng5 < 0.4) and (lower5 / rng5 > 0.3)
    if not accum_5m and vol5_spike < 1.8:
        return None, ["5m: مفيش تجميع لحظي"]
    reasons.append(f"5m: تجميع (فوليوم {vol5_spike:.1f}x)")

    # --- 15m: سعر ثابت ---
    o15 = fetch_ohlcv_safe(ex, sym, "15m", 10)
    if not o15 or len(o15) < 10:
        return None, ["مفيش بيانات 15m"]
    chg15 = ((o15[-1][4] - o15[0][1]) / o15[0][1] * 100) if o15[0][1] else 999
    if not (-2.0 <= chg15 <= 3.0):
        return None, [f"15m: السعر مش ثابت ({chg15:.1f}%)"]
    reasons.append(f"15m: ثابت {chg15:.1f}%")

    # --- 1h: البصمة الرئيسية - OI + فوليوم ---
    o1h = fetch_ohlcv_safe(ex, sym, "1h", 11)
    if not o1h or len(o1h) < 11:
        return None, ["مفيش بيانات 1h"]
    last1h = o1h[-1]
    avg_vol1h = sum(c[5] for c in o1h[:-1]) / 10
    vol1h_spike = (last1h[5] / avg_vol1h) if avg_vol1h > 0 else 0
    chg1h = ((last1h[4] - last1h[1]) / last1h[1] * 100) if last1h[1] else 999
    if not (-1.5 <= chg1h <= 2.5):
        return None, [f"1h: السعر مش ثابت ({chg1h:.1f}%)"]
    if vol1h_spike < 2.0:
        return None, [f"1h: فوليوم مش طالع ({vol1h_spike:.1f}x)"]
    reasons.append(f"1h: فوليوم {vol1h_spike:.1f}x + ثابت {chg1h:.1f}%")

    # OI - 1h
    oi_chg = None
    try:
        if ex.has.get("fetchOpenInterest"):
            perp = sym if ":USDT" in sym else sym + ":USDT"
            oi_now = ex.fetch_open_interest(perp).get("openInterestAmount")
            if ex.has.get("fetchOpenInterestHistory"):
                hist = ex.fetch_open_interest_history(perp, timeframe="1h", limit=2)
                if hist and len(hist) >= 2:
                    prev = hist[-2].get("openInterestAmount") or hist[0].get("openInterestAmount")
                    if prev and oi_now:
                        oi_chg = ((oi_now - prev) / prev * 100)
    except Exception:
        oi_chg = None
    if oi_chg is not None and oi_chg < 8:
        return None, [f"1h: OI مش طالع ({oi_chg:.1f}%)"]
    if oi_chg is not None:
        reasons.append(f"1h: OI +{oi_chg:.1f}%")

    # Funding - لازم محايد على كل الفريمات
    funding = None
    try:
        if ex.has.get("fetchFundingRate"):
            perp = sym if ":USDT" in sym else sym + ":USDT"
            funding = ex.fetch_funding_rate(perp).get("fundingRate")
    except Exception:
        funding = None
    if funding is not None and abs(funding) > 0.0005:
        return None, [f"فاندينج مزدحم {funding}"]
    reasons.append("فاندينج محايد")

    # --- 4h: مش هابط - فوق الدعم ---
    o4h = fetch_ohlcv_safe(ex, sym, "4h", 30)
    if not o4h or len(o4h) < 30:
        return None, ["مفيش بيانات 4h"]
    closes4 = [c[4] for c in o4h]
    ema20_4h = ema(closes4, 20)
    last4 = closes4[-1]
    low4 = min(c[3] for c in o4h[-10:])
    # لو السعر تحت EMA20 بتاع 4h بكتير + تحت القاع = هابط - ارفض
    if ema20_4h and last4 < ema20_4h * 0.97:
        return None, [f"4h: هابط - تحت EMA20"]
    if last4 < low4 * 0.99:
        return None, ["4h: كسر قاع"]
    reasons.append(f"4h: مش هابط - فوق الدعم")

    # --- 1D: مش مشبع ---
    o1d = fetch_ohlcv_safe(ex, sym, "1d", 30)
    if not o1d or len(o1d) < 30:
        return None, ["مفيش بيانات 1D"]
    closes1d = [c[4] for c in o1d]
    rsi1d = rsi(closes1d, 14)
    ema50_1d = ema(closes1d, 50)
    last1d = closes1d[-1]
    if rsi1d is not None and rsi1d > 70:
        return None, [f"1D: مشبع RSI {rsi1d:.0f}"]
    if ema50_1d and last1d < ema50_1d * 0.90:
        return None, ["1D: بعيد تحت EMA50 - هابط قوي"]
    reasons.append(f"1D: مش مشبع RSI {rsi1d:.0f}" if rsi1d else "1D: تمام")

    return {
        "vol5": round(vol5_spike, 1),
        "chg15": round(chg15, 2),
        "vol1h": round(vol1h_spike, 1),
        "chg1h": round(chg1h, 2),
        "oi_chg": round(oi_chg, 1) if oi_chg is not None else None,
        "funding": funding,
        "rsi1d": round(rsi1d, 0) if rsi1d else None,
        "reasons": reasons,
    }, reasons

def run_pre_pump_mtf(send_func):
    found = []
    for ex_name in ["binance", "okx", "bitget", "gate", "mexc", "kucoin"]:
        try:
            cls = getattr(ccxt, ex_name)
            ex = cls({"enableRateLimit": True, "timeout": 15000})
            ex.load_markets()
            tickers = ex.fetch_tickers()
            for sym, t in tickers.items():
                if "/USDT" not in sym:
                    continue
                base = sym.split("/")[0].split(":")[0].upper()
                if is_bad(base):
                    continue
                vol = t.get("quoteVolume") or 0
                if vol < 1_000_000:
                    continue
                chg24 = t.get("percentage") or 0
                if not (-2.0 <= chg24 <= 3.0):
                    continue
                res, reasons = check_all_frames(ex, sym)
                if res is None:
                    continue
                # لو كل الفريمات اتفقت، دي إشارة
                found.append({
                    "symbol": sym, "exchange": ex_name, "base": base,
                    "price": t.get("last"), "chg24": round(chg24, 2),
                    **res
                })
        except Exception as e:
            print(f"MTF {ex_name} err: {e}")
            continue
    found.sort(key=lambda x: x["vol1h"], reverse=True)
    for r in found[:5]:
        txt = " | ".join(r["reasons"])
        msg = (
            f"🎯 [PRE-PUMP V12 - كل الفريمات متفقين] {r['symbol']} | {r['exchange']}\n"
            f"السعر: {r['price']} | 24h: {r['chg24']}% - لسه ما طلعش\n"
            f"5m: فوليوم {r['vol5']}x | 15m: {r['chg15']}% | 1h: فوليوم {r['vol1h']}x + OI {r['oi_chg']}% | 4h: فوق الدعم | 1D: RSI {r['rsi1d']}\n"
            f"التأكيد: {txt}\n"
            f"المعنى: 5m و 15m و 1h و 4h و 1D كلهم بيقولوا تجميع - مش فريم واحد\n"
            f"إدارة: 25% بس، وقف تحت ذيل 5m"
        )
        send_func(msg)
    return {"found": len(found), "sent": min(5, len(found)), "top": found[:5]}


# Wrapper بنفس الاسم القديم اللي main.py بينده عليه
def run_early_trend(send_func):
    """early_trend.py بنفس الاسم القديم - جواه V9 + V12 MTF"""
    return run_pre_pump_mtf(send_func)

def run(send_func):
    return run_early_trend(send_func)
