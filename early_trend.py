"""
Early Trend - نظام مستقل تماما عن Reversal
لا يعدل ولا يخفف فلاتر Reversal
مرحلتين: WATCH (مراقبة) -> ENTRY (دخول بعد التأكيد)
الجودة ثابتة: WATCH >= 6 / ENTRY >= 8
"""

import os
import json
import time
from datetime import datetime, timezone, timedelta

import ccxt

WATCHLIST_FILE = ".early_trend_watchlist.json"
WATCH_EXPIRY_HOURS = 4
WATCH_MIN_SCORE = 6
ENTRY_MIN_SCORE = 8

# فلاتر صارمة - لا تخفيف
MIN_QUOTE_VOLUME = 2_000_000  # 2M
UNIVERSE_SIZE = 150
MAX_SYMBOLS = 80
MAX_PUMP_24H = 50.0  # لو طارت اكتر من 50% في 24 ساعة -> متأخرين، استبعد
MAX_FUNDING = 0.001  # لو الفاندينج عالي اوي -> زحمة لونجات، استبعد
MIN_VOLUME_SPIKE = 2.0  # الفوليوم ضعف المتوسط


# ---------- حسابات فنية بدون مكتبات خارجية ----------

def calc_ema(closes, period):
    if len(closes) < period:
        return None
    k = 2 / (period + 1)
    ema = sum(closes[:period]) / period
    for c in closes[period:]:
        ema = c * k + ema * (1 - k)
    return ema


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


def is_rejection_candle(ohlcv):
    """شمعة رفض: هامر او ابتلاع صاعد او قفلة فوق الدعم بعد ذيل سفلي"""
    if len(ohlcv) < 2:
        return False
    o, h, l, c, v = ohlcv[-1]
    prev_o, prev_h, prev_l, prev_c, prev_v = ohlcv[-2]
    body = abs(c - o)
    lower_wick = min(o, c) - l
    upper_wick = h - max(o, c)
    # هامر
    if body > 0 and lower_wick > body * 2 and upper_wick < body * 0.5:
        return True
    # ابتلاع صاعد
    if prev_c < prev_o and c > o and c > prev_o and o < prev_c:
        return True
    # قفلة صاعدة قوية بعد ذيل
    if c > o and lower_wick > body * 1.5:
        return True
    return False


# ---------- Watchlist ----------

def load_watchlist():
    try:
        with open(WATCHLIST_FILE, "r") as f:
            data = json.load(f)
        # امسح المنتهي
        now = datetime.now(timezone.utc)
        fresh = []
        for w in data:
            exp = datetime.fromisoformat(w["expires_at"])
            if now < exp:
                fresh.append(w)
        return fresh
    except Exception:
        return []


def save_watchlist(watchlist):
    with open(WATCHLIST_FILE, "w") as f:
        json.dump(watchlist, f, indent=2)


def format_watch_msg(item, score_detail):
    return (
        f"👀 [EARLY TREND - WATCH] {item['symbol']} | {item['exchange']}\n"
        f"التقييم: {item['score']}/10 | مراقبة فقط - متدخلش\n"
        f"كسر: {item['breakout_price']:.4f} | السعر الحالي: {item['current_price']:.4f}\n"
        f"مستني ترييحة لـ: {item['entry_zone_low']:.4f} - {item['entry_zone_high']:.4f}\n"
        f"الإلغاء: قفلة ساعة تحت {item['invalidation']:.4f}\n"
        f"التفاصيل: {score_detail}\n"
        f"الصلاحية: 4 ساعات"
    )


def format_entry_msg(item, score_detail):
    return (
        f"🟢 [EARLY TREND - ENTRY] {item['symbol']} | {item['exchange']}\n"
        f"التقييم: {item['score']}/10 | استراتيجية: Early Trend\n"
        f"دخول: {item['entry_price']:.4f}\n"
        f"وقف: قفلة ساعة تحت {item['stop']:.4f}\n"
        f"هدف 1: {item['tp1']:.4f} | هدف 2: {item['tp2']:.4f} | هدف 3: {item['tp3']:.4f}\n"
        f"التفاصيل: {score_detail}\n"
        f"إدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول"
    )


def analyze_watch(symbol, exchange, ohlcv_1h, ticker, funding, oi_change):
    """
    مرحلة WATCH - هل العملة كسرت وبدأت ترند؟
    ترجع dict او None
    """
    if len(ohlcv_1h) < 60:
        return None
    closes = [c[4] for c in ohlcv_1h]
    volumes = [c[5] for c in ohlcv_1h]
    current = closes[-1]
    high_24h = max([c[2] for c in ohlcv_1h[-24:]])
    low_24h = min([c[3] for c in ohlcv_1h[-24:]])

    # استبعاد: طارت كتير اوي -> متأخرين
    change_24h = (current - closes[-24]) / closes[-24] * 100 if closes[-24] != 0 else 0
    if change_24h > MAX_PUMP_24H:
        return None
    if funding is not None and funding > MAX_FUNDING:
        return None

    ema50 = calc_ema(closes, 50)
    ema200 = calc_ema(closes, 200) if len(closes) >= 200 else calc_ema(closes, 50)
    rsi_1h = calc_rsi(closes, 14)
    # 4H تقريبي من 1H: كل 4 شموع
    closes_4h = closes[::4]
    rsi_4h = calc_rsi(closes_4h, 14) if len(closes_4h) > 15 else 55

    avg_vol = sum(volumes[-20:-1]) / max(1, len(volumes[-20:-1]))
    last_vol = volumes[-1]
    vol_spike = last_vol / avg_vol if avg_vol > 0 else 0

    score = 0
    details = []

    # 1. كسر قمة 24 ساعة +2
    if current >= high_24h * 0.999:
        score += 2
        details.append("كسر قمة 24H +2")
    # 2. فوق EMA50 +1
    if ema50 and current > ema50:
        score += 1
        details.append("فوق EMA50 +1")
    # 3. فوق EMA200 +1
    if ema200 and current > ema200:
        score += 1
        details.append("فوق EMA200 +1")
    # 4. فوليوم ضعف المتوسط +2
    if vol_spike >= MIN_VOLUME_SPIKE:
        score += 2
        details.append(f"فوليوم x{vol_spike:.1f} +2")
    # 5. RSI ساعة 55-65 +1 فقط - فوق 68 يبقى أوفر بوت ومش +1
    # الغلط القديم: كان بيدي +1 لـ RSI 70.1 وهو أوفر بوت، فكان بيطلع WATCH وهو ممتد
    if rsi_1h and 55 <= rsi_1h <= 65:
        score += 1
        details.append(f"RSI 1H {rsi_1h:.1f} +1")
    elif rsi_1h and rsi_1h > 68:
        details.append(f"RSI 1H {rsi_1h:.1f} أوفر بوت - مش +1")
    # 6. RSI اربع ساعات 50-65 +1
    if rsi_4h and 50 <= rsi_4h <= 65:
        score += 1
        details.append(f"RSI 4H {rsi_4h:.1f} +1")
    # 7. OI طالع +1
    if oi_change and oi_change > 5:
        score += 1
        details.append(f"OI +{oi_change:.1f}% +1")
    # 8. فاندينج موجب خفيف +1
    if funding is not None and 0 <= funding <= MAX_FUNDING:
        score += 1
        details.append(f"Funding {funding:.5f} +1")

    # إصلاح V2: لو مفيش فوليوم ولا OI، متعملش WATCH - هيبقى WATCH ميت
    # MTX كان جاي من غير فوليوم خالص، وده ليه الترييحة مجاتش
    if vol_spike < 1.2 and not (oi_change and oi_change > 5):
        # لو الفوليوم هادي، لازم يكون فيه سبب قوي تاني، وإلا WATCH ملهاش لازمة
        # نسمح بس لو السكور عالي جدا 7+ ومعاه RSI صحي
        if score < 7:
            return None

    if score < WATCH_MIN_SCORE:
        return None

    # إصلاح V2: منطقة الدخول = إعادة اختبار الكسر، مش قاع 24 ساعة
    # الغلط القديم: كان بيحسب الدعم = low_24h، فالترييحة كانت 18-20% وده مستحيل في 4 ساعات
    # الصح: الدعم = مستوى الكسر نفسه (prev_high) أو EMA25 لو قريب منه
    # prev_high = أعلى قمة قبل الشمعتين الأخيرتين (قبل الكسر)
    prev_high = max([c[2] for c in ohlcv_1h[-26:-2]]) if len(ohlcv_1h) >= 28 else high_24h
    breakout_level = prev_high
    ema25 = calc_ema(closes, 25)
    # الدعم = الكسر، أو EMA25 لو قريب من الكسر (في حدود 5% تحته)
    support = breakout_level * 0.98
    if ema25 and breakout_level * 0.95 <= ema25 <= breakout_level * 1.02:
        support = max(support, ema25 * 0.99)
    # منطقة الدخول: من الدعم لحد الكسر +1% - ترييحة 2-5% بس، مش 18%
    entry_low = support * 0.99
    entry_high = breakout_level * 1.01
    invalidation = support * 0.96

    now = datetime.now(timezone.utc)
    return {
        "symbol": symbol,
        "exchange": exchange,
        "score": score,
        "breakout_price": float(current),
        "current_price": float(current),
        "high": float(current),
        "entry_zone_low": float(entry_low),
        "entry_zone_high": float(entry_high),
        "invalidation": float(invalidation),
        "support": float(support),
        "created_at": now.isoformat(),
        "expires_at": (now + timedelta(hours=WATCH_EXPIRY_HOURS)).isoformat(),
        "details": ", ".join(details),
    }


def analyze_entry(watch, ohlcv_1h, ticker, funding):
    """
    مرحلة ENTRY - هل الترييحة حصلت والتأكيد اكتمل؟
    ترجع dict دخول او None
    """
    if len(ohlcv_1h) < 30:
        return None
    closes = [c[4] for c in ohlcv_1h]
    volumes = [c[5] for c in ohlcv_1h]
    current = closes[-1]
    high = watch["high"]
    support = watch["support"]

    # لو كسر الإلغاء -> الغي المراقبة
    if current < watch["invalidation"]:
        return {"cancel": True}

    # لو السعر لسه فوق القمة ومريحش -> لسه بدري
    pullback_pct = (high - current) / high * 100 if high > 0 else 0
    if pullback_pct < 3:
        return None

    score = 0
    details = []

    # إصلاح V2: ترييحة 2-6% +2 - الترييحة الكبيرة 12% كانت بتخلي الدخول مستحيل
    # والمنطقة الجديدة قريبة، فالترييحة 2-6% كفاية
    if 2 <= pullback_pct <= 6:
        score += 2
        details.append(f"ترييحة {pullback_pct:.1f}% +2")
    elif 1 <= pullback_pct < 2:
        score += 1
        details.append(f"ترييحة صغيرة {pullback_pct:.1f}% +1")
    elif pullback_pct > 8:
        # ترييحة كبيرة أوي = الكسر فشل، مش دخول
        return None

    # 2. قريب من الدعم (منطقة الكسر) +2 - الدعم الجديد قريب، فالمسافة لازم تكون صغيرة
    dist_support = abs(current - support) / support * 100 if support else 100
    if dist_support <= 3:
        score += 2
        details.append(f"عند الدعم {support:.4f} +2")
    elif dist_support <= 5:
        score += 1
        details.append(f"قريب من الدعم +1")
    else:
        # لسه بعيد عن الدعم - استنى الترييحة تكمل
        return None

    # 3. شمعة رفض +2
    if is_rejection_candle(ohlcv_1h):
        score += 2
        details.append("شمعة رفض +2")

    # 4. RSI برد 50-60 +1
    rsi_1h = calc_rsi(closes, 14)
    if rsi_1h and 50 <= rsi_1h <= 60:
        score += 1
        details.append(f"RSI برد {rsi_1h:.1f} +1")
    elif rsi_1h and 45 <= rsi_1h < 50:
        score += 0  # لسه مقبول بس مش +

    # 5. فوليوم الترييحة قليل +1
    avg_vol = sum(volumes[-20:-1]) / max(1, len(volumes[-20:-1]))
    if volumes[-1] < avg_vol * 1.2:
        score += 1
        details.append("فوليوم هادي في الترييحة +1")

    # 6. لسه فوق EMA50 +1
    ema50 = calc_ema(closes, 50)
    if ema50 and current > ema50:
        score += 1
        details.append("فوق EMA50 +1")

    # 7. فاندينج مش سخن +1
    if funding is not None and funding <= MAX_FUNDING:
        score += 1
        details.append("فاندينج مقبول +1")

    if score < ENTRY_MIN_SCORE:
        return None

    # اهداف Early Trend: على اساس المخاطرة
    stop = watch["invalidation"]
    risk = current - stop
    tp1 = current + risk * 1.5
    tp2 = current + risk * 3
    tp3 = current + risk * 5

    return {
        "symbol": watch["symbol"],
        "exchange": watch["exchange"],
        "score": score,
        "entry_price": float(current),
        "stop": float(stop),
        "tp1": float(tp1),
        "tp2": float(tp2),
        "tp3": float(tp3),
        "details": ", ".join(details),
    }



def detect_liquidity_burst(symbol, exchange, ohlcv_1h, ticker, funding, oi_change):
    """
    كاشف الانفجار بدري - LIQUIDITY BURST
    الفكرة: السيولة بتدخل الأول قبل السعر
    MMT مثال: الفوليوم انفجر من 229M لـ 700M قبل ما السعر يطلع من 0.18 لـ 0.26
    بنمسكها لما الفوليوم ينفجر والسعر لسه طالع 2-8% بس، مش بعد ما يطير 44%
    ترجع dict ENTRY أو None
    """
    if len(ohlcv_1h) < 30:
        return None
    closes = [c[4] for c in ohlcv_1h]
    volumes = [c[5] for c in ohlcv_1h]
    current = closes[-1]
    prev = closes[-2] if len(closes) >= 2 else current
    change_1h = (current - prev) / prev * 100 if prev else 0

    avg_vol = sum(volumes[-20:-1]) / max(1, len(volumes[-20:-1]))
    last_vol = volumes[-1]
    vol_spike = last_vol / avg_vol if avg_vol > 0 else 0
    rsi_1h = calc_rsi(closes, 14)

    # شروط الانفجار البدري - السيولة الأول
    # 1. فوليوم انفجر 2.5x على الأقل
    # 2. OI طالع 8%+ يعني فلوس جديدة داخلة، مش تصفية شورتات
    # 3. السعر لسه طالع 2-8% بس - لسه بدري، مش بعد الانفجار
    # 4. RSI صحي 50-65 - مش أوفر بوت
    # 5. Funding لسه هادي - اللونجات لسه مش زحمة
    if vol_spike < 2.5:
        return None
    if not (oi_change and oi_change > 8):
        # لو مفيش OI، لازم الفوليوم يكون انفجر جامد 4x عشان نعوض
        if vol_spike < 4.0:
            return None
    if not (2 <= change_1h <= 8):
        return None
    if not (rsi_1h and 50 <= rsi_1h <= 65):
        return None
    if funding is not None and funding > 0.0005:
        return None

    # الدعم = أقل سعر آخر 4 ساعات
    low_4h = min([c[3] for c in ohlcv_1h[-4:]])
    stop = low_4h * 0.98
    risk = current - stop
    if risk <= 0:
        return None
    tp1 = current + risk * 2
    tp2 = current + risk * 3.5
    tp3 = current + risk * 5

    details = f"سيولة دخلت بدري: فوليوم x{vol_spike:.1f}, OI +{oi_change:.1f}% لو متاح, سعر +{change_1h:.1f}% بس, RSI {rsi_1h:.1f}"
    return {
        "symbol": symbol,
        "exchange": exchange,
        "score": 8,
        "entry_price": float(current),
        "stop": float(stop),
        "tp1": float(tp1),
        "tp2": float(tp2),
        "tp3": float(tp3),
        "details": details,
        "kind": "LIQUIDITY_BURST",
    }


def format_liquidity_msg(item):
    return (
        f"💥 [LIQUIDITY BURST - ENTRY] {item['symbol']} | {item['exchange']}\n"
        f"التقييم: {item['score']}/10 | استراتيجية: Liquidity Burst - بداية انفجار\n"
        f"دخول: {item['entry_price']:.4f}\n"
        f"وقف: قفلة ساعة تحت {item['stop']:.4f}\n"
        f"هدف 1: {item['tp1']:.4f} | هدف 2: {item['tp2']:.4f} | هدف 3: {item['tp3']:.4f}\n"
        f"التفاصيل: {item['details']}\n"
        f"إدارة: بيع 25% عند هدف 1 وانقل الوقف على الدخول، 50% عند هدف 2، 25% عند هدف 3"
    )


def get_exchange_instance(name):
    name = name.lower()
    cls = getattr(ccxt, name, None)
    if not cls:
        return None
    ex = cls({"enableRateLimit": True, "timeout": 15000})
    return ex


def run_early_trend(send_func):
    """
    send_func(msg) -> يبعت للتليجرام
    ترجع تقرير تشخيص
    """
    exchanges = ["okx", "bitget", "gate"]
    watchlist = load_watchlist()
    existing = {(w["symbol"], w["exchange"]) for w in watchlist}

    new_watches = []
    new_entries = []
    checked = 0
    failed = 0

    for ex_name in exchanges:
        try:
            ex = get_exchange_instance(ex_name)
            if not ex:
                continue
            ex.load_markets()
            tickers = ex.fetch_tickers()
            # فلتر الفوليوم + USDT Perpetual
            candidates = []
            for sym, t in tickers.items():
                if "/USDT" not in sym:
                    continue
                vol = t.get("quoteVolume") or 0
                if vol < MIN_QUOTE_VOLUME:
                    continue
                candidates.append((sym, vol))
            candidates.sort(key=lambda x: x[1], reverse=True)
            candidates = candidates[:UNIVERSE_SIZE]

            for sym, vol in candidates[:MAX_SYMBOLS]:
                checked += 1
                try:
                    # حاول تجيب فيوتشر، لو مش موجود جيب سبوت
                    fetch_sym = sym
                    if ":USDT" not in sym:
                        # جرب perpetual
                        try:
                            fetch_sym = sym + ":USDT"
                            ohlcv = ex.fetch_ohlcv(fetch_sym, "1h", limit=100)
                        except Exception:
                            ohlcv = ex.fetch_ohlcv(sym, "1h", limit=100)
                            fetch_sym = sym
                    else:
                        ohlcv = ex.fetch_ohlcv(fetch_sym, "1h", limit=100)

                    ticker = tickers.get(sym, {})
                    funding = None
                    try:
                        # funding لو متاح
                        if ex.has.get("fetchFundingRate"):
                            fr = ex.fetch_funding_rate(fetch_sym)
                            funding = fr.get("fundingRate")
                    except Exception:
                        funding = None

                    oi_change = None  # ممكن تضيفه لاحقا من fetch_open_interest

                    key = (sym, ex_name)
                    # كاشف الانفجار بدري - قبل WATCH، عشان نمسك MMT من 0.18 مش من 0.26
                    # لو السيولة دخلت والسعر لسه بدري، ادخل على طول بدل ما تستنى ترييحة
                    if key not in existing:
                        burst = detect_liquidity_burst(sym, ex_name, ohlcv, ticker, funding, oi_change)
                        if burst:
                            send_func(format_liquidity_msg(burst))
                            new_entries.append(burst)
                            continue
                    # لو في المراقبة -> جرب دخول
                    watch_item = next((w for w in watchlist if (w["symbol"], w["exchange"]) == key), None)
                    if watch_item:
                        entry = analyze_entry(watch_item, ohlcv, ticker, funding)
                        if entry and entry.get("cancel"):
                            # الغي المراقبة
                            watchlist = [w for w in watchlist if (w["symbol"], w["exchange"]) != key]
                            continue
                        if entry:
                            new_entries.append(entry)
                            # شيل من المراقبة بعد الدخول
                            watchlist = [w for w in watchlist if (w["symbol"], w["exchange"]) != key]
                            send_func(format_entry_msg(entry, entry["details"]))
                        # حدث اعلى سعر في المراقبة
                        else:
                            closes = [c[4] for c in ohlcv]
                            if closes and closes[-1] > watch_item["high"]:
                                watch_item["high"] = float(closes[-1])
                        continue

                    # لو مش في المراقبة -> جرب Watch جديد
                    w = analyze_watch(sym, ex_name, ohlcv, ticker, funding, oi_change)
                    if w:
                        # متكررش نفس العملة
                        if key not in existing:
                            watchlist.append(w)
                            new_watches.append(w)
                            send_func(format_watch_msg(w, w["details"]))
                except Exception:
                    failed += 1
                    continue
        except Exception:
            failed += 1
            continue

    save_watchlist(watchlist)
    return {
        "checked": checked,
        "failed": failed,
        "watchlist_total": len(watchlist),
        "new_watches": len(new_watches),
        "new_entries": len(new_entries),
    }
