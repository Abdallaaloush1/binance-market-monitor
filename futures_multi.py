"""
Reversal - كما هو دون تغيير في المنطق، مع إصلاحات المراجعة:
- لا OI وهمي: شلنا +1 اللي كان بيتحط لو الفوليوم >1.5x (كان بيفبرك OI)
- شموع مغلقة فقط + 4H حقيقي من aggregate
- Universe عالمي 150 من market_utils + فلترة أسهم/ستيبل من market_utils
"""
import ccxt
from datetime import datetime, timezone
from market_utils import closed_ohlcv, aggregate_ohlcv, collect_global_universe, rsi as mu_rsi

def calc_rsi(closes, period=14):
    return mu_rsi(closes, period)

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

def analyze_reversal(symbol, exchange, ohlcv_1h, ticker, funding):
    if len(ohlcv_1h) < 60:
        return None
    closes = [c[4] for c in ohlcv_1h]
    current = closes[-1]
    high_24 = max([c[2] for c in ohlcv_1h[-24:]])
    drop = (current - high_24) / high_24 * 100 if high_24 else 0
    if not (-15 <= drop <= -2):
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
    # OI الحقيقي بيتحسب بره، هنا مش بنفبرك نقطة
    pattern = detect_pattern(ohlcv_1h)
    if pattern:
        score += 2; details.append(f"نمط {pattern} تأكيد +2")
    else:
        details.append("بدون نمط كلاسيكي - التأكيد من RSI + فاندينج + فوليوم")
    if score < 7:
        return None
    low = min([c[3] for c in ohlcv_1h[-10:]])
    stop = low * 0.99
    risk = current - stop
    tp1 = current + risk * 1.5; tp2 = current + risk * 3; tp3 = current + risk * 5
    return {"symbol": symbol, "exchange": exchange, "score": score, "entry": float(current), "stop": float(stop), "tp1": float(tp1), "tp2": float(tp2), "tp3": float(tp3), "details": ", ".join(details)}

def format_reversal_msg(sig):
    return (
        f"🔄 [REVERSAL - ENTRY] {sig['symbol']} | {sig['exchange']}\n"
        f"التقييم: {sig['score']}/10 | استراتيجية: Reversal\n"
        f"دخول: {sig['entry']:.4f}\n"
        f"وقف: {sig['stop']:.4f}\n"
        f"هدف 1: {sig['tp1']:.4f} | هدف 2: {sig['tp2']:.4f} | هدف 3: {sig['tp3']:.4f}\n"
        f"التفاصيل: {sig['details']}\n"
        f"إدارة: بيع 25% عند هدف 1 وانقل الوقف على الدخول، 50% عند هدف 2، 25% عند هدف 3"
    )

def _base_of(sym):
    return sym.split("/")[0].split(":")[0].upper()

def run_reversal(send_func):
    instances, mapped, total = collect_global_universe(["okx", "bitget", "gate"], min_quote_volume=5_000_000, limit=150)
    checked = 0; failed_1h = 0; new_signals = 0
    all_signals = []  # نجمع الأول، ونبعت بعد Dedup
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
                funding = None
                try:
                    if ex.has.get("fetchFundingRate"):
                        fr = ex.fetch_funding_rate(sym)
                        funding = fr.get("fundingRate")
                except Exception:
                    pass
                sig = analyze_reversal(sym, ex_name, ohlcv, ticker, funding)
                if sig:
                    sig["_vol"] = float(vol or 0)
                    all_signals.append(sig)
                else:
                    failed_1h += 1
            except Exception:
                failed_1h += 1; continue
    # --- DEDUP: عملة واحدة = إشارة واحدة ---
    best_by_base = {}
    for s in all_signals:
        b = _base_of(s["symbol"])
        if b not in best_by_base:
            best_by_base[b] = s
        else:
            prev = best_by_base[b]
            # الأولوية: تقييم أعلى، لو متساوي فوليوم أعلى
            if (s["score"], s["_vol"]) > (prev["score"], prev["_vol"]):
                best_by_base[b] = s
    for s in best_by_base.values():
        s.pop("_vol", None)
        new_signals += 1
        send_func(format_reversal_msg(s))
    return {"checked": checked, "failed_1h": failed_1h, "new_signals": new_signals}
