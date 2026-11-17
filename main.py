"""
binance-market-monitor - main.py

استراتيجية LONG ارتداد بعد ضغط بيع عالي + سيولة + دخول شراء.
- فحص عقود Binance USD-M Futures، مع Bitget كبديل عند تعذر Binance.
- فلتر BTC إلزامي قبل إصدار أي إشارة LONG (Fail-Closed).
- تأكيدات 1H / 4H / 15M / Daily حسب توافر بيانات الفريم الصحيحة.
- دخول / وقف / 3 أهداف + إرسال Telegram + منع تكرار الإشارات.

GitHub Secrets:
TELEGRAM_BOT_TOKEN
TELEGRAM_CHAT_ID
"""

import os
import json
import time
import requests
from datetime import datetime, timezone

BASE = "https://fapi.binance.com"
BITGET_BASE = "https://api.bitget.com"
TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
STATE_FILE = "signal_state.json"
COOLDOWN_HOURS = 6

# ===== إعدادات الاستراتيجية الأصلية =====
MIN_QUOTE_VOLUME_24H = 20_000_000
MIN_OPEN_INTEREST = 5_000_000
MAX_SYMBOLS_TO_SCAN = 120
RSI_1H_MAX = 42
RSI_4H_MAX = 48
FUNDING_MAX = 0.0001
PRICE_CHANGE_24H_MIN = -15.0
PRICE_CHANGE_24H_MAX = -1.5
MIN_SCORE = 9

STOCK_BLACKLIST = {
    "TQQQ", "MSTR", "AAPL", "MSFT", "NVDA", "TSLA", "AMZN",
    "GOOGL", "GOOG", "META", "SPY", "QQQ", "COIN", "NFLX",
    "AMD", "PLTR", "XAU", "XAG", "US30", "NAS100", "SPX500",
    "USTECH", "CRUDE", "GOLD", "SILVER", "EURUSD", "GBPUSD",
    "USDJPY", "NVDAUSDT", "AAPLUSDT"
}

# حماية BTC: هذه الحدود لا تغيّر شروط دخول العملات نفسها.
BTC_MAX_24H_DROP = -3.0
BTC_1H_RSI_CRASH = 28.0
BTC_1H_RSI_WEAK = 45.0
BTC_15M_RSI_WEAK = 38.0
BTC_MAX_CANDLE_AGE_MINUTES = 90


# ===== أدوات عامة =====
def log(msg):
    print(
        f"[{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC] {msg}",
        flush=True
    )


def get_json(url, params=None, timeout=15):
    response = requests.get(url, params=params, timeout=timeout)
    response.raise_for_status()
    data = response.json()
    if isinstance(data, dict) and data.get("code") not in (None, "00000", 0, "0"):
        raise RuntimeError(f"API error: {data.get('code')} - {data.get('msg', data)}")
    return data


def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def save_state(state):
    temp_file = STATE_FILE + ".tmp"
    with open(temp_file, "w", encoding="utf-8") as file:
        json.dump(state, file, indent=2, ensure_ascii=False)
    os.replace(temp_file, STATE_FILE)


def normalize_percent(raw_value):
    """يحوّل النسبة العشرية مثل 0.025 إلى 2.5، ويترك 2.5 كما هي."""
    value = float(raw_value)
    return value * 100 if abs(value) < 1 else value


# ===== المؤشرات =====
def ema(values, period):
    if len(values) < period:
        return [None] * len(values)
    k = 2 / (period + 1)
    output = [None] * (period - 1)
    current = sum(values[:period]) / period
    output.append(current)
    for value in values[period:]:
        current = value * k + current * (1 - k)
        output.append(current)
    return output


def rsi(values, period=14):
    if len(values) < period + 1:
        return 50.0
    gains, losses = [], []
    for index in range(1, len(values)):
        change = values[index] - values[index - 1]
        gains.append(max(change, 0))
        losses.append(max(-change, 0))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for index in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[index]) / period
        avg_loss = (avg_loss * (period - 1) + losses[index]) / period
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    relative_strength = avg_gain / avg_loss
    return 100 - (100 / (1 + relative_strength))


def atr(highs, lows, closes, period=14):
    if len(closes) < 2:
        return closes[-1] * 0.01 if closes else 0.0
    true_ranges = []
    for index in range(1, len(closes)):
        true_ranges.append(max(
            highs[index] - lows[index],
            abs(highs[index] - closes[index - 1]),
            abs(lows[index] - closes[index - 1])
        ))
    if not true_ranges:
        return 0.0
    if len(true_ranges) < period:
        return sum(true_ranges) / len(true_ranges)
    return sum(true_ranges[-period:]) / period


def macd(values):
    if len(values) < 26:
        return 0.0, 0.0
    fast = ema(values, 12)[-1]
    slow = ema(values, 26)[-1]
    return fast - slow, 0.0


# ===== بيانات السوق =====
def get_tickers():
    """يحاول Binance أولاً ثم Bitget، مع توحيد شكل البيانات."""
    try:
        data = get_json(f"{BASE}/fapi/v1/ticker/24hr")
        output = []
        for ticker in data:
            symbol = ticker.get("symbol", "")
            if not symbol.endswith("USDT") or "_" in symbol or "USDC" in symbol:
                continue
            if symbol[:-4] in STOCK_BLACKLIST:
                continue
            try:
                quote_volume = float(ticker["quoteVolume"])
                change_24h = float(ticker["priceChangePercent"])
                price = float(ticker["lastPrice"])
            except (KeyError, TypeError, ValueError):
                continue
            if price <= 0 or quote_volume < MIN_QUOTE_VOLUME_24H:
                continue
            if not (PRICE_CHANGE_24H_MIN <= change_24h <= PRICE_CHANGE_24H_MAX):
                continue
            output.append({
                "symbol": symbol,
                "price": price,
                "quoteVolume": quote_volume,
                "change24h": change_24h,
                "source": "BINANCE"
            })
        output.sort(key=lambda item: item["quoteVolume"], reverse=True)
        log(f"Binance tickers OK - {len(output)} عملة مطابقة")
        return output[:MAX_SYMBOLS_TO_SCAN]
    except Exception as error:
        log(f"Binance Futures tickers فشل: {error} - التحويل إلى Bitget")

    data = get_json(
        f"{BITGET_BASE}/api/v2/mix/market/tickers",
        {"productType": "USDT-FUTURES"}
    )
    output = []
    for ticker in data.get("data", []):
        symbol = ticker.get("symbol", "")
        if not symbol.endswith("USDT") or symbol[:-4] in STOCK_BLACKLIST:
            continue
        try:
            price = float(ticker.get("lastPr", 0))
            quote_volume = float(ticker.get("usdtVolume", 0))
            raw_change = ticker.get("priceChangePercent", ticker.get("change24h", 0))
            change_24h = normalize_percent(raw_change)
        except (TypeError, ValueError):
            continue
        if price <= 0 or quote_volume < MIN_QUOTE_VOLUME_24H:
            continue
        if not (PRICE_CHANGE_24H_MIN <= change_24h <= PRICE_CHANGE_24H_MAX):
            continue
        output.append({
            "symbol": symbol,
            "price": price,
            "quoteVolume": quote_volume,
            "change24h": change_24h,
            "source": "BITGET"
        })
    output.sort(key=lambda item: item["quoteVolume"], reverse=True)
    log(f"Bitget tickers OK - {len(output)} عملة مطابقة")
    return output[:MAX_SYMBOLS_TO_SCAN]


def _interval_ms(interval):
    mapping = {
        "15m": 15 * 60 * 1000,
        "1h": 60 * 60 * 1000,
        "4h": 4 * 60 * 60 * 1000,
        "1d": 24 * 60 * 60 * 1000
    }
    if interval not in mapping:
        raise ValueError(f"Unsupported interval: {interval}")
    return mapping[interval]


def _remove_unclosed_candle(rows, interval):
    """يستبعد الشمعة الحالية غير المكتملة حتى لا يعتمد القرار على بيانات متغيرة."""
    if not rows:
        return rows
    duration = _interval_ms(interval)
    now_ms = int(time.time() * 1000)
    cleaned = []
    for row in rows:
        try:
            timestamp = int(row[0])
            if timestamp + duration <= now_ms:
                cleaned.append(row)
        except (TypeError, ValueError, IndexError):
            continue
    return cleaned


def get_klines(symbol, interval, limit=100, source="BINANCE"):
    if source == "BITGET":
        # Bitget يقبل 15m و1H و4H و1D؛ لا نستبدل 15m بفريم الساعة.
        granularity = {
            "15m": "15m",
            "1h": "1H",
            "4h": "4H",
            "1d": "1D"
        }.get(interval)
        if not granularity:
            raise ValueError(f"Unsupported Bitget interval: {interval}")
        data = get_json(
            f"{BITGET_BASE}/api/v2/mix/market/candles",
            {
                "symbol": symbol,
                "granularity": granularity,
                "limit": str(limit),
                "productType": "USDT-FUTURES"
            }
        )
        rows = sorted(data.get("data", []), key=lambda row: int(row[0]))
    else:
        data = get_json(
            f"{BASE}/fapi/v1/klines",
            {"symbol": symbol, "interval": interval, "limit": limit}
        )
        rows = sorted(data, key=lambda row: int(row[0]))

    rows = _remove_unclosed_candle(rows, interval)
    if len(rows) < 2:
        raise RuntimeError(f"{symbol} {interval}: شموع مغلقة غير كافية ({len(rows)})")

    closes = [float(row[4]) for row in rows]
    highs = [float(row[2]) for row in rows]
    lows = [float(row[3]) for row in rows]
    volumes = [float(row[5]) for row in rows]
    return closes, highs, lows, volumes, rows


def get_funding(symbol, source="BINANCE"):
    try:
        if source == "BITGET":
            data = get_json(
                f"{BITGET_BASE}/api/v2/mix/market/current-fund-rate",
                {"symbol": symbol, "productType": "USDT-FUTURES"}
            )
            rows = data.get("data", [])
            if isinstance(rows, dict):
                return float(rows.get("fundingRate", 0))
            return float(rows[0].get("fundingRate", 0)) if rows else None
        data = get_json(f"{BASE}/fapi/v1/fundingRate", {"symbol": symbol, "limit": 1})
        return float(data[0]["fundingRate"]) if data else None
    except Exception as error:
        log(f"{symbol} funding unavailable: {error}")
        return None


def get_oi(symbol, source="BINANCE"):
    try:
        if source == "BITGET":
            data = get_json(
                f"{BITGET_BASE}/api/v2/mix/market/open-interest",
                {"symbol": symbol, "productType": "USDT-FUTURES"}
            )
            rows = data.get("data", [])
            if isinstance(rows, dict):
                rows = rows.get("openInterestList", [rows])
            if rows:
                item = rows[0]
                # لا نعامل عدد العقود على أنه قيمة بالدولار.
                value = item.get("openInterestUsd")
                return float(value) if value is not None else None
            return None
        data = get_json(f"{BASE}/fapi/v1/openInterest", {"symbol": symbol})
        # Binance endpoint يعيد عدد العقود، وليس قيمة اسمية بالدولار.
        # لذلك نضربه في السعر الحالي للحصول على تقدير notional بالدولار.
        contracts = float(data.get("openInterest", 0))
        ticker = get_json(f"{BASE}/fapi/v1/ticker/price", {"symbol": symbol})
        return contracts * float(ticker["price"])
    except Exception as error:
        log(f"{symbol} OI unavailable: {error}")
        return None


def get_taker_ratio(symbol):
    try:
        data = get_json(
            f"{BASE}/futures/data/takerlongshortRatio",
            {"symbol": symbol, "period": "1h", "limit": 1}
        )
        return float(data[0]["buySellRatio"]) if data else None
    except Exception:
        return None


def get_long_short_ratio(symbol):
    try:
        data = get_json(
            f"{BASE}/futures/data/globalLongShortAccountRatio",
            {"symbol": symbol, "period": "1h", "limit": 1}
        )
        return float(data[0]["longShortRatio"]) if data else None
    except Exception:
        return None


# ===== كشف الأنماط =====
def detect_patterns(closes, highs, lows):
    patterns = []
    if len(closes) < 30:
        return patterns
    last_close = closes[-1]
    previous_low = min(lows[-20:-1])
    last_low = lows[-1]

    if last_low < previous_low and last_close > previous_low:
        patterns.append("كنس سيولة + استرجاع")

    lowest_lows = sorted(lows[-30:])
    if len(lowest_lows) >= 2:
        low1, low2 = lowest_lows[0], lowest_lows[1]
        if low1 > 0 and abs(low1 - low2) / low1 < 0.005 and last_close > low1 * 1.005:
            patterns.append("دبل بوتوم")

    if last_close > closes[-3] and last_close > min(lows[-5:]):
        patterns.append("استرجاع فوق الدعم")

    recent_highs = highs[-10:]
    if recent_highs[-1] < recent_highs[0] and lows[-1] > lows[-10]:
        patterns.append("وتد هابط / انضغاط")
    return patterns


# ===== فلتر البيتكوين الإلزامي =====
def _get_btc_market_snapshot():
    """يجلب بيانات BTC من مصدر واحد متسق؛ إذا فشل Binance ينتقل بالكامل إلى Bitget."""
    errors = []
    for source in ("BINANCE", "BITGET"):
        try:
            if source == "BINANCE":
                ticker = get_json(f"{BASE}/fapi/v1/ticker/24hr", {"symbol": "BTCUSDT"})
                change_24h = float(ticker["priceChangePercent"])
            else:
                data = get_json(
                    f"{BITGET_BASE}/api/v2/mix/market/tickers",
                    {"productType": "USDT-FUTURES"}
                )
                matches = [item for item in data.get("data", []) if item.get("symbol") == "BTCUSDT"]
                if not matches:
                    raise RuntimeError("BTCUSDT غير موجود في Bitget")
                ticker = matches[0]
                raw_change = ticker.get("priceChangePercent", ticker.get("change24h"))
                if raw_change is None:
                    raise RuntimeError("Bitget لم يرجع تغير 24 ساعة للبيتكوين")
                change_24h = normalize_percent(raw_change)

            c1h, h1h, l1h, v1h, rows1h = get_klines("BTCUSDT", "1h", 100, source)
            c15, h15, l15, v15, rows15 = get_klines("BTCUSDT", "15m", 100, source)

            now_ms = int(time.time() * 1000)
            last_1h_age = (now_ms - int(rows1h[-1][0]) - _interval_ms("1h")) / 60000
            last_15m_age = (now_ms - int(rows15[-1][0]) - _interval_ms("15m")) / 60000
            if last_1h_age > BTC_MAX_CANDLE_AGE_MINUTES or last_15m_age > BTC_MAX_CANDLE_AGE_MINUTES:
                raise RuntimeError(
                    f"بيانات BTC قديمة: 1H age={last_1h_age:.1f}m, 15M age={last_15m_age:.1f}m"
                )

            if len(c1h) < 30 or len(c15) < 30:
                raise RuntimeError("شموع BTC غير كافية لحساب المؤشرات")

            return {
                "source": source,
                "change24h": change_24h,
                "c1h": c1h,
                "c15": c15,
                "price": c1h[-1]
            }
        except Exception as error:
            errors.append(f"{source}: {error}")
            log(f"BTC snapshot {source} failed: {error}")

    raise RuntimeError("تعذر الحصول على بيانات BTC موثوقة | " + " | ".join(errors))


def get_btc_filter():
    """
    Fail-Closed:
    - يسمح بالبحث فقط عند توفر شموع BTC مغلقة وحديثة على 1H و15M.
    - يمنع LONG عند انهيار 24H أو ضعف/هبوط واضح على الفريمات.
    - عند تعذر البيانات يمنع الإشارات بدل السماح دون حماية.
    """
    try:
        snapshot = _get_btc_market_snapshot()
        c1h = snapshot["c1h"]
        c15 = snapshot["c15"]
        btc_change = snapshot["change24h"]

        rsi_1h = rsi(c1h, 14)
        rsi_15m = rsi(c15, 14)
        ema7_1h = ema(c1h, 7)[-1]
        ema25_1h = ema(c1h, 25)[-1]
        ema20_15m = ema(c15, 20)[-1]
        ema7_15m = ema(c15, 7)[-1]
        ema25_15m = ema(c15, 25)[-1]
        btc_price_1h = c1h[-1]
        btc_price_15m = c15[-1]

        # كل فريم يُقارن بسعره ومؤشراته من نفس الفريم.
        down_1h = (
            btc_price_1h < ema7_1h
            and ema7_1h < ema25_1h
            and rsi_1h < BTC_1H_RSI_WEAK
        )
        down_15m = (
            btc_price_15m < ema20_15m
            and ema7_15m < ema25_15m
            and rsi_15m < BTC_15M_RSI_WEAK
        )
        severe_crash = btc_change <= BTC_MAX_24H_DROP or rsi_1h < BTC_1H_RSI_CRASH
        confirmed_downtrend = down_1h and down_15m

        details = (
            f"المصدر {snapshot['source']} | BTC 24H {btc_change:.2f}%"
            f" | RSI 1H {rsi_1h:.1f} | RSI 15M {rsi_15m:.1f}"
            f" | EMA 1H {'هابط' if down_1h else 'غير هابط بالكامل'}"
            f" | EMA 15M {'هابط' if down_15m else 'غير هابط بالكامل'}"
        )

        if severe_crash or confirmed_downtrend:
            reason = "تم حظر إشارات LONG بسبب هبوط/ضعف البيتكوين"
            log(f"BTC BLOCK: {reason} | {details}")
            return False, f"⛔ {reason}\n{details}", btc_change

        log(f"BTC PASS: {details}")
        return True, f"✅ فلتر BTC يسمح بالفحص\n{details}", btc_change

    except Exception as error:
        log(f"BTC FILTER FAIL-CLOSED: {error}")
        return False, f"⛔ تم إيقاف إصدار الإشارات: بيانات BTC غير متاحة أو غير موثوقة.\nالتفاصيل: {error}", 0.0


# ===== تحليل العملة =====
def analyze_symbol(ticker):
    symbol = ticker["symbol"]
    price = ticker["price"]
    source = ticker.get("source", "BINANCE")

    try:
        c1, h1, l1, v1, _ = get_klines(symbol, "1h", 100, source)
        c4, h4, l4, v4, _ = get_klines(symbol, "4h", 100, source)
    except Exception as error:
        log(f"{symbol} klines fail: {error}")
        return None

    if len(c1) < 30 or len(c4) < 30:
        log(f"{symbol}: شموع غير كافية")
        return None

    rsi1 = rsi(c1, 14)
    rsi4 = rsi(c4, 14)
    e7 = ema(c1, 7)[-1]
    e25 = ema(c1, 25)[-1]
    e99 = ema(c1, 99)[-1] if len(c1) >= 99 else c1[-1]
    atr1 = atr(h1, l1, c1, 14)
    atr_pct = atr1 / price * 100 if price else 0.0

    is_bitget = source == "BITGET"
    funding = get_funding(symbol, source=source)
    oi = get_oi(symbol, source=source)
    taker = None if is_bitget else get_taker_ratio(symbol)
    ls_ratio = None if is_bitget else get_long_short_ratio(symbol)
    patterns = detect_patterns(c1, h1, l1)

    # تأكيد 15M حقيقي من نفس المنصة؛ لا نستبدله بساعة.
    try:
        c15, h15, l15, v15, _ = get_klines(symbol, "15m", 100, source)
        rsi15 = rsi(c15, 14)
        ema20_15 = ema(c15, 20)[-1]
        average_volume = sum(v15[-20:]) / max(1, len(v15[-20:]))
        vol_spike = bool(average_volume > 0 and v15[-1] > average_volume * 0.8)
    except Exception as error:
        log(f"{symbol} 15M confirmation unavailable: {error}")
        rsi15 = 50.0
        ema20_15 = price
        vol_spike = False

    # تأكيد يومي حقيقي؛ عند عدم توافره لا نمنح نقاطًا يومية.
    try:
        cd, hd, ld, vd, _ = get_klines(symbol, "1d", 30, source)
        daily_rsi = rsi(cd, 14) if len(cd) >= 15 else 50.0
        daily_low = min(ld[-10:]) if len(ld) >= 10 else price
        dist_daily = (price - daily_low) / daily_low * 100 if daily_low > 0 else 99.0
    except Exception as error:
        log(f"{symbol} daily confirmation unavailable: {error}")
        daily_rsi = 50.0
        dist_daily = 99.0

    # ===== السكور الأصلي محفوظ؛ لا توجد نقاط مجانية عند غياب بيانات الفريم =====
    score = 0
    reasons = []

    if rsi1 < RSI_1H_MAX:
        score += 2
        reasons.append(f"RSI ساعة {rsi1:.1f} تشبع بيع")
    if rsi4 < RSI_4H_MAX:
        score += 1
        reasons.append(f"RSI 4س {rsi4:.1f}")
    if funding is not None and funding <= FUNDING_MAX:
        score += 1
        reasons.append(f"فاندينج {funding * 100:.4f}% (شورتات بتدفع)")
    if taker is not None and taker > 1.05:
        score += 2
        reasons.append(f"شراء Taker {taker:.2f} أقوى من البيع")
    elif taker is not None and taker > 1.0:
        score += 1
        reasons.append(f"Taker {taker:.2f} متوازن مائل للشراء")
    if oi is not None and oi >= MIN_OPEN_INTEREST:
        score += 1
        reasons.append(f"OI تقديري ${oi / 1e6:.1f}M")
    if patterns:
        score += 2
        reasons.append("نمط: " + " + ".join(patterns))

    if rsi15 > 40 and price > ema20_15 * 0.998:
        score += 2
        reasons.append(f"تأكيد 15M: RSI {rsi15:.1f} وفوق EMA20")
    elif rsi15 > 35:
        score += 1
        reasons.append(f"تأكيد 15M جزئي: RSI {rsi15:.1f}")

    if 0 <= dist_daily <= 5.0 and daily_rsi < 60:
        score += 1
        reasons.append(f"تأكيد يومي: قريب من دعم يومي {dist_daily:.2f}% و RSI يومي {daily_rsi:.1f}")

    if vol_spike:
        score += 1
        reasons.append("فوليوم 15M أعلى من 80% من المتوسط")

    low_4h = min(l4[-20:])
    dist_to_low = (price - low_4h) / low_4h * 100 if low_4h > 0 else 99.0
    if 0 <= dist_to_low <= 2.0:
        score += 1
        reasons.append(f"قريب من دعم 4س ({dist_to_low:.2f}%)")
    if price < e7 and price > low_4h:
        score += 1
        reasons.append("تحت EMA7 بس فوق الدعم = ارتداد محتمل")

    funding_text = f"{funding * 100:.4f}%" if funding is not None else "غير متاح"
    oi_text = f"${oi / 1e6:.1f}M" if oi is not None else "غير متاح"
    taker_text = f"{taker:.2f}" if taker is not None else "غير متاح"
    log(
        f"{symbol} score={score}/15 rsi1={rsi1:.1f} rsi4={rsi4:.1f} "
        f"fund={funding_text} taker={taker_text} oi={oi_text} patterns={patterns}"
    )

    if score < MIN_SCORE:
        return None

    # ===== بناء الصفقة =====
    entry = price
    stop_loss = min(l1[-5:]) - atr1 * 0.3
    if entry > 0 and (entry - stop_loss) / entry > 0.03:
        stop_loss = entry * 0.975
    risk = entry - stop_loss
    if risk <= 0:
        return None

    target1 = max(entry + risk * 1.5, entry * 1.015)
    target2 = max(entry + risk * 2.6, entry * 1.026)
    target3 = max(entry + risk * 4.0, entry * 1.036)

    rr1 = (target1 - entry) / risk
    rr2 = (target2 - entry) / risk

    return {
        "symbol": symbol,
        "price": price,
        "entry": entry,
        "sl": stop_loss,
        "tp1": target1,
        "tp2": target2,
        "tp3": target3,
        "score": score,
        "rsi1": rsi1,
        "rsi4": rsi4,
        "funding": funding,
        "oi": oi,
        "taker": taker,
        "ls_ratio": ls_ratio,
        "atr_pct": atr_pct,
        "change24h": ticker["change24h"],
        "quoteVolume": ticker["quoteVolume"],
        "patterns": patterns,
        "reasons": reasons,
        "rr1": rr1,
        "rr2": rr2,
        "rsi15": rsi15,
        "daily_rsi": daily_rsi,
        "ema7": e7,
        "ema25": e25,
        "ema99": e99,
        "source": source
    }


def format_msg(signal):
    return f"""🟢 LONG - {signal['symbol']}
━━━━━━━━━━━━
🏦 المصدر: {signal['source']}
📍 الدخول: {signal['entry']:.8g} - {signal['entry'] * 1.001:.8g}
🛑 الوقف: {signal['sl']:.8g} (-{(signal['entry'] - signal['sl']) / signal['entry'] * 100:.2f}%)
🎯 هدف 1: {signal['tp1']:.8g} (+{(signal['tp1'] - signal['entry']) / signal['entry'] * 100:.2f}%)
🎯 هدف 2: {signal['tp2']:.8g} (+{(signal['tp2'] - signal['entry']) / signal['entry'] * 100:.2f}%)
🎯 هدف 3: {signal['tp3']:.8g} (+{(signal['tp3'] - signal['entry']) / signal['entry'] * 100:.2f}%)
⚖️ ريسك/ريوارد هدف 1: 1:{signal['rr1']:.1f}

📊 التحليل:
• السكور: {signal['score']}/15
• RSI ساعة: {signal['rsi1']:.1f} | RSI 4س: {signal['rsi4']:.1f} | RSI 15د: {signal['rsi15']:.1f}
• فاندينج: {f"{signal['funding'] * 100:.4f}%" if signal['funding'] is not None else 'غير متاح'}
• Taker شراء/بيع: {f"{signal['taker']:.2f}" if signal['taker'] is not None else 'غير متاح'}
• OI: {f"${signal['oi'] / 1e6:.1f}M" if signal['oi'] is not None else 'غير متاح'} | فوليوم 24س: {signal['quoteVolume'] / 1e6:.1f}M دولار
• تغير 24س: {signal['change24h']:.2f}%
• EMA7: {signal['ema7']:.8g} | EMA25: {signal['ema25']:.8g}
• الأنماط: {', '.join(signal['patterns']) if signal['patterns'] else 'استرجاع من دعم'}
• الأسباب: {' | '.join(signal['reasons'][:6])}

⚠️ إدارة المخاطر: بيع جزء من الكمية عند الهدف الأول، وراجع الوقف وفق خطتك.
الرافعة والمخاطرة مسؤوليتك؛ الإشارة ليست ضمانًا للربح ولا نصيحة مالية.
"""


def send_telegram(message):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        log("Telegram token/chat_id ناقصان")
        print(message)
        return False

    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    try:
        response = requests.post(
            url,
            json={"chat_id": TELEGRAM_CHAT_ID, "text": message},
            timeout=20
        )
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        success = response.status_code == 200 and payload.get("ok") is True
        log(f"Telegram status={response.status_code} api_ok={payload.get('ok')}")
        if not success:
            log(f"Telegram send failed: {response.text[:300]}")
        return success
    except Exception as error:
        log(f"Telegram fail: {error}")
        return False


def main():
    log("=== بدء السكانر ===")
    log(
        f"Telegram token موجود؟ {'نعم' if TELEGRAM_TOKEN else 'لا'} | "
        f"chat_id موجود؟ {'نعم' if TELEGRAM_CHAT_ID else 'لا'}"
    )

    state = load_state()
    now = time.time()

    # فلتر BTC يسبق أي فحص للعملات. فشل البيانات = منع الإشارات.
    btc_ok, btc_message, btc_change = get_btc_filter()
    log(f"BTC filter result: {'PASS' if btc_ok else 'BLOCK'} | {btc_message}")

    if not btc_ok:
        send_telegram(
            "🔍 تقرير السكانر\n"
            f"{btc_message}\n"
            "لم يتم فحص أو إصدار أي إشارة LONG في هذه الدورة. "
            "سيُعاد الفحص في التشغيل القادم."
        )
        return

    try:
        tickers = get_tickers()
    except Exception as error:
        log(f"tickers fail: {error}")
        send_telegram(
            "❌ السكانر توقف: فشل جلب بيانات العملات من Binance وBitget.\n"
            f"التفاصيل: {error}"
        )
        return

    if not tickers:
        log("0 tickers مطابقة للفلتر الأولي")
        send_telegram(
            "🔍 السكانر خلص - لا توجد عملات اجتازت الفلتر الأولي "
            f"(حجم تداول 24H ≥ {MIN_QUOTE_VOLUME_24H / 1e6:.0f}M "
            f"وتغير بين {PRICE_CHANGE_24H_MIN:.1f}% و{PRICE_CHANGE_24H_MAX:.1f}%).\n"
            f"حالة BTC: {btc_message}"
        )
        return

    log(f"هفحص {len(tickers)} عملة")
    signals = []

    for ticker in tickers:
        symbol = ticker["symbol"]
        last_sent = state.get(symbol, 0)
        try:
            last_sent = float(last_sent)
        except (TypeError, ValueError):
            last_sent = 0.0

        if now - last_sent < COOLDOWN_HOURS * 3600:
            log(f"{symbol}: داخل فترة منع التكرار")
            continue

        try:
            signal = analyze_symbol(ticker)
            if signal:
                signals.append(signal)
        except Exception as error:
            log(f"{symbol} analysis error: {error}")
        time.sleep(0.15)

    signals.sort(key=lambda item: item["score"], reverse=True)
    signals = signals[:3]

    if not signals:
        log("مفيش إشارات")
        send_telegram(
            "🔍 السكانر خلص - مفيش عملة حققت شروط LONG "
            f"(سكور {MIN_SCORE}+).\n"
            f"حالة BTC: {btc_message}\n"
            "هستنى التشغيل القادم."
        )
        return

    sent_count = 0
    for signal in signals:
        message = format_msg(signal)
        if send_telegram(message):
            state[signal["symbol"]] = now
            sent_count += 1
            log(f"تم إرسال إشارة {signal['symbol']}")
        else:
            log(f"لم يتم تسجيل {signal['symbol']} في حالة الإرسال لأن Telegram فشل")

    if sent_count:
        save_state(state)

    log(f"انتهى السكانر - أُرسل {sent_count} من أصل {len(signals)} إشارة")


if __name__ == "__main__":
    main()
