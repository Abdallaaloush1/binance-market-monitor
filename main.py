
import json
import os
import time
import urllib.parse
import urllib.request
import urllib.error
from datetime import datetime, timezone

# =========================================================
# CONFIGURATION
# =========================================================
SPOT_URL = "https://data-api.binance.vision"
FUTURES_URL = "https://fapi.binance.com"
STATE_FILE = "signal_state.json"

MIN_QUOTE_VOLUME = 5_000_000
MAX_SYMBOLS = 15
UNIVERSE_SIZE = 40
MAX_SPREAD = 0.001
MIN_ATR_PCT = 0.25
MAX_ATR_PCT = 6.0

# Illustrative taker-fee assumption per side + slippage per side.
# These are NOT the user's actual Binance fees or guaranteed costs.
FEE_RATE = 0.001
SLIPPAGE_RATE = 0.0005
COST_PER_SIDE = FEE_RATE + SLIPPAGE_RATE

MIN_RISK_PCT = 0.003
MAX_RISK_PCT = 0.025

# Reject an entry if live quote drifts more than 0.25R
# from the candle-close reference entry.
MAX_ENTRY_DRIFT_R = 0.25

DEPTH_LIMIT = 100
BOOK_RANGE = 0.001
MIN_BOOK_SIDE_USDT = 10_000
MAX_SAVED_SIGNALS = 2000
MAX_SIGNAL_AGE_MS = 8 * 60 * 1000
REQUEST_TIMEOUT = 20
REQUEST_RETRIES = 3

STABLE_BASE_ASSETS = {
    "USDC", "FDUSD", "TUSD", "USDP", "USDE", "DAI", "USDS",
    "BUSD", "EUR", "USTC", "USD1", "RLUSD", "RWUSD", "USDD",
    "PYUSD", "USDX", "USDT", "GUSD", "FRAX", "LUSD", "SUSD",
    "USDK", "EURC", "EURI", "AEUR", "XAUT", "PAXG"
}

# =========================================================
# HTTP
# =========================================================
def api(base_url, path, params=None):
    query = urllib.parse.urlencode(params or {})
    url = f"{base_url}{path}" + (f"?{query}" if query else "")
    last_error = None

    for attempt in range(REQUEST_RETRIES):
        try:
            request = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 market-monitor/2.1"}
            )

            with urllib.request.urlopen(
                request, timeout=REQUEST_TIMEOUT
            ) as response:
                return json.loads(response.read().decode("utf-8"))

        except urllib.error.HTTPError as error:
            # HTTP 451 is a restriction response.
            # Retrying the same request will not solve it.
            if error.code == 451:
                raise RuntimeError(
                    f"HTTP 451: Service unavailable due to "
                    f"regional or legal restrictions: {path}"
                ) from error

            last_error = error

            if attempt < REQUEST_RETRIES - 1:
                time.sleep(1.5 * (2 ** attempt))

        except Exception as error:
            last_error = error

            if attempt < REQUEST_RETRIES - 1:
                time.sleep(1.5 * (2 ** attempt))

    raise RuntimeError(
        f"API request failed: {path}: {last_error}"
    )


def send_telegram(message):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")

    if not token or not chat_id:
        raise RuntimeError("Telegram secrets are missing.")

    url = f"https://api.telegram.org/bot{token}/sendMessage"

    payload = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": message,
        "disable_web_page_preview": "true"
    }).encode("utf-8")

    request = urllib.request.Request(url, data=payload)

    with urllib.request.urlopen(
        request, timeout=REQUEST_TIMEOUT
    ) as response:
        result = json.loads(response.read().decode("utf-8"))

    if not result.get("ok"):
        raise RuntimeError("Telegram rejected the message.")


def utc_now_ms():
    return int(time.time() * 1000)


def utc_day_start_ms():
    now = datetime.now(timezone.utc)
    midnight = datetime(
        now.year, now.month, now.day, tzinfo=timezone.utc
    )
    return int(midnight.timestamp() * 1000)


# =========================================================
# INDICATORS
# =========================================================
def ema(values, period):
    if len(values) < period:
        return []

    multiplier = 2 / (period + 1)
    result = [None] * (period - 1)

    current = sum(values[:period]) / period
    result.append(current)

    for value in values[period:]:
        current = (value - current) * multiplier + current
        result.append(current)

    return result


def rsi(values, period=14):
    if len(values) <= period:
        return None

    changes = [
        values[i] - values[i - 1]
        for i in range(1, len(values))
    ]

    gains = [max(x, 0) for x in changes]
    losses = [max(-x, 0) for x in changes]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(gains)):
        avg_gain = (
            avg_gain * (period - 1) + gains[i]
        ) / period

        avg_loss = (
            avg_loss * (period - 1) + losses[i]
        ) / period

    if avg_gain == 0 and avg_loss == 0:
        return 50.0

    if avg_loss == 0:
        return 100.0

    if avg_gain == 0:
        return 0.0

    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def macd_histogram(values):
    fast = ema(values, 12)
    slow = ema(values, 26)

    if not fast or not slow:
        return None

    line = [
        None if fast[i] is None or slow[i] is None
        else fast[i] - slow[i]
        for i in range(len(values))
    ]

    valid = [x for x in line if x is not None]
    signal = ema(valid, 9)

    if not signal:
        return None

    return valid[-1] - signal[-1]


def atr(candles, period=14):
    ranges = []

    for i in range(1, len(candles)):
        high = candles[i]["high"]
        low = candles[i]["low"]
        previous_close = candles[i - 1]["close"]

        ranges.append(max(
            high - low,
            abs(high - previous_close),
            abs(low - previous_close)
        ))

    if len(ranges) < period:
        return None

    value = sum(ranges[:period]) / period

    for item in ranges[period:]:
        value = (
            value * (period - 1) + item
        ) / period

    return value


def indicators(candles):
    if len(candles) < 210:
        return None

    closes = [c["close"] for c in candles]
    volumes = [c["volume"] for c in candles]

    e20 = ema(closes, 20)
    e50 = ema(closes, 50)
    e200 = ema(closes, 200)

    current_rsi = rsi(closes)
    current_macd = macd_histogram(closes)

    if (
        not e20 or not e50 or not e200
        or current_rsi is None
        or current_macd is None
    ):
        return None

    previous_volumes = volumes[-21:-1]

    avg_volume = (
        sum(previous_volumes) / len(previous_volumes)
        if previous_volumes else 0
    )

    return {
        "close": closes[-1],
        "ema20": e20[-1],
        "ema50": e50[-1],
        "ema200": e200[-1],
        "ema20_rising": e20[-1] > e20[-2],
        "rsi": current_rsi,
        "macd_hist": current_macd,
        "volume_ok": (
            avg_volume > 0
            and volumes[-1] > avg_volume
        )
    }


# =========================================================
# CANDLES / VWAP
# =========================================================
def get_candles(
    base_url,
    path,
    symbol,
    interval,
    limit=250,
    start_time=None,
    end_time=None
):
    params = {
        "symbol": symbol,
        "interval": interval,
        "limit": limit
    }

    if start_time is not None:
        params["startTime"] = start_time

    if end_time is not None:
        params["endTime"] = end_time

    raw = api(base_url, path, params)
    now = utc_now_ms()
    result = []

    for row in raw:
        close_time = int(row[6])

        if close_time >= now:
            continue

        result.append({
            "open_time": int(row[0]),
            "open": float(row[1]),
            "high": float(row[2]),
            "low": float(row[3]),
            "close": float(row[4]),
            "volume": float(row[5]),
            "close_time": close_time
        })

    return result


def daily_vwap(base_url, path, symbol):
    candles = get_candles(
        base_url,
        path,
        symbol,
        "5m",
        1000,
        start_time=utc_day_start_ms(),
        end_time=utc_now_ms()
    )

    if not candles:
        return None

    pv = sum(
        (
            (c["high"] + c["low"] + c["close"]) / 3
        ) * c["volume"]
        for c in candles
    )

    volume = sum(c["volume"] for c in candles)

    return pv / volume if volume > 0 else None


# =========================================================
# MARKET DATA + UNIVERSE
# =========================================================
def get_spot_symbols():
    info = api(SPOT_URL, "/api/v3/exchangeInfo")

    return {
        x["symbol"] for x in info["symbols"]
        if x.get("status") == "TRADING"
        and x.get("quoteAsset") == "USDT"
        and x.get("isSpotTradingAllowed", False)
        and x.get("baseAsset") not in STABLE_BASE_ASSETS
    }


def get_futures_symbols():
    info = api(FUTURES_URL, "/fapi/v1/exchangeInfo")

    return {
        x["symbol"] for x in info["symbols"]
        if x.get("status") == "TRADING"
        and x.get("contractType") == "PERPETUAL"
        and x.get("quoteAsset") == "USDT"
        and x.get("marginAsset") == "USDT"
        and x.get("baseAsset") not in STABLE_BASE_ASSETS
    }


def market_candidates(market):
    if market == "SPOT":
        base = SPOT_URL
        ticker_path = "/api/v3/ticker/24hr"
        allowed = get_spot_symbols()
    else:
        base = FUTURES_URL
        ticker_path = "/fapi/v1/ticker/24hr"
        allowed = get_futures_symbols()

    tickers = api(base, ticker_path)

    book_path = (
        "/api/v3/ticker/bookTicker"
        if market == "SPOT"
        else "/fapi/v1/ticker/bookTicker"
    )

    book_rows = api(base, book_path)
    book_by_symbol = {
        row["symbol"]: row for row in book_rows
    }

    candidates = []

    for ticker in tickers:
        symbol = ticker.get("symbol")

        if symbol not in allowed:
            continue

        quote_volume = float(ticker.get("quoteVolume", 0))
        book_row = book_by_symbol.get(symbol, {})

        bid = float(book_row.get("bidPrice", 0))
        ask = float(book_row.get("askPrice", 0))

        if (
            quote_volume < MIN_QUOTE_VOLUME
            or bid <= 0
            or ask <= 0
            or ask < bid
        ):
            continue

        mid = (bid + ask) / 2
        spread = (ask - bid) / mid

        if spread <= MAX_SPREAD:
            candidates.append({
                "symbol": symbol,
                "quote_volume": quote_volume,
                "spread": spread
            })

    candidates.sort(
        key=lambda x: x["quote_volume"],
        reverse=True
    )

    return candidates[:UNIVERSE_SIZE]


def select_symbols(market):
    base = SPOT_URL if market == "SPOT" else FUTURES_URL

    path = (
        "/api/v3/klines"
        if market == "SPOT"
        else "/fapi/v1/klines"
    )

    selected = []

    for item in market_candidates(market):
        try:
            candles = get_candles(
                base, path, item["symbol"], "1h", 250
            )

            if len(candles) < 210:
                continue

            current_atr = atr(candles)
            close = candles[-1]["close"]

            if current_atr is None or close <= 0:
                continue

            atr_pct = current_atr / close * 100

            if MIN_ATR_PCT <= atr_pct <= MAX_ATR_PCT:
                item.update({
                    "atr_pct": atr_pct,
                    "candles_1h": candles
                })

                selected.append(item)

            if len(selected) >= MAX_SYMBOLS:
                break

        except Exception as error:
            print(
                f"{market} universe filter error "
                f"{item['symbol']}: {error}"
            )

    return selected


# =========================================================
# ORDER BOOK / LIVE ENTRY QUOTE / FUTURES METRICS
# =========================================================
def get_entry_quote(market, symbol, direction):
    if market == "SPOT":
        base = SPOT_URL
        path = "/api/v3/ticker/bookTicker"
    else:
        base = FUTURES_URL
        path = "/fapi/v1/ticker/bookTicker"

    quote = api(base, path, {"symbol": symbol})

    bid = float(quote.get("bidPrice", 0))
    ask = float(quote.get("askPrice", 0))

    if bid <= 0 or ask <= 0 or ask < bid:
        raise RuntimeError("Invalid live bid/ask quote.")

    # A long entry buys at ask; a short entry sells at bid.
    return ask if direction == "LONG" else bid


def check_entry_drift(entry, stop, live_quote):
    risk_distance = abs(entry - stop)

    if risk_distance <= 0:
        return False, None

    drift_r = abs(live_quote - entry) / risk_distance

    return (
        drift_r <= MAX_ENTRY_DRIFT_R,
        drift_r
    )


def check_order_book(market, symbol):
    if market == "SPOT":
        base = SPOT_URL
        path = "/api/v3/depth"
    else:
        base = FUTURES_URL
        path = "/fapi/v1/depth"

    book = api(
        base,
        path,
        {"symbol": symbol, "limit": DEPTH_LIMIT}
    )

    bids = [
        (float(p), float(q))
        for p, q in book.get("bids", [])
    ]

    asks = [
        (float(p), float(q))
        for p, q in book.get("asks", [])
    ]

    if not bids or not asks:
        return False, 0.0, 0.0

    midpoint = (bids[0][0] + asks[0][0]) / 2

    lower = midpoint * (1 - BOOK_RANGE)
    upper = midpoint * (1 + BOOK_RANGE)

    bid_value = sum(
        p * q for p, q in bids if p >= lower
    )

    ask_value = sum(
        p * q for p, q in asks if p <= upper
    )

    return (
        bid_value >= MIN_BOOK_SIDE_USDT
        and ask_value >= MIN_BOOK_SIDE_USDT,
        bid_value,
        ask_value
    )


def futures_metrics(symbol):
    result = {
        "mark_price": None,
        "funding_rate": None,
        "next_funding_time": None,
        "open_interest": None,
        "oi_value_change_pct": None
    }

    premium = api(
        FUTURES_URL,
        "/fapi/v1/premiumIndex",
        {"symbol": symbol}
    )

    result["mark_price"] = float(premium["markPrice"])
    result["funding_rate"] = float(premium["lastFundingRate"])
    result["next_funding_time"] = int(
        premium["nextFundingTime"]
    )

    oi_now = api(
        FUTURES_URL,
        "/fapi/v1/openInterest",
        {"symbol": symbol}
    )

    result["open_interest"] = float(
        oi_now["openInterest"]
    )

    try:
        oi_history = api(
            FUTURES_URL,
            "/futures/data/openInterestHist",
            {
                "symbol": symbol,
                "period": "5m",
                "limit": 2
            }
        )

        if isinstance(oi_history, list) and len(oi_history) >= 2:
            old = float(
                oi_history[-2].get("sumOpenInterestValue", 0)
            )

            new = float(
                oi_history[-1].get("sumOpenInterestValue", 0)
            )

            if old > 0:
                result["oi_value_change_pct"] = (
                    (new / old - 1) * 100
                )

    except Exception as error:
        print(
            f"Optional OI history unavailable for "
            f"{symbol}: {error}"
        )

    return result


# =========================================================
# SIGNAL RULES
# =========================================================
def trend_direction(data):
    bullish = (
        data["close"] > data["ema20"] > data["ema50"]
        and data["close"] > data["ema200"]
        and data["rsi"] > 45
    )

    bearish = (
        data["close"] < data["ema20"] < data["ema50"]
        and data["close"] < data["ema200"]
        and data["rsi"] < 55
    )

    return (
        "LONG" if bullish
        else "SHORT" if bearish
        else None
    )


def setup_direction(data, direction):
    if direction == "LONG":
        return (
            data["close"] > data["ema20"] > data["ema50"]
            and data["macd_hist"] > 0
            and 50 <= data["rsi"] <= 70
        )

    return (
        data["close"] < data["ema20"] < data["ema50"]
        and data["macd_hist"] < 0
        and 30 <= data["rsi"] <= 50
    )


def confirm_direction(data, vwap, direction):
    common = (
        data["volume_ok"]
        and vwap is not None
    )

    if direction == "LONG":
        return (
            common
            and data["close"] > data["ema20"] > data["ema50"]
            and data["macd_hist"] > 0
            and 50 <= data["rsi"] <= 68
            and data["close"] > vwap
        )

    return (
        common
        and data["close"] < data["ema20"] < data["ema50"]
        and data["macd_hist"] < 0
        and 32 <= data["rsi"] <= 50
        and data["close"] < vwap
    )


def calculate_trade(candles, direction):
    current_atr = atr(candles)

    if current_atr is None:
        return None

    entry = candles[-1]["close"]

    if direction == "LONG":
        stop = (
            min(c["low"] for c in candles[-12:])
            - 0.2 * current_atr
        )

        if stop <= 0 or stop >= entry:
            return None

        risk = (
            entry * (1 + COST_PER_SIDE)
            - stop * (1 - COST_PER_SIDE)
        )

        target = (
            entry * (1 + COST_PER_SIDE) + 2 * risk
        ) / (1 - COST_PER_SIDE)

        reward = (
            target * (1 - COST_PER_SIDE)
            - entry * (1 + COST_PER_SIDE)
        )

    else:
        stop = (
            max(c["high"] for c in candles[-12:])
            + 0.2 * current_atr
        )

        if stop <= entry:
            return None

        risk = (
            stop * (1 + COST_PER_SIDE)
            - entry * (1 - COST_PER_SIDE)
        )

        target = (
            entry * (1 - COST_PER_SIDE) - 2 * risk
        ) / (1 + COST_PER_SIDE)

        reward = (
            entry * (1 - COST_PER_SIDE)
            - target * (1 + COST_PER_SIDE)
        )

        if target <= 0 or target >= entry:
            return None

    risk_pct = abs(entry - stop) / entry
    net_rr = reward / risk if risk > 0 else 0

    if (
        not MIN_RISK_PCT <= risk_pct <= MAX_RISK_PCT
        or net_rr < 2
    ):
        return None

    return {
        "entry": entry,
        "stop": stop,
        "target": target,
        "risk_pct": risk_pct * 100,
        "net_rr": net_rr
    }


# =========================================================
# STATE
# =========================================================
def load_state():
    if not os.path.exists(STATE_FILE):
        return {"spot": [], "futures": []}

    try:
        with open(
            STATE_FILE, "r", encoding="utf-8"
        ) as file:
            data = json.load(file)

    except json.JSONDecodeError as error:
        raise RuntimeError(
            f"Invalid JSON in {STATE_FILE}: {error}"
        )

    if not isinstance(data, dict):
        raise RuntimeError(
            f"{STATE_FILE} must contain a JSON object"
        )

    # Backward compatibility: old sent_signals are Spot IDs.
    spot = data.get(
        "spot_signals",
        data.get("sent_signals", [])
    )

    futures = data.get("futures_signals", [])

    def clean(items):
        if not isinstance(items, list):
            raise RuntimeError(
                "Signal state values must be JSON lists"
            )

        result = []

        for value in items:
            if (
                isinstance(value, str)
                and value
                and not value.startswith("TEST_")
                and value not in result
            ):
                result.append(value)

        return result[-MAX_SAVED_SIGNALS:]

    return {
        "spot": clean(spot),
        "futures": clean(futures)
    }


def save_state(state):
    payload = {
        "spot_signals": state["spot"][-MAX_SAVED_SIGNALS:],
        "futures_signals": state["futures"][-MAX_SAVED_SIGNALS:]
    }

    temp = STATE_FILE + ".tmp"

    with open(
        temp, "w", encoding="utf-8"
    ) as file:
        json.dump(
            payload,
            file,
            ensure_ascii=False,
            indent=2
        )
        file.write("\n")

    os.replace(temp, STATE_FILE)

    print(
        "Signal state saved: "
        f"Spot={len(payload['spot_signals'])}, "
        f"Futures={len(payload['futures_signals'])}"
    )


# =========================================================
# FORMATTING / SCANNER
# =========================================================
def fmt(value):
    if value >= 1000:
        return f"{value:,.3f}"

    if value >= 1:
        return f"{value:.5f}"

    return f"{value:.8f}"


def process_market(market, state):
    state_key = (
        "spot" if market == "SPOT" else "futures"
    )

    saved_ids = state[state_key]

    base = (
        SPOT_URL if market == "SPOT"
        else FUTURES_URL
    )

    kline_path = (
        "/api/v3/klines"
        if market == "SPOT"
        else "/fapi/v1/klines"
    )

    stats = {
        "eligible": 0,
        "checked": 0,
        "failed_1h": 0,
        "failed_15m": 0,
        "failed_5m": 0,
        "failed_risk": 0,
        "failed_entry_drift": 0,
        "failed_book": 0,
        "stale": 0,
        "errors": 0,
        "new_signals": 0
    }

    selected = select_symbols(market)
    stats["eligible"] = len(selected)

    new_ids = list(saved_ids)
    id_set = set(new_ids)

    for item in selected:
        symbol = item["symbol"]
        stats["checked"] += 1

        try:
            d1 = indicators(item["candles_1h"])
            direction = (
                trend_direction(d1)
                if d1 else None
            )

            if market == "SPOT" and direction != "LONG":
                stats["failed_1h"] += 1
                continue

            if market == "FUTURES" and direction is None:
                stats["failed_1h"] += 1
                continue

            c15 = get_candles(
                base, kline_path, symbol, "15m", 250
            )

            c5 = get_candles(
                base, kline_path, symbol, "5m", 250
            )

            if len(c15) < 210 or len(c5) < 210:
                stats["failed_15m"] += 1
                continue

            d15 = indicators(c15)
            d5 = indicators(c5)

            if (
                d15 is None
                or d5 is None
                or not setup_direction(d15, direction)
            ):
                stats["failed_15m"] += 1
                continue

            vwap = daily_vwap(
                base, kline_path, symbol
            )

            if not confirm_direction(
                d5, vwap, direction
            ):
                stats["failed_5m"] += 1
                continue

            candle_close_time = c5[-1]["close_time"]
            age = utc_now_ms() - candle_close_time

            if age < 0 or age > MAX_SIGNAL_AGE_MS:
                stats["stale"] += 1
                continue

            trade = calculate_trade(c5, direction)

            if trade is None:
                stats["failed_risk"] += 1
                continue

            # Check the live executable-side quote before sending.
            live_quote = get_entry_quote(
                market, symbol, direction
            )

            drift_ok, drift_r = check_entry_drift(
                trade["entry"],
                trade["stop"],
                live_quote
            )

            if not drift_ok:
                stats["failed_entry_drift"] += 1
                print(
                    f"{market} {symbol}: entry drift rejected "
                    f"({drift_r:.3f}R)"
                )
                continue

            book_ok, bid_liq, ask_liq = check_order_book(
                market, symbol
            )

            if not book_ok:
                stats["failed_book"] += 1
                continue

            extra = ""

            if market == "FUTURES":
                try:
                    metrics = futures_metrics(symbol)

                    mark = (
                        fmt(metrics["mark_price"])
                        if metrics["mark_price"] is not None
                        else "غير متاح"
                    )

                    funding = (
                        f"{metrics['funding_rate'] * 100:.4f}%"
                        if metrics["funding_rate"] is not None
                        else "غير متاح"
                    )

                    oi = (
                        f"{metrics['open_interest']:,.4f} contracts"
                        if metrics["open_interest"] is not None
                        else "غير متاح"
                    )

                    oi_change = (
                        f"{metrics['oi_value_change_pct']:+.2f}%"
                        if metrics["oi_value_change_pct"] is not None
                        else "غير متاح"
                    )

                    extra = (
                        f"\nMark Price: {mark}"
                        f"\nFunding Rate: {funding}"
                        f"\nOpen Interest: {oi}"
                        f"\nOI Value Change (5m): {oi_change}"
                    )

                except Exception as error:
                    print(
                        f"Futures context data unavailable "
                        f"for {symbol}: {error}"
                    )

                    extra = (
                        "\nMark Price: غير متاح"
                        "\nFunding Rate: غير متاح"
                        "\nOpen Interest: غير متاح"
                        "\nOI Value Change (5m): غير متاح"
                    )

            signal_id = (
                f"{market}_{symbol}_{direction}_"
                f"{candle_close_time}"
            )

            if signal_id in id_set:
                continue

            market_label = (
                "Binance Spot"
                if market == "SPOT"
                else "Binance USDⓈ-M Perpetual Futures"
            )

            side_label = (
                "BUY" if market == "SPOT"
                else direction
            )

            message = (
                f"إشارة تداول جديدة | {market_label}\n\n"
                f"الزوج: {symbol}\n"
                f"الاتجاه: {side_label}\n"
                f"سعر الدخول المرجعي: {fmt(trade['entry'])}\n"
                f"السعر الحالي التقريبي: {fmt(live_quote)}\n"
                f"ابتعاد السعر عن الدخول: {drift_r:.3f}R\n"
                f"Stop Loss: {fmt(trade['stop'])}\n"
                f"Take Profit: {fmt(trade['target'])}\n"
                f"المخاطرة السعرية: {trade['risk_pct']:.2f}%\n"
                f"صافي R:R التقديري: 1:{trade['net_rr']:.2f}\n"
                f"تأكيد الشموع: 1H / 15M / 5M\n"
                f"VWAP UTC: {fmt(vwap)}\n"
                f"Bid liquidity ±0.10%: ${bid_liq:,.0f}\n"
                f"Ask liquidity ±0.10%: ${ask_liq:,.0f}"
                f"{extra}\n\n"
                f"وقت إغلاق شمعة 5M: "
                f"{datetime.fromtimestamp(candle_close_time / 1000, timezone.utc).isoformat()}\n"
                f"عمر الإشارة عند الفحص: {age / 1000:.0f} ثانية\n"
                f"حد ابتعاد الدخول: {MAX_ENTRY_DRIFT_R:.2f}R\n"
                f"التكاليف افتراضية وليست رسوم حسابك الفعلية.\n"
                f"سعر الدخول هو إغلاق شمعة مؤكدة وليس ضمانًا لسعر تنفيذ متاح.\n"
                f"السعر الحالي للتقييم فقط وقد يتغير قبل التنفيذ.\n"
                f"تنبيه تحليلي فقط؛ لا يتم تنفيذ أي صفقة آليًا."
            )

            send_telegram(message)

            new_ids.append(signal_id)
            id_set.add(signal_id)

            if len(new_ids) > MAX_SAVED_SIGNALS:
                new_ids = new_ids[-MAX_SAVED_SIGNALS:]
                id_set = set(new_ids)

            stats["new_signals"] += 1

            # Persist locally immediately after Telegram confirms delivery.
            state[state_key] = (
                new_ids[-MAX_SAVED_SIGNALS:]
            )

            save_state(state)

        except Exception as error:
            stats["errors"] += 1
            print(
                f"{market} error processing {symbol}: {error}"
            )

        time.sleep(0.15)

    state[state_key] = (
        new_ids[-MAX_SAVED_SIGNALS:]
    )

    return state[state_key], stats


# =========================================================
# INDEPENDENT MARKET EXECUTION
# =========================================================
def empty_market_stats():
    return {
        "eligible": 0,
        "checked": 0,
        "failed_1h": 0,
        "failed_15m": 0,
        "failed_5m": 0,
        "failed_risk": 0,
        "failed_entry_drift": 0,
        "failed_book": 0,
        "stale": 0,
        "errors": 0,
        "new_signals": 0,
        "status": "NOT_RUN",
        "error": ""
    }


def run_market_safely(market, state):
    stats = empty_market_stats()

    try:
        _, market_stats = process_market(market, state)

        stats.update(market_stats)
        stats["status"] = "OK"

    except Exception as error:
        stats["status"] = "UNAVAILABLE"
        stats["error"] = str(error)
        stats["errors"] += 1

        print(
            f"{market} market unavailable: {error}"
        )

    return stats


# =========================================================
# DIAGNOSTIC REPORT
# =========================================================
def diagnostic_message(spot_stats, futures_stats):
    lines = [
        "تقرير تشخيص Binance Spot + USDⓈ-M Futures",
        ""
    ]

    for title, stats in (
        ("SPOT", spot_stats),
        ("FUTURES", futures_stats)
    ):
        lines.extend([
            f"--- {title} ---",
            f"الحالة: {stats['status']}",
            f"الأزواج المؤهلة: {stats['eligible']}",
            f"الأزواج التي بدأ فحصها: {stats['checked']}",
            f"فشل اتجاه 1H: {stats['failed_1h']}",
            f"فشل سيناريو 15M: {stats['failed_15m']}",
            f"فشل تأكيد 5M: {stats['failed_5m']}",
            f"فشل المخاطرة: {stats['failed_risk']}",
            f"رفض ابتعاد سعر الدخول: {stats['failed_entry_drift']}",
            f"فشل دفتر الأوامر: {stats['failed_book']}",
            f"إشارات قديمة مستبعدة: {stats['stale']}",
            f"أخطاء: {stats['errors']}",
            f"إشارات جديدة: {stats['new_signals']}"
        ])

        if stats["error"]:
            lines.append(
                f"سبب تعذر السوق: {stats['error'][:500]}"
            )

        lines.append("")

    lines.append(
        "بيانات عامة فقط؛ لا توجد صلاحية تداول أو سحب."
    )

    return "\n".join(lines)


# =========================================================
# MAIN
# =========================================================
def main():
    manual_run = (
        os.environ.get("GITHUB_EVENT_NAME")
        == "workflow_dispatch"
    )

    state = load_state()

    print(
        f"Loaded signal state: "
        f"Spot={len(state['spot'])}, "
        f"Futures={len(state['futures'])}"
    )

    # Run Spot independently.
    print("Starting SPOT market scan...")
    spot_stats = run_market_safely("SPOT", state)

    # Run Futures independently.
    # A Futures API error must never stop the Spot result.
    print("Starting FUTURES market scan...")
    futures_stats = run_market_safely("FUTURES", state)

    # Persist state even if one market is unavailable.
    save_state(state)

    print("Scanner completed.")

    print(json.dumps(
        {
            "spot": spot_stats,
            "futures": futures_stats
        },
        ensure_ascii=False,
        indent=2
    ))

    if manual_run:
        send_telegram(
            diagnostic_message(
                spot_stats,
                futures_stats
            )
        )


if __name__ == "__main__":
    main()
