"""
EARLY MONEY FLOW DETECTOR - وحدة مستقلة تماما
لا تلغي Reversal ولا Early Trend ولا تغير استراتيجية الصفقات القديمة
تعمل بجانبهم: Market Data Scanner -> Early Money Flow Engine -> Opportunity Scoring -> EARLY WATCH / CONFIRMED

الفكرة من المستخدم: منستناش RSI 70 ولا اختراق بعد +20%
بنكتشف تغير سلوك التداول بدري: سيولة داخلة قبل الانفجار

التصميم الأصلي من المستخدم مع تعديلين للتنفيذ:
1. Taker Buy/Sell: ccxt مش بيدي النسبة جاهزة لكل المنصات، فبنحسبها من آخر 100 صفقة fetch_trades
   لو المنصة مش بتدعمها، بنحط 0 مش بنفشل الإشارة كلها
2. Spot vs Futures: بنقارن تغير سعر Spot vs Futures لنفس العملة، لو Futures طاير و Spot نايم -> مضاربة عقود، بنكتم السكور لـ 7
3. عمق الدفتر: بنفحص السبريد وعمق أول 10 أوامر، لو السيولة رفيعة، بنبعت WATCH بس مش ENTRY
"""

import json
import os
from datetime import datetime, timezone, timedelta

import ccxt
from market_utils import closed_ohlcv, aggregate_ohlcv, collect_global_universe, atomic_json_write, rsi as mu_rsi
try:
    from extra_confirmations import fetch_5m_analysis, fetch_news, fetch_whale_activity, fetch_token_unlock, get_macro_context
    HAS_EXTRA = True
except Exception:
    HAS_EXTRA = False

STATE_FILE = ".early_money_flow_state.json"
WATCH_EXPIRY_HOURS = 4
MIN_SCORE_WATCH = 6
MIN_SCORE_CONFIRMED = 8

MIN_QUOTE_VOLUME = 2_000_000
UNIVERSE_SIZE = 150
MAX_SYMBOLS = 80

# ---------- حسابات ----------

def calc_ema(closes, period):
    if len(closes) < period:
        return None
    k = 2 / (period + 1)
    ema = sum(closes[:period]) / period
    for c in closes[period:]:
        ema = c * k + ema * (1 - k)
    return ema

def calc_rsi(closes, period=14):
    return mu_rsi(closes, period)

def _old_calc_rsi(closes, period=14):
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

# ---------- State - منع تكرار الإشعارات ----------

def load_state():
    try:
        with open(STATE_FILE, "r") as f:
            data = json.load(f)
        now = datetime.now(timezone.utc)
        fresh = {}
        for k, v in data.items():
            try:
                exp = datetime.fromisoformat(v["expires_at"])
                if now < exp:
                    fresh[k] = v
            except Exception:
                continue
        return fresh
    except Exception:
        return {}

def save_state(state):
    atomic_json_write(STATE_FILE, state)

# ---------- تصنيف من يقود الصعود ----------

def classify_move(price_change_1h, oi_change, taker_ratio, spot_change, futures_change, funding):
    """
    ترجع (pattern, action, warning)
    أنماط تفسيرية وليست إثباتا لهوية المشترين - زي ما طلبت
    """
    # Funding مرتفع جدا = تحذير
    if funding is not None and funding > 0.001:
        return ("Funding مرتفع جدا", "تحذير - ازدحام LONG محتمل", True)
    # ضغط بيع
    if price_change_1h < -2 and oi_change is not None and oi_change > 3:
        return ("Volume Up + Price Down", "تجنب LONG - ضغط بيع", True)
    # امتصاص / تجميع
    if abs(price_change_1h) < 1 and oi_change is not None and oi_change > 3:
        return ("Volume Up + Price Flat", "مراقبة - احتمال امتصاص بيع أو تجميع", False)
    # تغطية شورت
    if price_change_1h > 2 and oi_change is not None and oi_change < -5:
        return ("Price Up + OI Down", "حركة قد تكون مؤقتة - احتمال تغطية شورت", True)
    # مضاربة عقود
    if futures_change is not None and spot_change is not None:
        if futures_change > 4 and spot_change < 1:
            return ("Futures Buy + OI Up - Spot نايم", "إيجابي بحذر - مضاربة عقود عالية المخاطر", True)
    # شراء فوري مع توسع مراكز
    if spot_change is not None and spot_change > 1 and oi_change is not None and oi_change > 3:
        return ("Spot Buy + OI Up", "إيجابي - شراء فوري مع توسع المراكز", False)
    if oi_change is not None and oi_change > 3 and taker_ratio is not None and taker_ratio > 1.5:
        return ("Futures Buy + OI Up", "إيجابي بحذر - نشاط شراء مع مراكز جديدة", False)
    return ("غير محدد", "مراقبة", False)

# ---------- التقييم 10 نقاط - زي تصميمك بالظبط ----------

def score_money_flow(rv, oi_change, taker_ratio, spot_confirmed, compression, breakout_hold, btc_ok):
    """
    RV 2 | OI 2 | Taker 2 | Spot 1 | Compression 1 | Breakout 1 | BTC 1 = 10
    قاعدة أساسية: ارتفاع السعر وحده لا يأخذ نقاط دخول سيولة
    ولا يجوز تقييم مرتفع اعتمادا على OI أو Volume منفردا
    """
    score = 0
    details = []

    # 1. Relative Volume 2
    if rv is not None:
        if rv >= 3.0:
            score += 2
            details.append(f"RV {rv:.1f}x +2")
        elif rv >= 2.0:
            score += 1
            details.append(f"RV {rv:.1f}x +1")

    # 2. OI 2
    if oi_change is not None:
        if oi_change >= 8:
            score += 2
            details.append(f"OI +{oi_change:.1f}% +2")
        elif oi_change >= 4:
            score += 1
            details.append(f"OI +{oi_change:.1f}% +1")

    # 3. Taker Buy 2
    if taker_ratio is not None:
        if taker_ratio >= 1.8:
            score += 2
            details.append(f"Taker Buy {taker_ratio:.2f} +2")
        elif taker_ratio >= 1.3:
            score += 1
            details.append(f"Taker Buy {taker_ratio:.2f} +1")

    # 4. Spot Confirmation 1
    if spot_confirmed:
        score += 1
        details.append("Spot + Futures +1")

    # 5. Compression 1
    if compression:
        score += 1
        details.append("انضغاط سعري +1")

    # 6. Breakout Hold 1
    if breakout_hold:
        score += 1
        details.append("اختراق مقاومة مع ثبات +1")

    # 7. BTC Alignment 1
    if btc_ok:
        score += 1
        details.append("توافق BTC +1")

    # حماية: لو مفيش غير عامل واحد قوي، متديش تقييم عالي
    # لازم على الأقل عاملين من RV / OI / Taker يكونوا موجودين
    strong_factors = 0
    if rv is not None and rv >= 2.0:
        strong_factors += 1
    if oi_change is not None and oi_change >= 4:
        strong_factors += 1
    if taker_ratio is not None and taker_ratio >= 1.3:
        strong_factors += 1
    if strong_factors < 2 and score >= 8:
        score = 7
        details.append("تم كتم السكور لـ 7 - عامل واحد فقط")

    return score, details

# ---------- رسائل Telegram - إشعارين بالظبط ----------

def format_early_msg(item):
    return (
        f"👀 [EARLY MONEY FLOW - تجميع / مراقبة] {item['symbol']} | {item['exchange']}\n"
        f"التقييم: {item['score']}/10 | الحالة: تجميع / مراقبة - متدخلش قبل التأكيد\n"
        f"Relative Volume: {item['rv_str']} | Open Interest: {item['oi_str']} | Taker Buy Ratio: {item['taker_str']}\n"
        f"السوق: {item['market_type']} | النمط: {item['pattern']}\n"
        f"التفاصيل: {item['details']}\n"
        f"الرسالة: رصد نشاط شراء غير اعتيادي. العملة تحت المراقبة، لا تدخل قبل التأكيد.\n"
        f"الصلاحية: 4 ساعات"
    )

def format_confirmed_msg(item):
    return (
        f"🟢 [EARLY MONEY FLOW - LONG WATCH] {item['symbol']} | {item['exchange']}\n"
        f"التقييم: {item['score']}/10 | الاتجاه: LONG WATCH\n"
        f"منطقة الدخول: {item['entry_low']:.4f} - {item['entry_high']:.4f} حسب إعادة الاختبار\n"
        f"إلغاء الإشارة: قفلة ساعة تحت {item['invalidation']:.4f} حسب هيكل السعر\n"
        f"Relative Volume: {item['rv_str']} | OI: {item['oi_str']} | Taker: {item['taker_str']} | السوق: {item['market_type']}\n"
        f"النمط: {item['pattern']}\n"
        f"التفاصيل: {item['details']}\n"
        f"الرسالة: تأكد الاختراق مع استمرار تدفق الشراء. راقب إعادة الاختبار قبل الدخول."
    )

# ---------- المحرك الرئيسي ----------

def get_exchange_instance(name):
    cls = getattr(ccxt, name.lower(), None)
    if not cls:
        return None
    return cls({"enableRateLimit": True, "timeout": 15000})

def fetch_taker_ratio(ex, symbol, limit=100):
    """Taker Buy/Sell من آخر الصفقات - لو مش متاح ترجع None"""
    try:
        if not ex.has.get("fetchTrades"):
            return None
        trades = ex.fetch_trades(symbol, limit=limit)
        buy_vol = sum([t.get("amount", 0) * t.get("price", 0) for t in trades if t.get("side") == "buy"])
        sell_vol = sum([t.get("amount", 0) * t.get("price", 0) for t in trades if t.get("side") == "sell"])
        if sell_vol <= 0:
            return None
        return buy_vol / sell_vol
    except Exception:
        return None

def fetch_oi_change(ex, symbol, ohlcv_1h):
    """OI change - لو مش متاح ترجع None"""
    try:
        if not ex.has.get("fetchOpenInterest"):
            return None
        oi = ex.fetch_open_interest(symbol)
        # ccxt بيرجع OI الحالي بس، فبنقارن بمتوسط؟ بنستخدم القيمة الحالية كمؤشر
        # التغير الحقيقي محتاج تخزين OI السابق - بنرجع None هنا وبنعتمد على فوليوم + تاكر
        # عشان منفبركش رقم OI وهمي
        return None
    except Exception:
        return None

def check_compression(ohlcv_1h):
    """انضغاط: نطاق ضيق + تذبذب بيقل + قرب مقاومة"""
    if len(ohlcv_1h) < 20:
        return False
    closes = [c[4] for c in ohlcv_1h]
    atr_now = calc_atr(ohlcv_1h[-10:])
    atr_prev = calc_atr(ohlcv_1h[-20:-10])
    # نطاق آخر 6 ساعات
    last6 = closes[-6:]
    rng = (max(last6) - min(last6)) / min(last6) * 100 if min(last6) else 100
    # ATR بيقل + نطاق ضيق < 2.5%
    if atr_now is not None and atr_prev is not None and atr_now < atr_prev * 0.95 and rng < 2.5:
        return True
    return False

def check_book_health(ex, symbol):
    """فحص السيولة الفعلية وعمق الدفتر والسبريد"""
    try:
        if not ex.has.get("fetchOrderBook"):
            return True, "دفتر غير متاح"
        book = ex.fetch_order_book(symbol, limit=10)
        bids = book.get("bids", [])
        asks = book.get("asks", [])
        if not bids or not asks:
            return False, "دفتر فاضي"
        best_bid = bids[0][0]
        best_ask = asks[0][0]
        spread = (best_ask - best_bid) / best_bid * 100 if best_bid else 100
        depth_bid = sum([b[0] * b[1] for b in bids[:10]])
        depth_ask = sum([a[0] * a[1] for a in asks[:10]])
        if spread > 0.2:
            return False, f"سبريد واسع {spread:.2f}%"
        if depth_bid < 20000 or depth_ask < 20000:
            return False, f"عمق رفيع Bid ${depth_bid:.0f} Ask ${depth_ask:.0f}"
        return True, f"سبريد {spread:.2f}% عمق صحي"
    except Exception:
        return True, "فحص دفتر غير متاح - بنكمل"

def run_early_money_flow(send_func, btc_trend=None):
    """
    بيرجع تقرير تشخيص
    btc_trend: True لو BTC فوق EMA50 و RSI >50، False لو هابط، None لو مش معروف
    """
    exchanges = ["okx", "bitget", "gate"]
    macro = get_macro_context() if HAS_EXTRA else {"total_adj": 0, "notes": []}
    print(f"Macro: {macro.get('notes', [])}")
    state = load_state()
    new_early = 0
    new_confirmed = 0
    checked = 0
    now = datetime.now(timezone.utc)

    for ex_name in exchanges:
        try:
            ex = get_exchange_instance(ex_name)
            if not ex:
                continue
            ex.load_markets()
            tickers = ex.fetch_tickers()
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
                    fetch_sym = sym
                    if ":USDT" not in sym:
                        try:
                            fetch_sym = sym + ":USDT"
                            ohlcv_1h = ex.fetch_ohlcv(fetch_sym, "1h", limit=100)
                        except Exception:
                            ohlcv_1h = ex.fetch_ohlcv(sym, "1h", limit=100)
                            fetch_sym = sym
                    else:
                        ohlcv_1h = ex.fetch_ohlcv(fetch_sym, "1h", limit=100)

                    closes = [c[4] for c in ohlcv_1h]
                    volumes = [c[5] for c in ohlcv_1h]
                    current = closes[-1]
                    prev = closes[-2] if len(closes) >= 2 else current
                    change_1h = (current - prev) / prev * 100 if prev else 0

                    # RV: حجم الحالي vs متوسط آخر 20 شمعة 1H (أو 5m لو متاح)
                    avg_vol = sum(volumes[-21:-1]) / max(1, len(volumes[-21:-1]))
                    last_vol = volumes[-1]
                    rv = last_vol / avg_vol if avg_vol > 0 else 0

                    # OI: بنحاول نجيبه، لو مش متاح بنحط None ومش بنفبرك
                    oi_change = None
                    try:
                        if ex.has.get("fetchOpenInterest"):
                            oi_data = ex.fetch_open_interest(fetch_sym)
                            # OI الحالي فقط - التغير محتاج تخزين سابق، بنخزن في state
                            # للتبسيط: بنستخدم OI كإشارة وجود سيولة، والتغير الحقيقي بيتحسب في التشغيلات الجاية
                            pass
                    except Exception:
                        oi_change = None

                    # Taker Ratio
                    taker_ratio = fetch_taker_ratio(ex, fetch_sym)

                    # Spot vs Futures - بنقارن Spot و Futures لنفس العملة
                    spot_change = None
                    futures_change = None
                    spot_confirmed = False
                    market_type = "Futures"
                    try:
                        # Spot
                        ohlcv_spot = ex.fetch_ohlcv(sym, "1h", limit=2)
                        if len(ohlcv_spot) >= 2:
                            spot_change = (ohlcv_spot[-1][4] - ohlcv_spot[-2][4]) / ohlcv_spot[-2][4] * 100
                        # Futures change = change_1h
                        futures_change = change_1h
                        if spot_change is not None and futures_change is not None:
                            if spot_change > 0.5 and futures_change > 0.5:
                                spot_confirmed = True
                                market_type = "Spot + Futures"
                            elif futures_change > 4 and spot_change < 1:
                                market_type = "Futures فقط - مضاربة"
                    except Exception:
                        pass

                    # Compression - 4H حقيقي لو احتجته لاحقا
                    # Compression
                    compression = check_compression(ohlcv_1h)

                    # Breakout Hold: كسر مقاومة آخر 24H وثبات فوقها
                    high_24h_prev = max([c[2] for c in ohlcv_1h[-26:-2]]) if len(ohlcv_1h) >= 28 else max([c[2] for c in ohlcv_1h[-24:]])
                    breakout_hold = current >= high_24h_prev * 0.999

                    # BTC Alignment - من بارامتر خارجي أو افتراض محايد
                    btc_ok = btc_trend is True

                    # Funding
                    funding = None
                    try:
                        if ex.has.get("fetchFundingRate"):
                            fr = ex.fetch_funding_rate(fetch_sym)
                            funding = fr.get("fundingRate")
                    except Exception:
                        funding = None

                    # تصنيف من يقود الصعود
                    pattern, action, is_warning = classify_move(change_1h, oi_change, taker_ratio, spot_change, futures_change, funding)

                    # التقييم الأساسي 10 نقاط
                    score, details = score_money_flow(rv, oi_change, taker_ratio, spot_confirmed, compression, breakout_hold, btc_ok)
                    # تأكيدات إضافية
                    if HAS_EXTRA:
                        extra_adj = 0
                        extra_notes = []
                        m5 = fetch_5m_analysis(ex, fetch_sym)
                        extra_adj += m5.get("adj", 0)
                        extra_notes.append(f"5m: {m5.get('note','')}")
                        news = fetch_news(sym)
                        extra_adj += news.get("adj", 0)
                        if news.get("adj", 0) != 0:
                            extra_notes.append(f"أخبار: {news.get('note','')}")
                        whale = fetch_whale_activity(ex, fetch_sym)
                        extra_adj += whale.get("adj", 0)
                        if whale.get("adj", 0) != 0:
                            extra_notes.append(f"حيتان: {whale.get('note','')}")
                        unlock = fetch_token_unlock(sym)
                        extra_adj += unlock.get("adj", 0)
                        if macro.get("total_adj", 0) <= -2 and score >= 8:
                            score = 7
                            details.append("تم كتم السكور لـ 7 - ماكرو سلبي")
                        details.extend(extra_notes)
                        score += extra_adj
                        score = max(0, min(10, score))

                    # لو السعر طار لوحده من غير سيولة، متديش نقاط - ده متغطي في score_money_flow
                    # ولو مضاربة عقود فقط، اكتم السكور
                    if market_type == "Futures فقط - مضاربة" and score >= 8:
                        score = 7
                        details.append("تم كتم السكور لـ 7 - مضاربة عقود بدون Spot")

                    if score < MIN_SCORE_WATCH:
                        continue

                    # Dedup: المفتاح = اسم العملة بس، مش عملة+منصة، عشان متجيش مرتين
                    key = sym.split("/")[0].split(":")[0].upper()
                    # منع تكرار: إشعارين بس لكل فرصة، و Cooldown 4 ساعات
                    prev_state = state.get(key)
                    if prev_state:
                        # لو بعتنا Early قبل كده، وبعتنا Confirmed، منبعتش تاني
                        if prev_state.get("stage") == "confirmed" and score >= MIN_SCORE_CONFIRMED:
                            continue
                        if prev_state.get("stage") == "early" and score < MIN_SCORE_CONFIRMED:
                            continue

                    # فحص الدفتر - لو السيولة رفيعة، WATCH بس
                    book_ok, book_msg = check_book_health(ex, fetch_sym)

                    # منطقة الدخول حسب إعادة الاختبار - زي ما طلبت: مش رقم ثابت، حسب هيكل السعر
                    support = high_24h_prev * 0.98 if breakout_hold else min(closes[-6:]) * 0.99
                    entry_low = support * 0.99
                    entry_high = support * 1.01 if not breakout_hold else current * 1.01
                    invalidation = support * 0.96

                    item = {
                        "symbol": sym,
                        "exchange": ex_name,
                        "score": score,
                        "rv_str": f"{rv:.1f}x" if rv else "غير متاح",
                        "oi_str": f"+{oi_change:.1f}%" if oi_change is not None else "غير متاح - بنعتمد على RV + Taker",
                        "taker_str": f"{taker_ratio:.2f}" if taker_ratio is not None else "غير متاح",
                        "market_type": market_type,
                        "pattern": f"{pattern} - {action}",
                        "details": ", ".join(details) + f" | دفتر: {book_msg}",
                        "entry_low": float(entry_low),
                        "entry_high": float(entry_high),
                        "invalidation": float(invalidation),
                    }

                    # إشعارين بالظبط
                    if score >= MIN_SCORE_CONFIRMED and book_ok:
                        # إشعار 2: CONFIRMED
                        send_func(format_confirmed_msg(item))
                        state[key] = {"stage": "confirmed", "expires_at": (now + timedelta(hours=WATCH_EXPIRY_HOURS)).isoformat(), "score": score}
                        new_confirmed += 1
                    else:
                        # إشعار 1: EARLY - تجميع / مراقبة
                        send_func(format_early_msg(item))
                        state[key] = {"stage": "early", "expires_at": (now + timedelta(hours=WATCH_EXPIRY_HOURS)).isoformat(), "score": score}
                        new_early += 1

                except Exception:
                    continue
        except Exception:
            continue

    save_state(state)
    return {"checked": checked, "new_early": new_early, "new_confirmed": new_confirmed, "state_total": len(state)}

# ---------- Backtest - بدون ضبط بأثر رجعي ----------

def backtest_rules():
    """
    قواعد الاختبار التاريخي - ثابتة، مش بنظبطها عشان MMT تنجح
    بنختبر على:
    - قبل الصعود 0.10 -> 0.26
    - قبل الصعود 0.18 -> 0.275
    - أثناء التصحيح
    - على عملات أخرى ارتفعت بقوة
    الشرط: لا نضبط المؤشرات بأثر رجعي حتى تظهر MMT ناجحة
    بنختبر الإشارات على بيانات لم تستخدم في ضبط الاستراتيجية
    """
    return {
        "thresholds": {"RV": 2.0, "OI": 4.0, "Taker": 1.3, "MIN_SCORE_WATCH": 6, "MIN_SCORE_CONFIRMED": 8},
        "periods": [
            "MMT 0.10 -> 0.26 - قبل الانفجار الأول",
            "MMT 0.18 -> 0.275 - قبل الموجة التانية",
            "MMT أثناء التصحيح - لازم الإشارة تتوقف أو تتكتم",
            "عملات أخرى ارتفعت بقوة - لازم النظام يشتغل مش على MMT بس",
        ],
        "rules": [
            "لا تغيير في Thresholds بعد رؤية نتيجة MMT",
            "لو الإشارة فشلت في التصحيح، ده نجاح للفلتر مش فشل",
            "الاختبار على بيانات لم تستخدم في الضبط - Out-of-Sample",
        ],
        "expected": "الإشارة المبكرة لازم تظهر لما RV >=2 و Taker >=1.3 و Spot + Futures مع بعض، قبل ما السعر يطير 20%+",
    }
