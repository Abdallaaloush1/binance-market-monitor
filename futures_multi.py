import time
from datetime import datetime, timezone

import ccxt

# Multi-exchange perpetual futures scanner.
# Public market data only. No API keys and no order execution.

MIN_QUOTE_VOLUME = 5_000_000
MAX_SYMBOLS = 80
UNIVERSE_SIZE = 150
MAX_SPREAD = 0.001
MIN_ATR_PCT = 0.25
MAX_ATR_PCT = 6.0
FEE_RATE = 0.001
SLIPPAGE_RATE = 0.0005
COST_PER_SIDE = FEE_RATE + SLIPPAGE_RATE
MIN_RISK_PCT = 0.003
MAX_RISK_PCT = 0.025
MAX_ENTRY_DRIFT_R = 0.25
DEPTH_LIMIT = 100
BOOK_RANGE = 0.001
MIN_BOOK_SIDE_USDT = 10_000
MAX_SAVED_SIGNALS = 2000
MAX_SIGNAL_AGE_MS = 8 * 60 * 1000

# --- استراتيجية الارتداد LONG بعد ضغط بيع - الجديدة ---
REVERSAL_ENABLED = True
REVERSAL_MIN_DROP_24H = -15.0
REVERSAL_MAX_DROP_24H = -2.0
REVERSAL_RSI_1H_MAX = 42
REVERSAL_RSI_4H_MAX = 48
REVERSAL_RSI_5M_MIN = 32
REVERSAL_RSI_5M_MAX = 58
REVERSAL_FUNDING_MAX = 0.0001  # فاندينج سالب او قريب من صفر

# الترند مقفول - ارتداد فقط
TREND_ENABLED = False
REVERSAL_ONLY = True

TIMEFRAME_MAP = {"1h": "1h", "15m": "15m", "5m": "5m"}

EXCHANGE_IDS = ("okx", "bitget", "gate")  # شلنا Bybit 403 و Hyperliquid USDC

STABLE_BASE_ASSETS = {
    "USDC", "FDUSD", "TUSD", "USDP", "USDE", "DAI", "USDS",
    "BUSD", "EUR", "USTC", "USD1", "RLUSD", "RWUSD", "USDD",
    "PYUSD", "USDX", "USDT", "GUSD", "FRAX", "LUSD", "SUSD",
    "USDK", "EURC", "EURI", "AEUR", "XAUT", "PAXG"
}


def _ema(values, period):
    if len(values) < period:
        return []
    multiplier = 2 / (period + 1)
    out = [None] * (period - 1)
    current = sum(values[:period]) / period
    out.append(current)
    for value in values[period:]:
        current = (value - current) * multiplier + current
        out.append(current)
    return out


def _rsi(values, period=14):
    if len(values) <= period:
        return None
    changes = [values[i] - values[i - 1] for i in range(1, len(values))]
    gains = [max(x, 0) for x in changes]
    losses = [max(-x, 0) for x in changes]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_gain == 0 and avg_loss == 0:
        return 50.0
    if avg_loss == 0:
        return 100.0
    if avg_gain == 0:
        return 0.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def _macd_histogram(values):
    fast = _ema(values, 12)
    slow = _ema(values, 26)
    if not fast or not slow:
        return None
    line = [None if fast[i] is None or slow[i] is None else fast[i] - slow[i] for i in range(len(values))]
    valid = [x for x in line if x is not None]
    signal = _ema(valid, 9)
    return valid[-1] - signal[-1] if signal else None


def _atr(candles, period=14):
    ranges = []
    for i in range(1, len(candles)):
        high = candles[i][2]; low = candles[i][3]; previous_close = candles[i - 1][4]
        ranges.append(max(high - low, abs(high - previous_close), abs(low - previous_close)))
    if len(ranges) < period:
        return None
    value = sum(ranges[:period]) / period
    for item in ranges[period:]:
        value = (value * (period - 1) + item) / period
    return value


def _indicators(candles):
    if len(candles) < 210:
        return None
    closes = [x[4] for x in candles]
    volumes = [x[5] for x in candles]
    e20 = _ema(closes, 20); e50 = _ema(closes, 50); e200 = _ema(closes, 200)
    current_rsi = _rsi(closes); current_macd = _macd_histogram(closes)
    if (not e20 or not e50 or not e200 or current_rsi is None or current_macd is None):
        return None
    prior = volumes[-21:-1]
    avg_volume = sum(prior) / len(prior) if prior else 0
    return {"close": closes[-1], "ema20": e20[-1], "ema50": e50[-1], "ema200": e200[-1], "rsi": current_rsi, "macd_hist": current_macd, "volume_ok": (avg_volume > 0 and volumes[-1] > avg_volume)}


def _trend(data):
    if (data["close"] > data["ema20"] > data["ema50"] and data["close"] > data["ema200"] and data["rsi"] > 45):
        return "LONG"
    if (data["close"] < data["ema20"] < data["ema50"] and data["close"] < data["ema200"] and data["rsi"] < 55):
        return "SHORT"
    return None


def _setup(data, direction):
    if direction == "LONG":
        return (data["close"] > data["ema20"] > data["ema50"] and data["macd_hist"] > 0 and 50 <= data["rsi"] <= 70)
    return (data["close"] < data["ema20"] < data["ema50"] and data["macd_hist"] < 0 and 30 <= data["rsi"] <= 50)


def _confirm(data, vwap, direction):
    common = data["volume_ok"] and vwap is not None
    if direction == "LONG":
        return (common and data["close"] > data["ema20"] > data["ema50"] and data["macd_hist"] > 0 and 50 <= data["rsi"] <= 68 and data["close"] > vwap)
    return (common and data["close"] < data["ema20"] < data["ema50"] and data["macd_hist"] < 0 and 32 <= data["rsi"] <= 50 and data["close"] < vwap)


def _trade(candles, direction):
    current_atr = _atr(candles)
    if current_atr is None:
        return None
    entry = candles[-1][4]
    if direction == "LONG":
        stop = (min(x[3] for x in candles[-12:]) - 0.2 * current_atr)
        if stop <= 0 or stop >= entry:
            return None
        risk = (entry * (1 + COST_PER_SIDE) - stop * (1 - COST_PER_SIDE))
        target = (entry * (1 + COST_PER_SIDE) + 2 * risk) / (1 - COST_PER_SIDE)
        reward = (target * (1 - COST_PER_SIDE) - entry * (1 + COST_PER_SIDE))
    else:
        stop = (max(x[2] for x in candles[-12:]) + 0.2 * current_atr)
        if stop <= entry:
            return None
        risk = (stop * (1 + COST_PER_SIDE) - entry * (1 - COST_PER_SIDE))
        target = (entry * (1 - COST_PER_SIDE) - 2 * risk) / (1 + COST_PER_SIDE)
        reward = (entry * (1 - COST_PER_SIDE) - target * (1 + COST_PER_SIDE))
        if target <= 0 or target >= entry:
            return None
    risk_pct = abs(entry - stop) / entry
    net_rr = reward / risk if risk > 0 else 0
    if (not MIN_RISK_PCT <= risk_pct <= MAX_RISK_PCT or net_rr < 2):
        return None
    return {"entry": entry, "stop": stop, "target": target, "risk_pct": risk_pct * 100, "net_rr": net_rr}


# =========================================================
# NEW: الارتداد LONG بعد ضغط بيع - للفيوتشر
# =========================================================
def _detect_sweep(candles):
    # candles: CCXT [ts, open, high, low, close, vol]
    if len(candles) < 25:
        return False
    prev_low = min(x[3] for x in candles[-21:-1])
    last = candles[-1]
    return last[3] < prev_low and last[4] > prev_low

def _detect_double_bottom(candles):
    if len(candles) < 30:
        return False
    lows = [x[3] for x in candles[-30:]]
    s = sorted(lows)
    l1, l2 = s[0], s[1]
    return abs(l1 - l2) / l1 < 0.005 and candles[-1][4] > l1 * 1.005

def _detect_reclaim(candles):
    if len(candles) < 5:
        return False
    return candles[-1][4] > candles[-2][4] and candles[-1][4] > min(x[3] for x in candles[-5:])

def _reversal_check_1h(d1, change_24h, c1, funding_rate):
    if d1 is None:
        return False, []
    reasons = []
    if not (REVERSAL_MIN_DROP_24H <= change_24h <= REVERSAL_MAX_DROP_24H):
        return False, []
    reasons.append(f"نزول 24س {change_24h:.2f}% = ضغط بيع")
    if d1["rsi"] > REVERSAL_RSI_1H_MAX:
        return False, []
    reasons.append(f"RSI 1H {d1['rsi']:.1f} تشبع بيع")
    if not (d1["close"] < d1["ema20"] and d1["close"] < d1["ema50"]):
        return False, []
    reasons.append("تحت EMA20 و EMA50")
    # فاندينج: لو متاح لازم يكون سالب او قريب من صفر = شورتات كتير
    if funding_rate is not None and funding_rate > REVERSAL_FUNDING_MAX:
        return False, []
    if funding_rate is not None:
        reasons.append(f"فاندينج {funding_rate*100:.4f}% (شورتات بتدفع)")
    # الانماط كلها للتأكيد فقط - مش شرط اساسي
    # في عملات بتهبط وترتد من غير نمط كلاسيكي
    sweep = _detect_sweep(c1); dbl = _detect_double_bottom(c1); recl = _detect_reclaim(c1)
    if sweep:
        reasons.append("نمط: كنس سيولة + استرجاع (تأكيد)")
    if dbl:
        reasons.append("نمط: دبل بوتوم (تأكيد)")
    if recl:
        reasons.append("نمط: استرجاع فوق الدعم (تأكيد)")
    if not (sweep or dbl or recl):
        reasons.append("بدون نمط كلاسيكي - التأكيد من RSI + فاندينج + فوليوم")
    return True, reasons

def _reversal_confirm_5m(d5, vwap):
    if d5 is None or vwap is None:
        return False
    return (d5["volume_ok"] and REVERSAL_RSI_5M_MIN <= d5["rsi"] <= REVERSAL_RSI_5M_MAX and d5["macd_hist"] > -0.0001 and d5["close"] > d5["ema20"] * 0.999)

def _reversal_trade(c5, c1):
    current_atr = _atr(c5)
    if current_atr is None:
        return None
    entry = c5[-1][4]
    low_1h = min(x[3] for x in c1[-12:])
    low_5m = min(x[3] for x in c5[-12:])
    stop = min(low_1h, low_5m) - 0.2 * current_atr
    if stop <= 0 or stop >= entry:
        return None
    risk = entry - stop
    risk_pct = risk / entry
    if not (MIN_RISK_PCT <= risk_pct <= MAX_RISK_PCT):
        return None
    tp1 = entry + risk * 1.5
    tp2 = entry + risk * 2.6
    tp3 = entry + risk * 4.0
    tp1 = max(tp1, entry * 1.015)
    tp2 = max(tp2, entry * 1.026)
    tp3 = max(tp3, entry * 1.036)
    return {"entry": entry, "stop": stop, "tp1": tp1, "tp2": tp2, "tp3": tp3, "risk_pct": risk_pct*100, "tp1_rr": (tp1-entry)/risk, "tp2_rr": (tp2-entry)/risk, "net_rr": (tp1-entry)/risk}


def _fmt(value):
    if value >= 1000:
        return f"{value:,.3f}"
    if value >= 1:
        return f"{value:.5f}"
    return f"{value:.8f}"


def _closed_candles(exchange, symbol, timeframe, limit=250):
    rows = exchange.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)
    now = exchange.milliseconds()
    duration = exchange.parse_timeframe(timeframe) * 1000
    return [x for x in rows if int(x[0]) + duration <= now]


def _daily_vwap(exchange, symbol):
    now = exchange.milliseconds()
    midnight = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    since = int(midnight.timestamp() * 1000)
    rows = exchange.fetch_ohlcv(symbol, timeframe="5m", since=since, limit=1000)
    duration = 5 * 60 * 1000
    rows = [x for x in rows if int(x[0]) + duration <= now]
    volume = sum(x[5] for x in rows)
    if volume <= 0:
        return None
    pv = sum(((x[2] + x[3] + x[4]) / 3) * x[5] for x in rows)
    return pv / volume


def _capabilities(exchange):
    has = exchange.has or {}
    return {"ohlcv": has.get("fetchOHLCV") is True, "order_book": has.get("fetchOrderBook") is True, "funding": has.get("fetchFundingRate") is True, "open_interest": has.get("fetchOpenInterest") is True}


def _market_is_usdt_perpetual(market):
    if not market.get("active", True):
        return False
    if not market.get("swap"):
        return False
    if market.get("quote") != "USDT":
        return False
    if market.get("settle") not in (None, "USDT"):
        return False
    base = market.get("base")
    if not base or base in STABLE_BASE_ASSETS:
        return False
    return True


def _exchange_instance(exchange_id):
    exchange_classes = {"bybit": ccxt.bybit, "okx": ccxt.okx, "bitget": ccxt.bitget, "gate": ccxt.gate, "hyperliquid": ccxt.hyperliquid}
    klass = exchange_classes.get(exchange_id)
    if klass is None:
        raise RuntimeError(f"Exchange غير مدعوم في CCXT: {exchange_id}")
    return klass({"enableRateLimit": True, "timeout": 20000, "options": {"defaultType": "swap"}})


def _scan_one_exchange(exchange_id, state, send_telegram):
    stats = {"status": "STARTING", "eligible": 0, "checked": 0, "failed_1h": 0, "failed_15m": 0, "failed_5m": 0, "failed_risk": 0, "failed_entry_drift": 0, "failed_book": 0, "stale": 0, "errors": 0, "new_signals": 0, "error": "", "capabilities": {}}
    exchange = None
    try:
        exchange = _exchange_instance(exchange_id)
        markets = exchange.load_markets()
        caps = _capabilities(exchange)
        stats["capabilities"] = caps
        if not caps["ohlcv"] or not caps["order_book"]:
            raise RuntimeError("المنصة لا توفر OHLCV أو Order Book عبر CCXT")
        all_markets = list(markets.items())
        active_markets = [(symbol, market) for symbol, market in all_markets if market.get("active", True)]
        swap_markets = [(symbol, market) for symbol, market in active_markets if market.get("swap")]
        usdt_quote_markets = [(symbol, market) for symbol, market in swap_markets if market.get("quote") == "USDT"]
        usdt_settlement_markets = [(symbol, market) for symbol, market in usdt_quote_markets if market.get("settle") == "USDT"]
        symbols = [symbol for symbol, market in all_markets if _market_is_usdt_perpetual(market)]
        if not symbols:
            diagnostic = (f"إجمالي الأسواق: {len(all_markets)} | النشطة: {len(active_markets)} | Swap: {len(swap_markets)} | Quote USDT: {len(usdt_quote_markets)} | Settlement USDT: {len(usdt_settlement_markets)}")
            samples = [{"symbol": symbol, "base": market.get("base"), "quote": market.get("quote"), "settle": market.get("settle"), "swap": market.get("swap"), "linear": market.get("linear"), "active": market.get("active")} for symbol, market in swap_markets[:5]]
            raise RuntimeError("لم يتم العثور على عقود USDT Perpetual نشطة. " + diagnostic + f" | أمثلة الأسواق: {samples}")
        tickers = exchange.fetch_tickers(symbols)
        candidates = []
        for symbol in symbols:
            ticker = tickers.get(symbol) or {}
            quote_volume = ticker.get("quoteVolume"); bid = ticker.get("bid"); ask = ticker.get("ask")
            # نسبة التغير 24س من CCXT
            change_24h = ticker.get("percentage")
            if change_24h is None:
                change_24h = ticker.get("priceChangePercent", 0)
            if (quote_volume is None or bid is None or ask is None):
                continue
            try:
                quote_volume = float(quote_volume); bid = float(bid); ask = float(ask); change_24h = float(change_24h) if change_24h is not None else 0
            except (TypeError, ValueError):
                continue
            if (quote_volume < MIN_QUOTE_VOLUME or bid <= 0 or ask < bid):
                continue
            mid = (bid + ask) / 2; spread = (ask - bid) / mid
            if spread <= MAX_SPREAD:
                candidates.append((symbol, quote_volume, spread, change_24h))
        candidates.sort(key=lambda x: x[1], reverse=True)
        selected = []
        for symbol, quote_volume, spread, change_24h in candidates[:UNIVERSE_SIZE]:
            try:
                candles = _closed_candles(exchange, symbol, "1h", 250)
                if len(candles) < 210:
                    continue
                current_atr = _atr(candles); close = candles[-1][4]
                if current_atr is None or close <= 0:
                    continue
                atr_pct = current_atr / close * 100
                if MIN_ATR_PCT <= atr_pct <= MAX_ATR_PCT:
                    selected.append((symbol, candles, change_24h))
                if len(selected) >= MAX_SYMBOLS:
                    break
            except Exception as exc:
                print(f"{exchange_id} 1H universe {symbol}: {exc}")
        stats["eligible"] = len(selected)
        saved_ids = state.setdefault("futures", [])
        id_set = set(saved_ids)
        for symbol, c1, change_24h in selected:
            stats["checked"] += 1
            try:
                d1 = _indicators(c1)
                # الترند مقفول: بنجبر direction = None عشان ندخل مسار الارتداد بس
                direction = _trend(d1) if (TREND_ENABLED and d1) else None
                is_trend = (direction is not None and TREND_ENABLED)
                # ===== مسار الارتداد =====
                is_reversal = False; reversal_reasons = []; funding_rate_val = None; oi_val_text = "غير متاح"; funding_text = "غير متاح"
                if REVERSAL_ENABLED and not is_trend:
                    # جلب فاندينج و OI بدري عشان الفلتر
                    if caps["funding"]:
                        try:
                            fr = exchange.fetch_funding_rate(symbol)
                            r = fr.get("fundingRate")
                            if r is not None:
                                funding_rate_val = float(r); funding_text = f"{funding_rate_val*100:.4f}%"
                        except Exception as exc:
                            print(f"{exchange_id} funding pre {symbol}: {exc}")
                    if caps["open_interest"]:
                        try:
                            oi = exchange.fetch_open_interest(symbol)
                            v = oi.get("openInterestAmount")
                            if v is None:
                                v = oi.get("openInterestValue")
                            if v is not None:
                                oi_val_text = f"{float(v):,.4f}"
                        except Exception as exc:
                            print(f"{exchange_id} OI pre {symbol}: {exc}")
                    # RSI 4H تأكيدي
                    try:
                        c4 = _closed_candles(exchange, symbol, "4h", 250)
                        d4 = _indicators(c4)
                        rsi4_ok = (d4 is not None and d4["rsi"] <= REVERSAL_RSI_4H_MAX)
                    except:
                        rsi4_ok = True
                    if rsi4_ok:
                        is_reversal, reversal_reasons = _reversal_check_1h(d1, change_24h, c1, funding_rate_val)
                if not is_trend and not is_reversal:
                    stats["failed_1h"] += 1
                    continue
                c15 = _closed_candles(exchange, symbol, "15m", 250)
                c5 = _closed_candles(exchange, symbol, "5m", 250)
                if len(c15) < 210 or len(c5) < 210:
                    stats["failed_15m"] += 1
                    continue
                d15 = _indicators(c15); d5 = _indicators(c5)
                vwap = _daily_vwap(exchange, symbol)
                # ===== لو ترند - نفس المنطق القديم =====
                if is_trend:
                    if (d15 is None or d5 is None or not _setup(d15, direction)):
                        stats["failed_15m"] += 1
                        continue
                    if not _confirm(d5, vwap, direction):
                        stats["failed_5m"] += 1
                        continue
                    trade = _trade(c5, direction)
                    if trade is None:
                        stats["failed_risk"] += 1
                        continue
                    # باقي المنطق الاصلي: drift, book, funding, oi, رسالة
                    candle_close_time = (int(c5[-1][0]) + 5 * 60 * 1000)
                    age = (exchange.milliseconds() - candle_close_time)
                    if age < 0 or age > MAX_SIGNAL_AGE_MS:
                        stats["stale"] += 1
                        continue
                    quote = exchange.fetch_ticker(symbol)
                    live_quote = (quote.get("ask") if direction == "LONG" else quote.get("bid"))
                    if live_quote is None or float(live_quote) <= 0:
                        raise RuntimeError("سعر bid/ask الحي غير متاح")
                    live_quote = float(live_quote)
                    risk_distance = abs(trade["entry"] - trade["stop"])
                    drift_r = (abs(live_quote - trade["entry"]) / risk_distance if risk_distance else 999)
                    if drift_r > MAX_ENTRY_DRIFT_R:
                        stats["failed_entry_drift"] += 1
                        continue
                    book = exchange.fetch_order_book(symbol, limit=DEPTH_LIMIT)
                    bids = [(float(x[0]), float(x[1])) for x in book.get("bids", [])]
                    asks = [(float(x[0]), float(x[1])) for x in book.get("asks", [])]
                    if not bids or not asks:
                        stats["failed_book"] += 1
                        continue
                    midpoint = (bids[0][0] + asks[0][0]) / 2
                    lower = midpoint * (1 - BOOK_RANGE); upper = midpoint * (1 + BOOK_RANGE)
                    bid_liq = sum(p * q for p, q in bids if p >= lower); ask_liq = sum(p * q for p, q in asks if p <= upper)
                    if (bid_liq < MIN_BOOK_SIDE_USDT or ask_liq < MIN_BOOK_SIDE_USDT):
                        stats["failed_book"] += 1
                        continue
                    if caps["funding"]:
                        try:
                            fr = exchange.fetch_funding_rate(symbol); rate = fr.get("fundingRate")
                            if rate is not None:
                                funding_text = f"{float(rate) * 100:.4f}%"
                        except Exception as exc:
                            print(f"{exchange_id} funding {symbol}: {exc}")
                    if caps["open_interest"]:
                        try:
                            oi = exchange.fetch_open_interest(symbol); value = oi.get("openInterestAmount")
                            if value is None:
                                value = oi.get("openInterestValue")
                            if value is not None:
                                oi_text = f"{float(value):,.4f}"
                        except Exception as exc:
                            print(f"{exchange_id} OI {symbol}: {exc}")
                    signal_id = (f"PERP_{exchange_id}_{symbol}_{direction}_{candle_close_time}")
                    if signal_id in id_set:
                        continue
                    market = markets[symbol]; base = market.get("base") or symbol
                    message = (f"إشارة عقود دائمة | {exchange_id.upper()}\n\nالزوج: {symbol}\nالأصل: {base}/USDT Perpetual\nالاتجاه: {direction}\nسعر الدخول المرجعي: {_fmt(trade['entry'])}\nالسعر الحالي التقريبي: {_fmt(live_quote)}\nابتعاد السعر عن الدخول: {drift_r:.3f}R\nStop Loss: {_fmt(trade['stop'])}\nTake Profit: {_fmt(trade['target'])}\nالمخاطرة السعرية: {trade['risk_pct']:.2f}%\nصافي R:R التقديري: 1:{trade['net_rr']:.2f}\nتأكيد الشموع: 1H / 15M / 5M\nVWAP UTC: {_fmt(vwap)}\nBid liquidity ±0.10%: ${bid_liq:,.0f}\nAsk liquidity ±0.10%: ${ask_liq:,.0f}\nFunding Rate: {funding_text}\nOpen Interest: {oi_text}\n\nوقت إغلاق شمعة 5M: {datetime.fromtimestamp(candle_close_time / 1000, timezone.utc).isoformat()}\nالتكاليف افتراضية وليست رسوم حسابك الفعلية.\nتنبيه تحليلي فقط؛ لا يتم تنفيذ أي صفقة آليًا.")
                    send_telegram(message)
                    saved_ids.append(signal_id); id_set.add(signal_id); state["futures"] = saved_ids[-MAX_SAVED_SIGNALS:]; stats["new_signals"] += 1
                else:
                    # ===== مسار الارتداد LONG =====
                    if not _reversal_confirm_5m(d5, vwap):
                        stats["failed_5m"] += 1
                        continue
                    trade = _reversal_trade(c5, c1)
                    if trade is None:
                        stats["failed_risk"] += 1
                        continue
                    candle_close_time = (int(c5[-1][0]) + 5 * 60 * 1000)
                    age = (exchange.milliseconds() - candle_close_time)
                    if age < 0 or age > MAX_SIGNAL_AGE_MS:
                        stats["stale"] += 1
                        continue
                    quote = exchange.fetch_ticker(symbol)
                    live_quote = quote.get("ask")
                    if live_quote is None or float(live_quote) <= 0:
                        raise RuntimeError("سعر bid/ask الحي غير متاح")
                    live_quote = float(live_quote)
                    risk_distance = abs(trade["entry"] - trade["stop"])
                    drift_r = (abs(live_quote - trade["entry"]) / risk_distance if risk_distance else 999)
                    if drift_r > MAX_ENTRY_DRIFT_R:
                        stats["failed_entry_drift"] += 1
                        continue
                    book = exchange.fetch_order_book(symbol, limit=DEPTH_LIMIT)
                    bids = [(float(x[0]), float(x[1])) for x in book.get("bids", [])]
                    asks = [(float(x[0]), float(x[1])) for x in book.get("asks", [])]
                    if not bids or not asks:
                        stats["failed_book"] += 1
                        continue
                    midpoint = (bids[0][0] + asks[0][0]) / 2
                    lower = midpoint * (1 - BOOK_RANGE); upper = midpoint * (1 + BOOK_RANGE)
                    bid_liq = sum(p * q for p, q in bids if p >= lower); ask_liq = sum(p * q for p, q in asks if p <= upper)
                    if (bid_liq < MIN_BOOK_SIDE_USDT or ask_liq < MIN_BOOK_SIDE_USDT):
                        stats["failed_book"] += 1
                        continue
                    # للارتداد: المشترين لازم يدافعوا
                    if bid_liq < ask_liq * 0.9:
                        stats["failed_book"] += 1
                        continue
                    signal_id = (f"PERP_{exchange_id}_{symbol}_REVERSAL_LONG_{candle_close_time}")
                    if signal_id in id_set:
                        continue
                    market = markets[symbol]; base = market.get("base") or symbol
                    message = (f"🟢 إشارة ارتداد LONG | {exchange_id.upper()} - كنس سيولة + ضغط بيع\n\nالزوج: {symbol}\nالأصل: {base}/USDT Perpetual\nالاتجاه: BUY - ارتداد بعد بيع عنيف\nسعر الدخول المرجعي: {_fmt(trade['entry'])}\nالسعر الحالي: {_fmt(live_quote)}\nابتعاد السعر: {drift_r:.3f}R\n🛑 Stop Loss: {_fmt(trade['stop'])} (-{trade['risk_pct']:.2f}%)\n🎯 هدف 1: {_fmt(trade['tp1'])} (+{(trade['tp1']-trade['entry'])/trade['entry']*100:.2f}%)\n🎯 هدف 2: {_fmt(trade['tp2'])} (+{(trade['tp2']-trade['entry'])/trade['entry']*100:.2f}%)\n🎯 هدف 3: {_fmt(trade['tp3'])} (+{(trade['tp3']-trade['entry'])/trade['entry']*100:.2f}%)\n⚖️ R:R هدف 1: 1:{trade['tp1_rr']:.1f} | هدف 2: 1:{trade['tp2_rr']:.1f}\n\n📊 التحليل:\n• نزول 24س: {change_24h:.2f}% | RSI 1H: {d1['rsi']:.1f}\n• الأنماط: {', '.join(reversal_reasons)}\n• VWAP UTC: {_fmt(vwap)}\n• Bid liquidity ±0.10%: ${bid_liq:,.0f} (مشترين)\n• Ask liquidity ±0.10%: ${ask_liq:,.0f} (بائعين)\n• Funding Rate: {funding_text}\n• Open Interest: {oi_val_text}\n• تأكيد: 1H / 15M / 5M + VWAP\n\nوقت إغلاق شمعة 5M: {datetime.fromtimestamp(candle_close_time / 1000, timezone.utc).isoformat()}\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول. رافعة max 5x معزول، مخاطرة 1-2%.\nتنبيه تحليلي فقط؛ لا يتم تنفيذ أي صفقة آليًا.")
                    send_telegram(message)
                    saved_ids.append(signal_id); id_set.add(signal_id); state["futures"] = saved_ids[-MAX_SAVED_SIGNALS:]; stats["new_signals"] += 1
            except Exception as exc:
                stats["errors"] += 1
                print(f"{exchange_id} {symbol}: {exc}")
            time.sleep(0.15)
        stats["status"] = "OK"
    except Exception as exc:
        stats["status"] = "UNAVAILABLE"; stats["error"] = str(exc); stats["errors"] += 1
        print(f"{exchange_id} unavailable: {exc}")
    finally:
        if exchange is not None:
            try:
                exchange.close()
            except Exception:
                pass
    return stats


def run_multi_futures_safely(state, send_telegram):
    combined = {"status": "OK", "eligible": 0, "checked": 0, "failed_1h": 0, "failed_15m": 0, "failed_5m": 0, "failed_risk": 0, "failed_entry_drift": 0, "failed_book": 0, "stale": 0, "errors": 0, "new_signals": 0, "error": "", "exchanges": {}}
    for exchange_id in EXCHANGE_IDS:
        result = _scan_one_exchange(exchange_id, state, send_telegram)
        combined["exchanges"][exchange_id] = result
        for key in ("eligible", "checked", "failed_1h", "failed_15m", "failed_5m", "failed_risk", "failed_entry_drift", "failed_book", "stale", "errors", "new_signals"):
            combined[key] += result.get(key, 0)
    if not any(x["status"] == "OK" for x in combined["exchanges"].values()):
        combined["status"] = "UNAVAILABLE"; combined["error"] = ("تعذر الاتصال بجميع منصات العقود الدائمة.")
    return combined
