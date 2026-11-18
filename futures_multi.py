"""
Reversal - كما هو دون تغيير
فلاتر صارمة، الأنماط تأكيد بس مش شرط
لا يتم تخفيف أي شرط هنا
"""

import ccxt
from datetime import datetime, timezone


def calc_rsi(closes, period=14):
    if len(closes) < period + 1:
        return None
    gains, losses = [], []
    for i in range(1, period + 1):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0))
        losses.append(max(-diff, 0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    for i in range(period + 1, len(closes)):
        diff = closes[i] - closes[i - 1]
        avg_gain = (avg_gain * (period - 1) + max(diff, 0)) / period
        avg_loss = (avg_loss * (period - 1) + max(-diff, 0)) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def detect_pattern(ohlcv_1h):
    """تأكيد فقط +2، مش شرط"""
    if len(ohlcv_1h) < 10:
        return None
    lows = [c[3] for c in ohlcv_1h[-10:]]
    closes = [c[4] for c in ohlcv_1h[-10:]]
    # كنس سيولة: لو اقل من اللو السابق وبعدين قفل فوقه
    if lows[-1] < min(lows[:-1]) and closes[-1] > min(lows[:-1]):
        return "كنس سيولة"
    # دبل بوتوم: قاعين قريبين
    min1 = min(lows[:5])
    min2 = min(lows[5:])
    if abs(min1 - min2) / min1 < 0.01:
        return "دبل بوتوم"
    # استرجاع
    if closes[-1] > closes[-3] > closes[-5]:
        return "استرجاع"
    return None


def analyze_reversal(symbol, exchange, ohlcv_1h, ticker, funding):
    if len(ohlcv_1h) < 60:
        return None
    closes = [c[4] for c in ohlcv_1h]
    current = closes[-1]
    change_1h = (current - closes[-2]) / closes[-2] * 100 if closes[-2] else 0
    # لازم هبوط 2% لـ 15% في الحركة الأخيرة - شرط Reversal
    # نحسب من اعلى 24 ساعة
    high_24 = max([c[2] for c in ohlcv_1h[-24:]])
    drop = (current - high_24) / high_24 * 100 if high_24 else 0
    if not (-15 <= drop <= -2):
        return None

    rsi_1h = calc_rsi(closes, 14)
    closes_4h = closes[::4]
    rsi_4h = calc_rsi(closes_4h, 14) if len(closes_4h) > 15 else 50

    score = 0
    details = []

    if rsi_1h is not None and rsi_1h < 42:
        score += 2
        details.append(f"RSI 1H {rsi_1h:.1f} +2")
    if rsi_4h is not None and rsi_4h < 48:
        score += 1
        details.append(f"RSI 4H {rsi_4h:.1f} +1")
    if funding is not None and funding < 0.0001:
        score += 1
        details.append(f"Funding {funding:.5f} +1")
    # Taker + OI مبسط: لو الفوليوم عالي
    volumes = [c[5] for c in ohlcv_1h]
    avg_vol = sum(volumes[-20:-1]) / max(1, len(volumes[-20:-1]))
    if volumes[-1] > avg_vol:
        score += 2
        details.append("فوليوم بيع عالي +2")
    # OI - لو متاح هنحسبه بره، هنا نفترض +1 لو الفوليوم عالي جدا
    if volumes[-1] > avg_vol * 1.5:
        score += 1
        details.append("OI/فوليوم قوي +1")

    pattern = detect_pattern(ohlcv_1h)
    if pattern:
        score += 2
        details.append(f"نمط {pattern} تأكيد +2")
    else:
        details.append("بدون نمط كلاسيكي - التأكيد من RSI + فاندينج + فوليوم")

    if score < 7:
        return None

    # وقف واهداف Reversal
    low = min([c[3] for c in ohlcv_1h[-10:]])
    stop = low * 0.99
    risk = current - stop
    tp1 = current + risk * 1.5
    tp2 = current + risk * 3
    tp3 = current + risk * 5

    return {
        "symbol": symbol,
        "exchange": exchange,
        "score": score,
        "entry": float(current),
        "stop": float(stop),
        "tp1": float(tp1),
        "tp2": float(tp2),
        "tp3": float(tp3),
        "details": ", ".join(details),
    }


def format_reversal_msg(sig):
    return (
        f"🔄 [REVERSAL - ENTRY] {sig['symbol']} | {sig['exchange']}\n"
        f"التقييم: {sig['score']}/10 | استراتيجية: Reversal\n"
        f"دخول: {sig['entry']:.4f}\n"
        f"وقف: {sig['stop']:.4f}\n"
        f"هدف 1: {sig['tp1']:.4f} | هدف 2: {sig['tp2']:.4f} | هدف 3: {sig['tp3']:.4f}\n"
        f"التفاصيل: {sig['details']}\n"
        f"إدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول"
    )


def run_reversal(send_func):
    exchanges = ["okx", "bitget", "gate"]
    checked = 0
    failed_1h = 0
    new_signals = 0
    for ex_name in exchanges:
        try:
            cls = getattr(ccxt, ex_name)
            ex = cls({"enableRateLimit": True, "timeout": 15000})
            ex.load_markets()
            tickers = ex.fetch_tickers()
            cands = []
            for sym, t in tickers.items():
                if "/USDT" not in sym:
                    continue
                vol = t.get("quoteVolume") or 0
                if vol < 5_000_000:
                    continue
                cands.append((sym, vol))
            cands.sort(key=lambda x: x[1], reverse=True)
            for sym, vol in cands[:80]:
                checked += 1
                try:
                    fetch_sym = sym
                    try:
                        fetch_sym = sym + ":USDT"
                        ohlcv = ex.fetch_ohlcv(fetch_sym, "1h", limit=100)
                    except Exception:
                        ohlcv = ex.fetch_ohlcv(sym, "1h", limit=100)
                        fetch_sym = sym
                    funding = None
                    try:
                        if ex.has.get("fetchFundingRate"):
                            fr = ex.fetch_funding_rate(fetch_sym)
                            funding = fr.get("fundingRate")
                    except Exception:
                        pass
                    sig = analyze_reversal(sym, ex_name, ohlcv, tickers.get(sym, {}), funding)
                    if sig:
                        new_signals += 1
                        send_func(format_reversal_msg(sig))
                    else:
                        failed_1h += 1
                except Exception:
                    failed_1h += 1
                    continue
        except Exception:
            continue
    return {"checked": checked, "failed_1h": failed_1h, "new_signals": new_signals}
