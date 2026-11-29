"""
EARLY MONEY FLOW DETECTOR - independent module
- Does not modify Reversal or Early Trend.
- Scans the globally most liquid crypto USDT assets, then analyzes perpetual swaps.
- Uses closed candles, a fixed 15-minute taker window, persisted OI samples,
  strict order-book validation, and reason-specific diagnostics.
- Keeps the existing score thresholds and the two-stage EARLY -> CONFIRMED flow.
"""
from __future__ import annotations

import json
import math
import os
import time
from collections import Counter
from datetime import datetime, timezone, timedelta

import ccxt
from market_utils import (
    closed_ohlcv,
    atomic_json_write,
    rsi as mu_rsi,
    is_crypto_usdt_market,
)

try:
    from extra_confirmations import (
        fetch_5m_analysis,
        fetch_news,
        fetch_whale_activity,
        get_macro_context,
    )
    HAS_EXTRA = True
except Exception as exc:
    print(f"Money Flow optional confirmations unavailable: {type(exc).__name__}: {exc}")
    HAS_EXTRA = False

STATE_FILE = ".early_money_flow_state.json"
OI_STATE_FILE = ".oi_state.json"
WATCH_EXPIRY_HOURS = 4
MIN_SCORE_WATCH = 6
MIN_SCORE_CONFIRMED = 8
MIN_QUOTE_VOLUME = 500_000  # FIX: كان 2M وبيفلتر بزيادة في سوق خوف، 500k بيرجع 193 زي قبل
UNIVERSE_SIZE = 150             # distinct base assets globally
MAX_SYMBOLS_PER_EXCHANGE = 80   # request/runtime guard; not a change to score rules
TAKER_WINDOW_MS = 15 * 60 * 1000
TAKER_TRADE_LIMIT = 500
OI_MIN_SAMPLE_AGE_MINUTES = 15
OI_MAX_SAMPLE_AGE_HOURS = 6
BOOK_SPREAD_MAX_PCT = 0.20
BOOK_MIN_DEPTH_USDT = 20_000


def _now_ms(ex=None):
    try:
        return int(ex.milliseconds()) if ex else int(datetime.now(timezone.utc).timestamp() * 1000)
    except Exception:
        return int(datetime.now(timezone.utc).timestamp() * 1000)


def _safe_float(value):
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None


def calc_ema(closes, period):
    if len(closes) < period:
        return None
    k = 2 / (period + 1)
    value = sum(closes[:period]) / period
    for close in closes[period:]:
        value = close * k + value * (1 - k)
    return value


def calc_rsi(closes, period=14):
    return mu_rsi(closes, period)


def calc_atr(ohlcv, period=14):
    if len(ohlcv) < period + 1:
        return None
    trs = []
    for i in range(1, len(ohlcv)):
        high, low, previous_close = ohlcv[i][2], ohlcv[i][3], ohlcv[i - 1][4]
        trs.append(max(high - low, abs(high - previous_close), abs(low - previous_close)))
    return sum(trs[-period:]) / period if len(trs) >= period else None


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception as exc:
        print(f"State read error [{path}]: {type(exc).__name__}: {exc}")
        return {}


def load_state():
    data = _read_json(STATE_FILE)
    now = datetime.now(timezone.utc)
    fresh = {}
    for key, value in data.items():
        try:
            expires = datetime.fromisoformat(value["expires_at"])
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            if now < expires:
                fresh[key] = value
        except Exception:
            continue
    return fresh


def save_state(state):
    atomic_json_write(STATE_FILE, state)


def _load_oi_state():
    return _read_json(OI_STATE_FILE)


def _save_oi_state(state):
    atomic_json_write(OI_STATE_FILE, state)


def classify_move(price_change_1h, oi_change, taker_ratio, spot_change, futures_change, funding):
    if funding is not None and funding > 0.001:
        return "Funding مرتفع جدا", "تحذير - ازدحام LONG محتمل", True
    if price_change_1h < -2 and oi_change is not None and oi_change > 3:
        return "Volume Up + Price Down", "تجنب LONG - ضغط بيع", True
    if abs(price_change_1h) < 1 and oi_change is not None and oi_change > 3:
        return "Volume Up + Price Flat", "مراقبة - احتمال امتصاص بيع أو تجميع", False
    if price_change_1h > 2 and oi_change is not None and oi_change < -5:
        return "Price Up + OI Down", "حركة قد تكون مؤقتة - احتمال تغطية شورت", True
    if futures_change is not None and spot_change is not None and futures_change > 4 and spot_change < 1:
        return "Futures Buy + OI Up - Spot نايم", "إيجابي بحذر - مضاربة عقود عالية المخاطر", True
    if spot_change is not None and spot_change > 1 and oi_change is not None and oi_change > 3:
        return "Spot Buy + OI Up", "إيجابي - شراء فوري مع توسع المراكز", False
    if oi_change is not None and oi_change > 3 and taker_ratio is not None and taker_ratio > 1.5:
        return "Futures Buy + OI Up", "إيجابي بحذر - نشاط شراء مع مراكز جديدة", False
    return "غير محدد", "مراقبة", False


def score_money_flow(rv, oi_change, taker_ratio, spot_confirmed, compression, breakout_hold, btc_ok):
    """Original 10-point score and thresholds retained."""
    score = 0
    details = []
    if rv is not None:
        if rv >= 3.0:
            score += 2
            details.append(f"RV {rv:.1f}x +2")
        elif rv >= 2.0:
            score += 1
            details.append(f"RV {rv:.1f}x +1")
    if oi_change is not None:
        if oi_change >= 8:
            score += 2
            details.append(f"OI +{oi_change:.1f}% +2")
        elif oi_change >= 4:
            score += 1
            details.append(f"OI +{oi_change:.1f}% +1")
    if taker_ratio is not None:
        if taker_ratio >= 1.8:
            score += 2
            details.append(f"Taker Buy {taker_ratio:.2f} +2")
        elif taker_ratio >= 1.3:
            score += 1
            details.append(f"Taker Buy {taker_ratio:.2f} +1")
    if spot_confirmed:
        score += 1
        details.append("Spot + Futures +1")
    if compression:
        score += 1
        details.append("انضغاط سعري +1")
    if breakout_hold:
        score += 1
        details.append("اختراق مقاومة مع ثبات +1")
    if btc_ok:
        score += 1
        details.append("توافق BTC +1")

    strong_factors = sum((
        rv is not None and rv >= 2.0,
        oi_change is not None and oi_change >= 4,
        taker_ratio is not None and taker_ratio >= 1.3,
    ))
    if strong_factors < 2 and score >= 8:
        score = 7
        details.append("تم كتم السكور لـ 7 - عامل واحد فقط")
    return score, details


def format_early_msg(item):
    # تعريف التنبيه: الدفتر إلزامي - EARLY بيتبعت بس لو الدفتر PASS، مش لو فشل
    return (
        f"👀 [EARLY MONEY FLOW - تجميع / مراقبة] {item['symbol']} | {item['exchange']}\n"
        f"التقييم: {item['score']}/10 | الحالة: تجميع / مراقبة - متدخلش قبل التأكيد\n"
        f"Relative Volume: {item['rv_str']} | Open Interest: {item['oi_str']} | Taker Buy Ratio: {item['taker_str']}\n"
        f"السوق: {item['market_type']} | النمط: {item['pattern']}\n"
        f"التفاصيل: {item['details']}\n"
        f"الدفتر: PASS إلزامي - التنبيه ده اتبعت بس بعد اجتياز السبريد والعمق\n"
        f"الرسالة: رصد نشاط تداول غير اعتيادي. العملة تحت المراقبة، لا تدخل قبل التأكيد.\n"
        f"الصلاحية: 4 ساعات"
    )


def format_confirmed_msg(item):
    return (
        f"🟢 [EARLY MONEY FLOW - LONG WATCH] {item['symbol']} | {item['exchange']}\n"
        f"التقييم: {item['score']}/10 | الاتجاه: LONG WATCH\n"
        f"منطقة الدخول: {item['entry_low']:.8g} - {item['entry_high']:.8g} حسب إعادة الاختبار\n"
        f"إلغاء الإشارة: قفلة ساعة تحت {item['invalidation']:.8g} حسب هيكل السعر\n"
        f"Relative Volume: {item['rv_str']} | OI: {item['oi_str']} | Taker: {item['taker_str']} | السوق: {item['market_type']}\n"
        f"النمط: {item['pattern']}\n"
        f"التفاصيل: {item['details']}\n"
        f"الرسالة: تأكد الاختراق مع استمرار تدفق الشراء. راقب إعادة الاختبار قبل الدخول."
    )


def get_exchange_instance(name):
    cls = getattr(ccxt, name.lower(), None)
    if not cls:
        return None
    # Binance: GitHub في أمريكا -> api.binance.com 451. استخدم vision للـ Spot فقط.
    # الـ Perp بتاع Binance مش على vision، فـ Money Flow هيعتمد على Bybit/OKX/Bitget/Gate للـ Perp
    # و Binance Spot هتتفلتر بره لأن Money Flow Perp-only
    if name.lower() == "binance":
        ex = cls({"enableRateLimit": True, "timeout": 20000, "options": {"defaultType": "spot"}})
        try:
            ex.urls["api"] = "https://data-api.binance.vision"
        except Exception:
            pass
        try:
            ex.options["defaultType"] = "spot"
        except Exception:
            pass
        return ex
    # FIX ROOT CAUSE: fetch_tickers() من غير defaultType=swap بيرجع Spot tickers بس على OKX/Bitget/Gate
    # Money Flow بيفلتر لـ swap، فـ perp_pass كان 0 والـ Universe كان 0
    # Reversal/Early Trend كانوا بينجحوا لأنهم بيقبلوا Spot
    # الحل: defaultType=swap عشان fetch_tickers يرجع Perpetual tickers
    ex = cls({"enableRateLimit": True, "timeout": 20000, "options": {"defaultType": "swap"}})
    # تأكيد إضافي لبعض إصدارات CCXT اللي بتتجاهل options في الـ constructor
    try:
        ex.options["defaultType"] = "swap"
    except Exception:
        pass
    return ex


def _trade_quote_value(trade, market=None):
    """FIX ج: قيمة الصفقة بالـ USDT بشكل صحيح للعقود
    - لو CCXT مدي cost موثوق، بنستخدمه (هو القيمة المحسوبة بالـ Quote بالفعل)
    - لو عقد Linear: amount هو عدد العقود، فلازم نضرب في contractSize: amount * price * contractSize
    - لو عقد و contractSize مش متاح، بنرجع None (UNKNOWN) - مش بنفترض 1
    - لو Spot: amount * price
    """
    cost = _safe_float(trade.get("cost"))
    if cost is not None and cost > 0:
        return cost
    amount = _safe_float(trade.get("amount"))
    price = _safe_float(trade.get("price"))
    if amount is None or price is None or amount <= 0 or price <= 0:
        return None
    is_contract = bool((market or {}).get("contract") or (market or {}).get("swap"))
    if is_contract:
        contract_size = _safe_float((market or {}).get("contractSize"))
        if contract_size is None or contract_size <= 0:
            return None  # UNKNOWN - ممنوع افتراض 1 للعقود
        inverse = bool((market or {}).get("inverse"))
        if inverse:
            # عقود عكسية: القيمة بالعملة الأساسية، مش USDT - مش بنحسبها كـ USDT
            return None
        return amount * price * contract_size
    return amount * price


def fetch_taker_details(ex, symbol, window_ms=TAKER_WINDOW_MS, limit=TAKER_TRADE_LIMIT):
    """Taker buy/sell quote-volume ratio over a fixed recent time window.
    FIX ج: بنتحقق إن أقدم صفقة بتغطي بداية النافذة. لو 500 صفقة مش مغطية 15 دقيقة،
    مش بنعتبر النسبة دي نسبة 15 دقيقة. بنجرب جلب متدرج مرة واحدة بحد أكبر، ولو لسه مش مغطي،
    بنرجع None ومسجلين إن بيانات Taker غير مكتملة، ومش بنستخدم النسبة في التقييم.
    """
    if not ex.has.get("fetchTrades"):
        return None, "fetchTrades غير مدعوم"
    now_ms = _now_ms(ex)
    since = now_ms - window_ms
    market = (getattr(ex, "markets", {}) or {}).get(symbol, {}) or {}
    # جلب أولي
    try:
        trades = ex.fetch_trades(symbol, since=since, limit=limit)
    except TypeError:
        try:
            trades = ex.fetch_trades(symbol, limit=limit)
        except Exception as exc:
            return None, f"تعذر جلب الصفقات: {type(exc).__name__}: {exc}"
    except Exception as exc:
        return None, f"تعذر جلب الصفقات: {type(exc).__name__}: {exc}"

    def _oldest_ts(_trades):
        _ts_list = []
        for _t in (_trades or []):
            _ts = _t.get("timestamp")
            if _ts is not None:
                try:
                    _ts_list.append(int(_ts))
                except (TypeError, ValueError):
                    continue
        return min(_ts_list) if _ts_list else None

    oldest = _oldest_ts(trades)
    # جلب متدرج: لو وصلنا للحد ولسه مش مغطين النافذة، جرب مرة واحدة بحد أكبر
    if trades and len(trades) >= limit and (oldest is None or oldest > since + 60_000):
        try:
            trades2 = ex.fetch_trades(symbol, since=since, limit=limit * 2)
            if trades2 and len(trades2) > len(trades):
                trades = trades2
                oldest = _oldest_ts(trades)
        except Exception:
            pass  # بنكمل باللي عندنا وهنسجل عدم اكتمال

    # تحقق التغطية: أقدم صفقة لازم تكون عند أو قبل بداية النافذة (بسماح 60 ثانية)
    if oldest is not None and oldest > since + 60_000:
        return None, f"Taker غير مكتمل: أقدم صفقة {oldest} لا تغطي بداية النافذة {since} (وصل {len(trades or [])} صفقة، الحد {limit}) - النسبة مش هتستخدم"
    if oldest is None:
        return None, "Taker غير مكتمل: مفيش طوابع زمنية للتحقق من تغطية 15 دقيقة"

    buy_value = 0.0
    sell_value = 0.0
    valid = 0
    timestamped = 0
    skipped_no_value = 0
    for trade in trades or []:
        ts = trade.get("timestamp")
        if ts is not None:
            try:
                ts = int(ts)
                timestamped += 1
                if ts < since or ts > now_ms + 60_000:
                    continue
            except (TypeError, ValueError):
                continue
        else:
            continue
        value = _trade_quote_value(trade, market)
        if value is None:
            skipped_no_value += 1
            continue
        side = str(trade.get("side") or "").lower()
        if side == "buy":
            buy_value += value
            valid += 1
        elif side == "sell":
            sell_value += value
            valid += 1
    if valid == 0:
        return None, f"لا توجد صفقات صالحة داخل نافذة 15 دقيقة (timestamped={timestamped}, skipped_no_value={skipped_no_value})"
    if sell_value <= 0:
        return None, f"حجم البيع صفر/غير متاح داخل النافذة (buy=${buy_value:.0f})"
    if buy_value <= 0:
        return 0.0, f"لا يوجد حجم شراء داخل النافذة (sell=${sell_value:.0f})"
    return buy_value / sell_value, f"15m buy=${buy_value:.0f} sell=${sell_value:.0f} trades={valid} coverage_ok"


def fetch_taker_ratio(ex, symbol, limit=TAKER_TRADE_LIMIT):
    ratio, _ = fetch_taker_details(ex, symbol, limit=limit)
    return ratio


def _extract_oi_value(oi_data):
    """Return only a normalized quote-value field; never treat contract count as USD."""
    if not isinstance(oi_data, dict):
        return None, None
    for key in ("openInterestValue", "quoteVolume"):
        value = _safe_float(oi_data.get(key))
        if value is not None and value > 0:
            return value, key
    return None, None



def _fetch_oi_binance_proxy(base, oi_state=None, exchange_id="gate"):
    """حل OI V6: Binance اتلغى كـ Proxy.

    المشكلة في V5:
    - fapi.binance.com بيرجع HTTP 451 من GitHub Actions (سيرفرات أمريكا)
    - 451 = Unavailable For Legal Reasons = Binance بيحظر IP أمريكي، مش "العملة مش على Binance"
    - AVAX موجودة على Binance، بس الـ Proxy كان بيتفسر أي كود غير 200 على إنه "مش موجودة"
    - النتيجة: كل العملات كانت بتفشل OI من GitHub، حتى اللي على Binance

    الحل V6 - 3 مصادر شغالة من GitHub Actions، من غير حظر جغرافي:
    1. Gate نفسه (لو الإشارة من Gate): api.gateio.ws/api/v4/futures/usdt/contracts/AVAX_USDT
       ده OI الحقيقي بتاع نفس المنصة اللي جت منها الإشارة، مش Proxy
    2. Bybit العام: api.bybit.com/v5/market/open-interest - شغال من أمريكا، من غير مفتاح
    3. Bitget العام: api.bitget.com/api/v2/mix/market/open-interest - شغال من أمريكا
    كلهم بيتحسب منهم % التغير بنفس طريقة العينات (عينة أولى -> عينة تانية بعد 15د+)
    """
    import requests as _req
    if not base or not isinstance(base, str):
        return None, "OI fallback: base غير صالح"
    b = base.upper().strip()
    sym_usdt = f"{b}USDT"
    sym_gate = f"{b}_USDT"

    # --- المحاولة 1: Gate نفسه (الأدق - OI بتاع نفس العقد) ---
    if str(exchange_id).lower() == "gate":
        try:
            r = _req.get(f"https://api.gateio.ws/api/v4/futures/usdt/contracts/{sym_gate}", timeout=10)
            if r.status_code == 200:
                d = r.json()
                # total_size = عدد العقود، mark_price = السعر
                total_size = _safe_float(d.get("total_size"))
                mark = _safe_float(d.get("mark_price")) or _safe_float(d.get("last_price"))
                if total_size is not None and total_size > 0 and mark:
                    value = total_size * mark  # OI بالدولار
                    return _oi_fallback_sample(f"gate|{sym_gate}", value, oi_state, "Gate OI")
        except Exception:
            pass  # كمل للمصدر اللي بعده

    # --- المحاولة 2: Bybit (شغال من GitHub Actions، من غير حظر) ---
    try:
        r = _req.get(f"https://api.bybit.com/v5/market/open-interest?category=linear&symbol={sym_usdt}&intervalTime=5min&limit=2", timeout=10)
        if r.status_code == 200:
            j = r.json()
            lst = (j.get("result") or {}).get("list") or []
            if lst:
                # أحدث عينة: openInterest بالعملة نفسها - % التغير هو اللي يهمنا
                v = _safe_float(lst[0].get("openInterest"))
                if v is not None and v > 0:
                    return _oi_fallback_sample(f"bybit|{sym_usdt}", v, oi_state, "Bybit OI")
    except Exception:
        pass

    # --- المحاولة 3: Bitget ---
    try:
        r = _req.get(f"https://api.bitget.com/api/v2/mix/market/open-interest?symbol={sym_usdt}&productType=USDT-FUTURES", timeout=10)
        if r.status_code == 200:
            j = r.json()
            data = j.get("data") or []
            if isinstance(data, list) and data:
                v = _safe_float(data[0].get("openInterest"))
                if v is not None and v > 0:
                    return _oi_fallback_sample(f"bitget|{sym_usdt}", v, oi_state, "Bitget OI")
            elif isinstance(data, dict):
                v = _safe_float(data.get("openInterest"))
                if v is not None and v > 0:
                    return _oi_fallback_sample(f"bitget|{sym_usdt}", v, oi_state, "Bitget OI")
    except Exception:
        pass

    return None, "OI fallback: Gate/Bybit/Bitget فشلوا - OI غير متاح دلوقتي (مش 451، ومش معناه العملة مش موجودة)"


def _oi_fallback_sample(key, value, oi_state, label):
    """حفظ/مقارنة عينة OI - نفس منطق الـ baseline الأصلي."""
    if oi_state is None:
        oi_state = _load_oi_state()
    now_ms = int(__import__("time").time() * 1000)
    prev = oi_state.get(key)
    if not isinstance(prev, dict):
        oi_state[key] = {"value": value, "timestamp": now_ms, "metric": label}
        return None, f"{label}: تم حفظ عينة أولى؛ نحتاج عينة لاحقة"
    old_value = _safe_float(prev.get("value"))
    old_ts = _safe_float(prev.get("timestamp"))
    if old_value is None or old_value <= 0 or old_ts is None:
        oi_state[key] = {"value": value, "timestamp": now_ms, "metric": label}
        return None, f"{label}: عينة سابقة غير صالحة"
    age_minutes = (now_ms - int(old_ts)) / 60000
    if age_minutes < OI_MIN_SAMPLE_AGE_MINUTES:
        return None, f"{label}: عينة حديثة جدا ({age_minutes:.1f} د)"
    if age_minutes > OI_MAX_SAMPLE_AGE_HOURS * 60:
        oi_state[key] = {"value": value, "timestamp": now_ms, "metric": label}
        return None, f"{label}: عينة قديمة؛ أعيد تأسيس خط الأساس"
    change = (value - old_value) / old_value * 100
    oi_state[key] = {"value": value, "timestamp": now_ms, "metric": label}
    return change, f"{label}: {old_value:.0f} -> {value:.0f} خلال {age_minutes:.0f} د"


def fetch_oi_change(ex, symbol, ohlcv_1h=None, oi_state=None):
    """Persist OI quote-value samples and compare with a sufficiently old sample."""
    # المحاولة 1: CCXT بتاع المنصة نفسها
    _ccxt_failed = False
    if not ex.has.get("fetchOpenInterest"):
        _ccxt_failed = True
    else:
        try:
            oi_data = ex.fetch_open_interest(symbol)
            value, metric = _extract_oi_value(oi_data)
            if value is None:
                _ccxt_failed = True
            else:
                # CCXT نجح - كمل بالطريقة الأصلية
                if oi_state is None:
                    oi_state = _load_oi_state()
                key = f"{getattr(ex, 'id', 'exchange')}|{symbol}|{metric}"
                now_ms = _now_ms(ex)
                previous = oi_state.get(key)
                if not isinstance(previous, dict):
                    oi_state[key] = {"value": value, "timestamp": now_ms, "metric": metric}
                    return None, "تم حفظ عينة OI أولى؛ نحتاج عينة لاحقة"
                old_value = _safe_float(previous.get("value"))
                old_ts = _safe_float(previous.get("timestamp"))
                if old_value is None or old_value <= 0 or old_ts is None:
                    oi_state[key] = {"value": value, "timestamp": now_ms, "metric": metric}
                    return None, "عينة OI السابقة غير صالحة؛ أُعيد تأسيس خط الأساس"
                age_minutes = (now_ms - int(old_ts)) / 60_000
                if age_minutes < OI_MIN_SAMPLE_AGE_MINUTES:
                    return None, f"عينة OI حديثة جدًا ({age_minutes:.1f} دقيقة)"
                if age_minutes > OI_MAX_SAMPLE_AGE_HOURS * 60:
                    oi_state[key] = {"value": value, "timestamp": now_ms, "metric": metric}
                    return None, f"عينة OI قديمة ({age_minutes/60:.1f} ساعة)؛ أُعيد تأسيس خط الأساس"
                change = (value - old_value) / old_value * 100
                oi_state[key] = {"value": value, "timestamp": now_ms, "metric": metric}
                return change, f"OI {metric}: {old_value:.2f} -> {value:.2f} خلال {age_minutes:.0f} دقيقة"
        except Exception as exc:
            _ccxt_failed = True
            _ccxt_err = f"{type(exc).__name__}: {exc}"
    # المحاولة 2: Binance Proxy - لو CCXT فشل، جرب Binance لنفس العملة
    if _ccxt_failed:
        _base = _market_base(symbol)
        _proxy_change, _proxy_note = _fetch_oi_binance_proxy(_base, oi_state, exchange_id=getattr(ex, 'id', 'gate'))
        if _proxy_change is not None:
            return _proxy_change, f"{_proxy_note} (Fallback - مش OI CCXT)"
        # لو الـ Proxy رجع عينة أولى، رجع ملاحظته بدل 'غير متاح' عشان تعرف إنه بيبني خط أساس
        if "عينة أولى" in _proxy_note or "عينة سابقة" in _proxy_note:
            return None, _proxy_note
        # لو العملة مش على Binance أصلا (زي SPCX)، رجع السبب الأصلي
        return None, f"OI غير متاح على المنصة + Fallback: {_proxy_note}"

    if oi_state is None:
        oi_state = _load_oi_state()
    key = f"{getattr(ex, 'id', 'exchange')}|{symbol}|{metric}"
    now_ms = _now_ms(ex)
    previous = oi_state.get(key)

    if not isinstance(previous, dict):
        oi_state[key] = {"value": value, "timestamp": now_ms, "metric": metric}
        return None, "تم حفظ عينة OI أولى؛ نحتاج عينة لاحقة"
    old_value = _safe_float(previous.get("value"))
    old_ts = _safe_float(previous.get("timestamp"))
    if old_value is None or old_value <= 0 or old_ts is None:
        oi_state[key] = {"value": value, "timestamp": now_ms, "metric": metric}
        return None, "عينة OI السابقة غير صالحة؛ أُعيد تأسيس خط الأساس"
    age_minutes = (now_ms - int(old_ts)) / 60_000
    if age_minutes < OI_MIN_SAMPLE_AGE_MINUTES:
        # Keep the older sample; do not replace it with a near-identical interval.
        return None, f"عينة OI حديثة جدًا ({age_minutes:.1f} دقيقة)"
    if age_minutes > OI_MAX_SAMPLE_AGE_HOURS * 60:
        oi_state[key] = {"value": value, "timestamp": now_ms, "metric": metric}
        return None, f"عينة OI قديمة ({age_minutes/60:.1f} ساعة)؛ أُعيد تأسيس خط الأساس"
    change = (value - old_value) / old_value * 100
    oi_state[key] = {"value": value, "timestamp": now_ms, "metric": metric}
    return change, f"OI {metric}: {old_value:.2f} -> {value:.2f} خلال {age_minutes:.0f} دقيقة"


def check_compression(ohlcv_1h):
    """Compression from two valid 10-hour ATR windows and a narrow six-hour range."""
    if len(ohlcv_1h) < 22:
        return False
    atr_now = calc_atr(ohlcv_1h[-11:], period=10)
    atr_prev = calc_atr(ohlcv_1h[-22:-11], period=10)
    closes = [c[4] for c in ohlcv_1h]
    last6 = closes[-6:]
    if atr_now is None or atr_prev is None or min(last6) <= 0:
        return False
    range_pct = (max(last6) - min(last6)) / min(last6) * 100
    return atr_now < atr_prev * 0.95 and range_pct < 2.5


def _book_quote_depth(levels, market):
    """FIX هـ: لو السوق عقد و contractSize مش متاح، بنرجع None (UNKNOWN) - ممنوع افتراض 1
    افتراض 1 ممكن يعطي عمق غير صحيح ويمرر سوق ضعيف على أساس قيمة مفترضة.
    """
    is_contract = bool((market or {}).get("contract") or (market or {}).get("swap"))
    inverse = bool((market or {}).get("inverse"))
    if is_contract:
        contract_size = _safe_float((market or {}).get("contractSize"))
        if contract_size is None or contract_size <= 0:
            return None  # UNKNOWN
    else:
        contract_size = 1.0
    total = 0.0
    for level in levels[:10]:
        if not isinstance(level, (list, tuple)) or len(level) < 2:
            continue
        price, amount = _safe_float(level[0]), _safe_float(level[1])
        if price is None or amount is None or price <= 0 or amount <= 0:
            continue
        if is_contract and inverse:
            total += amount * contract_size
        elif is_contract:
            total += price * amount * contract_size
        else:
            total += price * amount
    return total


def check_book_health(ex, symbol):
    """Return False on invalid/illiquid book; unavailable data is UNKNOWN and never passes."""
    if not ex.has.get("fetchOrderBook"):
        return False, "UNKNOWN: fetchOrderBook غير مدعوم"
    try:
        book = ex.fetch_order_book(symbol, limit=10)
        bids = book.get("bids") or []
        asks = book.get("asks") or []
        if not bids or not asks:
            return False, "FAIL: دفتر فارغ أو أحد الجانبين غير متاح"
        bid = _safe_float(bids[0][0])
        ask = _safe_float(asks[0][0])
        if bid is None or ask is None or bid <= 0 or ask <= 0 or ask < bid:
            return False, "FAIL: أسعار أفضل bid/ask غير صالحة"
        spread = (ask - bid) / bid * 100
        market = (getattr(ex, "markets", {}) or {}).get(symbol, {})
        depth_bid = _book_quote_depth(bids, market)
        depth_ask = _book_quote_depth(asks, market)
        if depth_bid is None or depth_ask is None:
            return False, "UNKNOWN: contractSize غير متاح لحساب عمق الدفتر - ممنوع تمرير السوق على قيمة مفترضة"
        if spread > BOOK_SPREAD_MAX_PCT:
            return False, f"FAIL: سبريد واسع {spread:.3f}%"
        if depth_bid < BOOK_MIN_DEPTH_USDT or depth_ask < BOOK_MIN_DEPTH_USDT:
            return False, f"FAIL: عمق رفيع Bid ${depth_bid:.0f} Ask ${depth_ask:.0f}"
        return True, f"PASS: سبريد {spread:.3f}% وعمق Bid ${depth_bid:.0f}/Ask ${depth_ask:.0f}"
    except Exception as exc:
        return False, f"UNKNOWN: فشل فحص الدفتر {type(exc).__name__}: {exc}"


def _market_base(symbol):
    return symbol.split("/")[0].split(":")[0].upper()


def _is_usdt_swap(symbol, market):
    if not market or not market.get("swap") or market.get("active") is False:
        return False
    if not is_crypto_usdt_market(symbol, market):
        return False
    quote = str(market.get("quote") or "").upper()
    settle = str(market.get("settle") or "").upper()
    return quote == "USDT" or settle == "USDT"


def _is_perp_usdt_market(symbol, market):
    """المواصفة 1 - Perpetual فقط، بالترتيب الصحيح:
    1. swap == True
    2. quote == USDT أو settle == USDT
    3. السوق نشط
    4. أصل مشفر حقيقي (is_crypto_usdt_market) - مش سهم مرمز ولا Stablecoin
    Spot مرفوض تماما هنا، مش بنفلتره بعدين.
    """
    if not market:
        return False
    if market.get("swap") is not True:
        return False
    quote = str(market.get("quote") or "").upper()
    settle = str(market.get("settle") or "").upper()
    if quote != "USDT" and settle != "USDT":
        return False
    if market.get("active") is False:
        return False
    # is_crypto_usdt_market بيفحص Stablecoin + Tokenized Stock + R/X prefix + metadata
    if not is_crypto_usdt_market(symbol, market):
        return False
    return True


def _build_perp_universe(exchange_names):
    """بناء Universe من Perpetual فقط - لا يلمس market_utils.collect_global_universe
    لأن collect_global_universe بيستخدمه Reversal و Early Trend، وتعديله هيأثر عليهم.
    الترتيب:
    1. تحميل أسواق OKX و Bitget و Gate
    2. استبعاد Spot تماما - من أول سطر، مش بعد التجميع
    3. قبول swap==True + quote/settle USDT + نشط + مشفر حقيقي
    4. حساب السيولة من حجم العقود الدائمة فقط
    5. ترتيب أفضل 150 أصل عالمي حسب سيولة Perpetual
    6. اختيار أفضل سوق Perpetual لكل أصل على كل منصة
    """
    exchanges = {}
    rows = []
    base_liquidity = {}
    universe_diag = {}
    for name in exchange_names:
        _diag = {"tickers_total": 0, "perp_pass": 0, "volume_pass": 0, "best": 0}
        try:
            ex = get_exchange_instance(name)
            if ex is None:
                print(f"Money Flow PERP universe: exchange unavailable {name}")
                universe_diag[name] = _diag
                continue
            # FIX Rate Limit: Reversal + Early Trend بيستهلكوا Rate Limit قبل Money Flow
            # fetch_tickers من غير retry بيفشل ويرجع Universe 0
            # بنحاول 3 مرات مع انتظار متزايد 10s / 20s / 30s
            _tickers = None
            _last_err = None
            for _attempt in (1, 2, 3):
                try:
                    ex.load_markets()
                    # تأكيد defaultType قبل كل fetch - بعض الـ instances بتفقدها بعد load_markets
                    try:
                        ex.options["defaultType"] = "swap"
                    except Exception:
                        pass
                    _tickers = ex.fetch_tickers()
                    # تشخيص: كام ticker فيهم :USDT (Perp)؟ لو 0 يبقى الـ tickers Spot بس
                    _swap_count = sum(1 for _s in (_tickers or {}).keys() if ":USDT" in str(_s))
                    _total_count = len(_tickers or {})
                    print(f"Money Flow PERP tickers [{name}] attempt {_attempt}: total={_total_count} swap_symbols={_swap_count}")
                    if _swap_count == 0 and _total_count > 0:
                        # جرب fetch_tickers بصيغة صريحة لـ swap - بعض المنصات بتحتاج params
                        print(f"Money Flow PERP tickers [{name}]: tickers are SPOT-only, retrying with swap params")
                        try:
                            _tickers = ex.fetch_tickers(params={"type": "swap"})
                            _swap_count2 = sum(1 for _s in (_tickers or {}).keys() if ":USDT" in str(_s))
                            print(f"Money Flow PERP tickers [{name}] swap params retry: total={len(_tickers or {})} swap_symbols={_swap_count2}")
                        except Exception as _e2:
                            print(f"Money Flow PERP tickers [{name}] swap params failed: {type(_e2).__name__}: {str(_e2)[:120]}")
                    _last_err = None
                    break
                except Exception as _e:
                    _last_err = _e
                    print(f"Money Flow PERP universe [{name}] fetch_tickers attempt {_attempt}/3 failed: {type(_e).__name__}: {str(_e)[:150]} - waiting {10*_attempt}s")
                    if _attempt < 3:
                        time.sleep(10 * _attempt)
            if _tickers is None:
                print(f"Money Flow PERP universe [{name}] FAILED after 3 attempts: {_last_err} - skipping this exchange, not returning 0 for all")
                universe_diag[name] = _diag
                continue
            tickers = _tickers
            exchanges[name] = ex
            markets = getattr(ex, "markets", {}) or {}
            _diag["tickers_total"] = len(tickers or {})
            # FIX د: بنحتفظ بأفضل سوق واحد لكل أصل في كل منصة، وبعدين بنجمع عبر المنصات
            # مش بنجمع مرتين جوه نفس المنصة
            _best_in_this_ex = {}
            for symbol, ticker in tickers.items():
                market = dict(markets.get(symbol, {}) or {})
                market["exchangeId"] = getattr(ex, "id", name)
                if not _is_perp_usdt_market(symbol, market):
                    continue
                _diag["perp_pass"] += 1
                # quoteVolume هنا بعملة التسعير USDT لأن السوق Perpetual USDT (quote/settle USDT)
                volume = _safe_float(ticker.get("quoteVolume")) or 0.0
                if volume < MIN_QUOTE_VOLUME:
                    continue
                _diag["volume_pass"] += 1
                base = _market_base(symbol)
                # أفضل سوق واحد لكل أصل في المنصة دي
                if base not in _best_in_this_ex or volume > _best_in_this_ex[base][1]:
                    _best_in_this_ex[base] = (symbol, volume, base)
            for base, (symbol, volume, _b) in _best_in_this_ex.items():
                rows.append((name, symbol, volume, base))
                # السيولة العالمية = مجموع أحجام العقود المؤهلة عبر المنصات الثلاث، مش max منصة واحدة
                # بنجمع هنا بعد ما اخترنا أفضل سوق لكل أصل في المنصة دي، فمفيش ازدواج جوه نفس المنصة
                base_liquidity[base] = base_liquidity.get(base, 0.0) + volume
            _diag["best"] = len(_best_in_this_ex)
            universe_diag[name] = _diag
            print(f"Money Flow PERP universe [{name}]: tickers={_diag['tickers_total']} perp_pass={_diag['perp_pass']} volume>={MIN_QUOTE_VOLUME}={_diag['volume_pass']} best={_diag['best']}")
        except Exception as exc:
            universe_diag[name] = _diag
            print(f"Money Flow PERP universe error [{name}]: {type(exc).__name__}: {exc} | diag={_diag}")

    selected_bases = {
        base for base, _ in sorted(base_liquidity.items(), key=lambda item: item[1], reverse=True)[:UNIVERSE_SIZE]
    }
    mapped = {name: [] for name in exchanges}
    for name, symbol, volume, base in rows:
        if base in selected_bases:
            mapped[name].append((symbol, volume, base))
    for name in mapped:
        best = {}
        for symbol, volume, base in mapped[name]:
            if base not in best or volume > best[base][1]:
                best[base] = (symbol, volume, base)
        mapped[name] = sorted(best.values(), key=lambda item: item[1], reverse=True)[:MAX_SYMBOLS_PER_EXCHANGE]
    print(f"Money Flow PERP universe: {len(selected_bases)} bases, per-exchange: " + ", ".join(f"{k}={len(v)}" for k, v in mapped.items()))
    print(f"Money Flow PERP universe diag: {universe_diag} | MIN_QUOTE_VOLUME={MIN_QUOTE_VOLUME}")
    # لو رجع 0، دي مش إشارة 'مفيش فرص' - دي مشكلة بناء Universe، ولازم تظهر في اللوج بالتفصيل فوق
    if len(selected_bases) == 0:
        print(f"Money Flow PERP universe EMPTY - check diag above: tickers_total/perp_pass/volume_pass per exchange. Likely cause: MIN_QUOTE_VOLUME too high for current fear market, or fetch_tickers failed, or _is_perp_usdt_market rejected all.")
    return exchanges, mapped, len(selected_bases)


def _validate_perp_oi_funding(exchanges):
    """المواصفة 3 - حماية OI و Funding - نسخة مصححة V2
    FIX أ: الاختبار مش مربوط بـ BTC. بنستخدم أول رمز Perpetual USDT صالح موجود فعلا في ex.markets.
    لو منصة مفيهاش BTC بالرمز الموحد، مش معناها إنها مش بتدعم OI لكل العملات.
    والنتيجة مجرد مؤشر مبدئي للمنصة، مش حكم نهائي على كل رمز - الاختبار الحقيقي لكل رمز عند الحاجة.
    FIX: بنسجل نص الاستثناء كامل، مش النوع بس.
    """
    result = {}
    for name, ex in exchanges.items():
        oi_ok = False
        funding_ok = False
        test_symbol = None
        # أول رمز Perpetual USDT صالح موجود فعلا، مش BTC بالضرورة
        _markets = getattr(ex, "markets", {}) or {}
        for _sym, _m in _markets.items():
            _mm = dict(_m or {})
            _mm["exchangeId"] = getattr(ex, "id", name)
            if _is_perp_usdt_market(_sym, _mm):
                test_symbol = _sym
                break
        if test_symbol is None:
            print(f"Money Flow OI/Funding test skipped [{name}]: no valid PERP USDT market in ex.markets")
        else:
            if ex.has.get("fetchOpenInterest"):
                try:
                    ex.fetch_open_interest(test_symbol)
                    oi_ok = True
                except Exception as _e:
                    print(f"Money Flow OI test failed [{name}] test={test_symbol}: {type(_e).__name__}: {_e}")
            if ex.has.get("fetchFundingRate"):
                try:
                    ex.fetch_funding_rate(test_symbol)
                    funding_ok = True
                except Exception as _e:
                    print(f"Money Flow Funding test failed [{name}] test={test_symbol}: {type(_e).__name__}: {_e}")
        result[name] = {"oi_ok": oi_ok, "funding_ok": funding_ok, "test_symbol": test_symbol}
        print(f"Money Flow PERP check [{name}] test={test_symbol}: OI={'OK' if oi_ok else 'FAIL (initial)'} Funding={'OK' if funding_ok else 'FAIL (initial)'} - initial only, per-symbol test is final")
    return result


def _build_global_candidates(exchange_names):
    """Wrapper قديم - بقى بينده على _build_perp_universe عشان أي كود قديم ميتكسرش"""
    return _build_perp_universe(exchange_names)


def _find_spot_symbol(ex, base):
    markets = getattr(ex, "markets", {}) or {}
    direct = f"{base}/USDT"
    market = markets.get(direct)
    if market and market.get("spot") and market.get("active") is not False:
        return direct
    for symbol, market in markets.items():
        if _market_base(symbol) == base and market.get("spot") and str(market.get("quote") or "").upper() == "USDT" and market.get("active") is not False:
            return symbol
    return None


def _pct_change(rows):
    if len(rows) < 2 or not rows[-2][4]:
        return None
    return (rows[-1][4] - rows[-2][4]) / rows[-2][4] * 100


def _breakout_hold(rows):
    # Resistance is formed by the prior 24 completed candles, excluding the last two.
    if len(rows) < 27:
        return False, None
    resistance = max(candle[2] for candle in rows[-26:-2])
    previous_close = rows[-2][4]
    current_close = rows[-1][4]
    held = previous_close >= resistance * 0.998 and current_close >= resistance
    return held, resistance


def _diagnostic_print(diag):
    order = [
        "markets_checked", "rv_ge_2", "taker_ge_1_3", "oi_available", "oi_unavailable",
        "spot_futures_confirmed", "compression", "breakout_hold", "btc_aligned",
        "book_pass", "book_fail_or_unknown", "score_below_watch", "early_sent",
        "confirmed_sent", "errors",
    ]
    print("EARLY MONEY FLOW DIAGNOSTICS")
    # FIX 5: عمق الدفتر والسبريد هما مقياس الجودة، مش عدد الأسواق
    for key in order:
        print(f"  {key}: {diag.get(key, 0)}")
    for reason, count in diag.get("rejections", {}).most_common(12):
        print(f"  reject[{reason}]: {count}")


def run_early_money_flow(send_func, btc_trend=None):
    """Run independent Money Flow scan; keeps the original public signature."""
    try:
        macro = get_macro_context() if HAS_EXTRA else {"total_adj": 0, "notes": []}
    except Exception as _me:
        print(f'Money Flow macro failed, continuing without macro: {_me}')
        macro = {"total_adj": 0, "notes": []}
    print(f"Macro: {macro.get('notes', [])}")
    state = load_state()
    oi_state = _load_oi_state()
    now = datetime.now(timezone.utc)
    diag = Counter()
    rejections = Counter()
    new_early = 0
    new_confirmed = 0
    checked = 0
    # المواصفة 2 - إصلاح Fallback: ممنوع تمرير collect_global_universe مباشرة لـ Money Flow
    # لأن collect_global_universe في market_utils.py بيجيب Spot+Swap وبيفضل الأعلى فوليوم (غالبا Spot)
    # وتعديله هيأثر على Reversal و Early Trend اللي بيستخدموه، فمش بنلمسه خالص.
    # بنستخدم _build_perp_universe اللي جوه الملف ده بس، وبنتحقق من بيانات السوق الأصلية.
    exchanges, candidates_by_exchange, selected_count = _build_perp_universe(["bybit", "binance", "okx", "bitget", "gate"])
    # حماية OI و Funding بعد التأكد من نوع السوق
    _oi_funding_status = _validate_perp_oi_funding(exchanges)
    # FIX 3: اتشالت إعادة المحاولة بعد 20 ثانية
    # قلة عدد الأصول مش بالضرورة Rate Limit - ممكن تكون سيولة Perpetual الحقيقية أو شروط الفلترة
    # إعادة تحميل الأسواق وجلب كل Tickers تاني بتزود الضغط بدل ما تحل المشكلة
    # بنكمل باللي عندنا، والـ Log هيوضح لو العدد قليل بسبب سيولة حقيقية
    if 0 < selected_count < 50:
        print(f'Money Flow universe small ({selected_count}) - continuing, may be real PERP liquidity, not rate limit')
    # Fallback: لو الـ Universe رجع فاضي بسبب Rate Limit، جرب منصة واحدة بس بـ _build_perp_universe
    # ممنوع تمرير collect_global_universe مباشرة - لازم فلترة نوع السوق من بيانات السوق الأصلية
    # فبنستخدم نفس الدالة Perpetual-only بس على bitget لوحدها
    # FIX: لو رجع 0 مع 500k، مش بنرجع 0 على طول - بنجرب 200k قبل ما نستسلم
    # في سوق خوف شديد Fear 11، سيولة Perpetual الحقيقية ممكن تنزل تحت 500k لعملات كتير
    if selected_count == 0:
        print('Money Flow universe empty with 500k - retry with 200k (fear market liquidity)')
        try:
            _old_min = MIN_QUOTE_VOLUME
            globals()['MIN_QUOTE_VOLUME'] = 200_000
            exchanges, candidates_by_exchange, selected_count = _build_perp_universe(["bybit", "binance", "okx", "bitget", "gate"])
            globals()['MIN_QUOTE_VOLUME'] = _old_min
            _oi_funding_status = _validate_perp_oi_funding(exchanges)
            print(f'Money Flow retry 200k universe: {selected_count} assets')
        except Exception as _fe2:
            print(f'Money Flow retry 200k failed: {_fe2}')
    if selected_count == 0 or not any(candidates_by_exchange.values()):
        print('Money Flow universe empty - retry with single exchange PERP-only (bitget)')
        try:
            exchanges, candidates_by_exchange, selected_count = _build_perp_universe(["bitget"])  # fallback طوارئ
            _oi_funding_status = _validate_perp_oi_funding(exchanges)
            print(f'Money Flow fallback PERP universe: {selected_count} assets')
        except Exception as _fe:
            print(f'Money Flow fallback also failed: {_fe}')
            return {"checked": 0, "new_early": 0, "new_confirmed": 0, "state_total": len(state), "global_assets": 0, "diagnostics": {}, "rejections": {"Universe failed": 1}}
    print(f"Money Flow global universe: {selected_count} distinct assets; perpetual markets per venue capped at {MAX_SYMBOLS_PER_EXCHANGE}")

    for ex_name, candidates in candidates_by_exchange.items():
        ex = exchanges[ex_name]
        for fetch_sym, volume, base in candidates:
            # FIX 1: التحقق النهائي من بيانات السوق الأصلية ex.markets[fetch_sym]، مش من شكل النص
            # ":USDT" مش طريقة تحقق، لأن صيغة الرموز مش موحدة بين المنصات
            _mkt = dict((getattr(ex, "markets", {}) or {}).get(fetch_sym, {}) or {})
            _mkt["exchangeId"] = getattr(ex, "id", ex_name)
            if not _is_perp_usdt_market(fetch_sym, _mkt):
                rejections[f"Not PERP by market data: {fetch_sym}"] += 1
                print(f'Money Flow NOT PERP by market data: {fetch_sym} swap={_mkt.get("swap")} quote={_mkt.get("quote")} settle={_mkt.get("settle")}')
                continue
            checked += 1
            diag["markets_checked"] += 1
            try:
                rows = closed_ohlcv(ex, fetch_sym, "1h", limit=100)
                if len(rows) < 30:
                    rejections["شموع 1H مغلقة غير كافية"] += 1
                    continue
                closes = [c[4] for c in rows]
                volumes = [c[5] for c in rows]
                current = closes[-1]
                change_1h = _pct_change(rows)
                if change_1h is None:
                    rejections["تغير 1H غير قابل للحساب"] += 1
                    continue

                avg_vols = volumes[-21:-1]
                avg_vol = sum(avg_vols) / len(avg_vols) if avg_vols else 0
                rv = volumes[-1] / avg_vol if avg_vol > 0 else None
                if rv is not None and rv >= 2:
                    diag["rv_ge_2"] += 1
                else:
                    rejections["RV أقل من 2x أو غير متاح"] += 1

                # FIX أ: نتيجة اختبار المنصة مؤشر مبدئي فقط، مش حكم نهائي
                # بنجرب OI لكل رمز عند الحاجة، حتى لو اختبار المنصة المبدئي فشل
                # لو رمز معين نجح، بنستخدمه. لو فشل، بنسجله كفشل لهذا الرمز بس.
                _ex_status = _oi_funding_status.get(ex_name, {"oi_ok": True, "funding_ok": True})
                oi_change, oi_note = fetch_oi_change(ex, fetch_sym, rows, oi_state)
                if oi_change is None:
                    diag["oi_unavailable"] += 1
                    diag["oi_failed_per_symbol"] += 1
                    rejections[f"OI [{fetch_sym}]: {oi_note.split(':')[0][:70]}"] += 1
                else:
                    diag["oi_available"] += 1

                taker_ratio, taker_note = fetch_taker_details(ex, fetch_sym)
                if taker_ratio is not None and taker_ratio >= 1.3:
                    diag["taker_ge_1_3"] += 1
                else:
                    rejections["Taker أقل من 1.3 أو غير متاح"] += 1

                spot_change = None
                spot_symbol = _find_spot_symbol(ex, base)
                if spot_symbol:
                    try:
                        spot_rows = closed_ohlcv(ex, spot_symbol, "1h", limit=3)
                        spot_change = _pct_change(spot_rows)
                    except Exception as exc:
                        rejections[f"Spot data: {type(exc).__name__}"] += 1
                else:
                    rejections["سوق Spot مطابق غير موجود"] += 1

                futures_change = change_1h
                spot_confirmed = spot_change is not None and spot_change > 0.5 and futures_change > 0.5
                market_type = "Futures + Spot" if spot_confirmed else "Futures - Spot غير مؤكد"
                futures_only_speculation = spot_change is not None and futures_change > 4 and spot_change < 1
                if spot_confirmed:
                    diag["spot_futures_confirmed"] += 1
                if futures_only_speculation:
                    market_type = "Futures فقط - مضاربة"

                compression = check_compression(rows)
                if compression:
                    diag["compression"] += 1
                breakout_hold, resistance = _breakout_hold(rows)
                if breakout_hold:
                    diag["breakout_hold"] += 1
                btc_ok = btc_trend is True
                if btc_ok:
                    diag["btc_aligned"] += 1

                funding = None
                # FIX أ: Funding برضه بيتجرب لكل رمز، مش بيتحظر على مستوى المنصة
                try:
                    if ex.has.get("fetchFundingRate"):
                        funding_data = ex.fetch_funding_rate(fetch_sym)
                        funding = _safe_float(funding_data.get("fundingRate"))
                except Exception as exc:
                    diag["funding_failed_per_symbol"] += 1
                    rejections[f"Funding [{fetch_sym}]: {type(exc).__name__}: {str(exc)[:80]}"] += 1

                pattern, action, is_warning = classify_move(
                    change_1h, oi_change, taker_ratio, spot_change, futures_change, funding
                )
                score, details = score_money_flow(
                    rv, oi_change, taker_ratio, spot_confirmed, compression, breakout_hold, btc_ok
                )
                details.append(f"OI status: {oi_note}")
                details.append(f"Taker status: {taker_note}")

                # FIX 3 - السكور: التأكيدات الاختيارية بتضيف تعديل محدود، والكتم النهائي بره شرط HAS_EXTRA
                # عشان لو extra_confirmations.py اتعطل أو مشتغلش، النتيجة متتغيرش والحماية تفضل شغالة
                if HAS_EXTRA and score >= MIN_SCORE_WATCH - 2:
                    extra_adj = 0
                    extra_notes = []
                    try:
                        m5 = fetch_5m_analysis(ex, fetch_sym)
                        extra_adj += int(m5.get("adj", 0))
                        extra_notes.append(f"5m: {m5.get('note', '')}")
                    except Exception as exc:
                        extra_notes.append(f"5m unavailable: {type(exc).__name__}")
                    try:
                        news = fetch_news(f"{base}/USDT")
                        extra_adj += int(news.get("adj", 0))
                        if news.get("adj", 0):
                            extra_notes.append(f"أخبار: {news.get('note', '')}")
                    except Exception as exc:
                        extra_notes.append(f"News unavailable: {type(exc).__name__}")
                    try:
                        whale = fetch_whale_activity(ex, fetch_sym)
                        extra_adj += int(whale.get("adj", 0))
                        if whale.get("adj", 0):
                            extra_notes.append(f"نشاط صفقات كبيرة: {whale.get('note', '')}")
                    except Exception as exc:
                        extra_notes.append(f"Large trades unavailable: {type(exc).__name__}")
                    # extra_adj محدود [-1, +1] - مش مسموح يرفع 6 لـ 8 لوحده
                    extra_adj = max(-1, min(1, extra_adj))
                    score = max(0, min(10, score + extra_adj))
                    details.extend(extra_notes)
                # --- القيود النهائية: بتطبق دايما بعد كل التعديلات، بره شرط HAS_EXTRA ---
                _strong_final = sum((
                    rv is not None and rv >= 2.0,
                    oi_change is not None and oi_change >= 4,
                    taker_ratio is not None and taker_ratio >= 1.3,
                ))
                if _strong_final < 2 and score >= MIN_SCORE_CONFIRMED:
                    score = 7
                    details.append("تم كتم السكور لـ 7 - عامل واحد فقط (قيد نهائي بعد كل التعديلات)")
                if macro.get("total_adj", 0) <= -2 and score >= MIN_SCORE_CONFIRMED:
                    score = 7
                    details.append("تم كتم السكور لـ 7 - ماكرو سلبي (قيد نهائي بعد كل التعديلات)")
                if futures_only_speculation and score >= MIN_SCORE_CONFIRMED:
                    score = 7
                    details.append("تم كتم السكور لـ 7 - مضاربة عقود بدون تأكيد Spot")

                if score < MIN_SCORE_WATCH:
                    diag["score_below_watch"] += 1
                    rejections["السكور أقل من 6"] += 1
                    continue

                key = f"{base}|{ex_name}"
                previous_state = state.get(key)
                if previous_state and previous_state.get("stage") == "confirmed":
                    continue

                # FIX ب: الدفتر إلزامي لكل التنبيهات - EARLY و CONFIRMED
                # لو الدفتر فشل أو UNKNOWN، مفيش تنبيه خالص. مش بنسميه تحقق صارم ونبعت EARLY من غيره.
                book_ok, book_note = check_book_health(ex, fetch_sym)
                if book_ok:
                    diag["book_pass"] += 1
                else:
                    diag["book_fail_or_unknown"] += 1
                    rejections[f"Order book BLOCKED: {book_note[:90]}"] += 1
                    # حظر كامل: لا EARLY ولا CONFIRMED بدون دفتر سليم
                    continue

                if previous_state and previous_state.get("stage") == "early":
                    # الدفتر إلزامي للترقية برضه، ولو فشل كنا عملنا continue فوق
                    if score < MIN_SCORE_CONFIRMED or not book_ok:
                        continue

                # These are monitoring levels, not an instruction to execute a trade.
                if resistance is not None and breakout_hold:
                    support = resistance
                else:
                    support = min(closes[-6:])
                entry_low = support * 0.99
                entry_high = support * 1.01 if not breakout_hold else current * 1.01
                invalidation = support * 0.96

                item = {
                    "symbol": fetch_sym,
                    "exchange": ex_name,
                    "score": score,
                    "rv_str": f"{rv:.2f}x" if rv is not None else "غير متاح",
                    "oi_str": f"{oi_change:+.2f}%" if oi_change is not None else "غير متاح - " + oi_note,
                    "taker_str": f"{taker_ratio:.2f}" if taker_ratio is not None else "غير متاح",
                    "market_type": market_type,
                    "pattern": f"{pattern} - {action}",
                    "details": ", ".join(details) + f" | دفتر: {book_note}",
                    "entry_low": float(entry_low),
                    "entry_high": float(entry_high),
                    "invalidation": float(invalidation),
                }

                # book_ok مضمون True هنا لأن الفشل بيعمل continue فوق
                if score >= MIN_SCORE_CONFIRMED and book_ok:
                    send_func(format_confirmed_msg(item))
                    state[key] = {
                        "stage": "confirmed",
                        "expires_at": (now + timedelta(hours=WATCH_EXPIRY_HOURS)).isoformat(),
                        "score": score,
                        "symbol": fetch_sym,
                        "exchange": ex_name,
                    }
                    new_confirmed += 1
                    diag["confirmed_sent"] += 1
                else:
                    # If the previous stage was EARLY, it was already sent; no duplicate.
                    if previous_state and previous_state.get("stage") == "early":
                        continue
                    send_func(format_early_msg(item))
                    state[key] = {
                        "stage": "early",
                        "expires_at": (now + timedelta(hours=WATCH_EXPIRY_HOURS)).isoformat(),
                        "score": score,
                        "symbol": fetch_sym,
                        "exchange": ex_name,
                    }
                    new_early += 1
                    diag["early_sent"] += 1

            except Exception as exc:
                diag["errors"] += 1
                rejections[f"Exception {type(exc).__name__}: {str(exc)[:100]}"] += 1
                print(f"Money Flow market error [{ex_name} {fetch_sym}]: {type(exc).__name__}: {exc}")

    save_state(state)
    _save_oi_state(oi_state)
    diag["markets_checked"] = checked
    diag["rejections"] = rejections
    _diagnostic_print(diag)
    # FIX 5: التقرير النهائي بيوضح OI/Funding لكل منصة + فشل كل رمز + عمق الدفتر
    # عشان منخلطش بين زيادة عدد الأسواق (500k) وزيادة جودة الفرص
    # 500k معناه أسواق أكتر، لكن الجودة بتتحدد من السبريد والعمق، مش من العدد
    return {
        "checked": checked,
        "new_early": new_early,
        "new_confirmed": new_confirmed,
        "state_total": len(state),
        "global_assets": selected_count,
        "oi_funding_status": _oi_funding_status,
        "diagnostics": {key: value for key, value in diag.items() if key != "rejections"},
        "rejections": dict(rejections),
    }


def backtest_rules():
    """Fixed reference thresholds; this function does not run a historical backtest."""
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
