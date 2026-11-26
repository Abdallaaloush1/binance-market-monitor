"""
Reversal V2 - إصلاح أخطاء ZEC
الأخطاء اللي كانت في النسخة القديمة واتصلحت هنا:
1. الوقف ثابت 0.99 * Low = 2.1% فقط، في عملة بتتحرك 14% في اليوم زي ZEC -> الوقف ده نويز وهيتضرب في ساعة
   الحل: وقف على أساس ATR، ولو التذبذب عالي أوي بنكنسل العملة
2. مفيش فلتر ترند يومي - ZEC تحت 875-900 وتحت EMA200 اليومي وفي هبوط -50%، والبوت كان بيتجاهل ده
   الحل: لو السعر تحت EMA200 اليومي بنخصم نقطة وبنطلب تقييم أعلى
3. مفيش فلتر BTC ولا ماكرو لـ Reversal - Money Flow كان عنده، Reversal لا
   الحل: لو BTC هابط أو Fear <15 + Dominance >57 بنطلب تقييم 8 مش 7
4. نمط كنس السيولة كان سهل أوي - أي كنسة صغيرة بتاخد +2 من غير شمعة رفض
   الحل: كنس + شمعة رفض = +2، كنس لوحده = +1 بس
"""
import ccxt
from datetime import datetime, timezone
from market_utils import closed_ohlcv, aggregate_ohlcv, collect_global_universe, rsi as mu_rsi, ema as mu_ema

def calc_rsi(closes, period=14):
    return mu_rsi(closes, period)

def calc_atr(ohlcv, period=14):
    if len(ohlcv) < period + 1:
        return None
    trs = []
    for i in range(1, len(ohlcv)):
        h, l, pc = ohlcv[i][2], ohlcv[i][3], ohlcv[i-1][4]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    if len(trs) < period:
        return sum(trs) / len(trs) if trs else None
    return sum(trs[-period:]) / period

def is_rejection_candle(ohlcv):
    if len(ohlcv) < 2:
        return False
    o, h, l, c, v = ohlcv[-1]
    prev_o, prev_h, prev_l, prev_c, prev_v = ohlcv[-2]
    body = abs(c - o)
    lower_wick = min(o, c) - l
    upper_wick = h - max(o, c)
    if body > 0 and lower_wick > body * 2 and upper_wick < body * 0.5:
        return True
    if prev_c < prev_o and c > o and c > prev_o and o < prev_c:
        return True
    if c > o and lower_wick > body * 1.5:
        return True
    return False

def detect_pattern(ohlcv_1h):
    if len(ohlcv_1h) < 10:
        return None
    lows = [c[3] for c in ohlcv_1h[-10:]]
    closes = [c[4] for c in ohlcv_1h[-10:]]
    if lows[-1] < min(lows[:-1]) and closes[-1] > min(lows[:-1]):
        return "كنس سيولة"
    min1 = min(lows[:5]); min2 = min(lows[5:])
    if abs(min1 - min2) / min1 < 0.01:
        return "دبل بوتوم"
    if closes[-1] > closes[-3] > closes[-5]:
        return "استرجاع"
    return None

def analyze_reversal(symbol, exchange, ohlcv_1h, ohlcv_daily, ticker, funding, btc_ok=None, macro_adj=0):
    if len(ohlcv_1h) < 60:
        return None
    closes = [c[4] for c in ohlcv_1h]
    current = closes[-1]
    high_24 = max([c[2] for c in ohlcv_1h[-24:]])
    drop = (current - high_24) / high_24 * 100 if high_24 else 0
    if not (-15 <= drop <= -2):
        return None
    # --- فلتر التذبذب ATR - ده اللي كان بيخلي وقف ZEC يتضرب في ساعة ---
    atr = calc_atr(ohlcv_1h, 14)
    atr_pct = (atr / current * 100) if atr and current else 0
    if atr_pct > 5.0:
        # عملة بتتحرك أكتر من 5% في الساعة - وقف Reversal الضيق مش هينفع معاها
        return None
    rsi_1h = calc_rsi(closes, 14)
    ohlcv_4h = aggregate_ohlcv(ohlcv_1h, factor=4)
    closes_4h = [c[4] for c in ohlcv_4h]
    rsi_4h = calc_rsi(closes_4h, 14) if len(closes_4h) > 15 else 50
    score = 0; details = []
    if rsi_1h is not None and rsi_1h < 42:
        score += 2; details.append(f"RSI 1H {rsi_1h:.1f} +2")
    if rsi_4h is not None and rsi_4h < 48:
        score += 1; details.append(f"RSI 4H {rsi_4h:.1f} +1")
    if funding is not None and funding < 0.0001:
        score += 1; details.append(f"Funding {funding:.5f} +1")
    volumes = [c[5] for c in ohlcv_1h]
    avg_vol = sum(volumes[-20:-1]) / max(1, len(volumes[-20:-1]))
    if volumes[-1] > avg_vol:
        score += 2; details.append("فوليوم بيع عالي +2")
    # --- نمط + شمعة رفض ---
    pattern = detect_pattern(ohlcv_1h)
    has_rejection = is_rejection_candle(ohlcv_1h)
    if pattern and has_rejection:
        score += 2; details.append(f"نمط {pattern} + شمعة رفض تأكيد +2")
    elif pattern:
        score += 1; details.append(f"نمط {pattern} بدون شمعة رفض +1 فقط")
    else:
        details.append("بدون نمط كلاسيكي - التأكيد من RSI + فاندينج + فوليوم")
    # --- فلتر الترند اليومي ---
    if ohlcv_daily and len(ohlcv_daily) >= 50:
        d_closes = [c[4] for c in ohlcv_daily]
        ema200_d = mu_ema(d_closes, 200) if len(d_closes) >= 200 else mu_ema(d_closes, 50)
        if ema200_d and current < ema200_d:
            score -= 1; details.append(f"تحت EMA200 اليومي {ema200_d:.1f} - ترند هابط قوي -1")
    # --- فلتر BTC ---
    min_score = 7
    if btc_ok is False:
        min_score = 8; details.append("BTC هابط - بنطلب تقييم 8 مش 7")
    # --- فلتر ماكرو ---
    if macro_adj <= -2:
        min_score = 8; details.append("ماكرو سلبي (خوف شديد + Dominance عالي) - بنطلب تقييم 8 مش 7")
    # --- فلتر ATR عالي ---
    if atr_pct > 3.0:
        min_score = 8; details.append(f"ATR عالي {atr_pct:.1f}% - بنطلب تقييم 8 مش 7")
    if score < min_score:
        return None
    # --- وقف على أساس ATR مش 0.99 ثابت ---
    low = min([c[3] for c in ohlcv_1h[-10:]])
    if atr and atr_pct > 1.5:
        # وقف أوسع: Low - 0.5 * ATR
        stop = low - atr * 0.5
    else:
        stop = low * 0.99
    # لو الوقف قريب أوي من الدخول (أقل من 1.5%) وسعه شوية عشان النويز
    if (current - stop) / current * 100 < 1.5:
        stop = current - current * 0.02
    risk = current - stop
    if risk <= 0:
        return None
    tp1 = current + risk * 1.5; tp2 = current + risk * 3; tp3 = current + risk * 5
    return {"symbol": symbol, "exchange": exchange, "score": score, "entry": float(current), "stop": float(stop), "tp1": float(tp1), "tp2": float(tp2), "tp3": float(tp3), "details": ", ".join(details), "atr_pct": float(atr_pct), "min_score": min_score}

def format_reversal_msg(sig):
    return (
        f"🔄 [REVERSAL - ENTRY] {sig['symbol']} | {sig['exchange']}\n"
        f"التقييم: {sig['score']}/10 | استراتيجية: Reversal\n"
        f"دخول: {sig['entry']:.4f}\n"
        f"وقف: {sig['stop']:.4f} | ATR 1H: {sig.get('atr_pct',0):.1f}%\n"
        f"هدف 1: {sig['tp1']:.4f} | هدف 2: {sig['tp2']:.4f} | هدف 3: {sig['tp3']:.4f}\n"
        f"التفاصيل: {sig['details']}\n"
        f"إدارة: بيع 25% عند هدف 1 وانقل الوقف على الدخول، 50% عند هدف 2، 25% عند هدف 3"
    )

def _base_of(sym):
    return sym.split("/")[0].split(":")[0].upper()

def run_reversal(send_func, btc_ok=None, macro_adj=0):
    instances, mapped, total = collect_global_universe(["okx", "bitget", "gate"], min_quote_volume=5_000_000, limit=150)
    checked = 0; failed_1h = 0; new_signals = 0
    all_signals = []
    for ex_name, items in mapped.items():
        ex = instances.get(ex_name)
        if not ex:
            continue
        for sym, vol, ticker in items:
            checked += 1
            try:
                ohlcv = closed_ohlcv(ex, sym, "1h", limit=220)
                if len(ohlcv) < 60:
                    failed_1h += 1; continue
                # Daily للترند اليومي
                try:
                    ohlcv_daily = closed_ohlcv(ex, sym, "1d", limit=220)
                except Exception:
                    ohlcv_daily = []
                funding = None
                try:
                    if ex.has.get("fetchFundingRate"):
                        fr = ex.fetch_funding_rate(sym)
                        funding = fr.get("fundingRate")
                except Exception:
                    pass
                sig = analyze_reversal(sym, ex_name, ohlcv, ohlcv_daily, ticker, funding, btc_ok=btc_ok, macro_adj=macro_adj)
                if sig:
                    sig["_vol"] = float(vol or 0)
                    all_signals.append(sig)
                else:
                    failed_1h += 1
            except Exception:
                failed_1h += 1; continue
    best_by_base = {}
    for s in all_signals:
        b = _base_of(s["symbol"])
        if b not in best_by_base:
            best_by_base[b] = s
        else:
            prev = best_by_base[b]
            if (s["score"], s["_vol"]) > (prev["score"], prev["_vol"]):
                best_by_base[b] = s
    for s in best_by_base.values():
        s.pop("_vol", None)
        new_signals += 1
        send_func(format_reversal_msg(s))
    return {"checked": checked, "failed_1h": failed_1h, "new_signals": new_signals}
