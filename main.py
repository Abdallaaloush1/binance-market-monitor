
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

# =========================================================
# CONFIGURATION
# =========================================================

BASE_URL = "https://data-api.binance.vision"
STATE_FILE = "signal_state.json"

MIN_QUOTE_VOLUME = 5_000_000
MAX_SYMBOLS = 15
UNIVERSE_SIZE = 40
MAX_SPREAD = 0.001

MIN_ATR_PCT = 0.25
MAX_ATR_PCT = 6.0

FEE_RATE = 0.001
SLIPPAGE_RATE = 0.0005

MIN_RISK_PCT = 0.003
MAX_TREND_RISK_PCT = 0.025

DEPTH_LIMIT = 500
BOOK_RANGE = 0.001

MAX_SAVED_SIGNALS = 2000

STABLE_BASE_ASSETS = {
    "USDC", "FDUSD", "TUSD", "USDP", "USDE", "DAI",
    "USDS", "BUSD", "EUR", "USTC", "USD1", "RLUSD",
    "RWUSD", "USDD", "PYUSD", "USDX", "USDT",
    "GUSD", "FRAX", "LUSD", "SUSD", "USDK",
    "EURC", "EURI", "AEUR", "XAUT", "PAXG"
}


# =========================================================
# HTTP / BINANCE
# =========================================================

def api(path, params=None):
    params = params or {}
    query = urllib.parse.urlencode(params)

    url = f"{BASE_URL}{path}"

    if query:
        url += f"?{query}"

    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"}
    )

    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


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

    with urllib.request.urlopen(request, timeout=20) as response:
        result = json.loads(response.read().decode("utf-8"))

    if not result.get("ok"):
        raise RuntimeError("Telegram rejected the message.")


def utc_now_ms():
    return int(time.time() * 1000)


def utc_day_start_ms():
    now = datetime.now(timezone.utc)

    midnight = datetime(
        now.year,
        now.month,
        now.day,
        tzinfo=timezone.utc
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
        current = (
            (value - current) * multiplier
            + current
        )
        result.append(current)

    return result


def rsi(values, period=14):
    if len(values) <= period:
        return None

    gains = []
    losses = []

    for i in range(1, len(values)):
        change = values[i] - values[i - 1]

        gains.append(max(change, 0))
        losses.append(max(-change, 0))

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(gains)):
        avg_gain = (
            (avg_gain * (period - 1)) + gains[i]
        ) / period

        avg_loss = (
            (avg_loss * (period - 1)) + losses[i]
        ) / period

    if avg_loss == 0:
        return 100.0

    rs = avg_gain / avg_loss

    return 100 - (100 / (1 + rs))


def macd(values):
    fast = ema(values, 12)
    slow = ema(values, 26)

    if not fast or not slow:
        return None

    line = []

    for i in range(len(values)):
        if fast[i] is None or slow[i] is None:
            line.append(None)
        else:
            line.append(fast[i] - slow[i])

    valid = [
        value for value in line
        if value is not None
    ]

    signal_values = ema(valid, 9)

    if not signal_values:
        return None

    return valid[-1] - signal_values[-1]


def true_ranges(candles):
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

    return ranges


def atr(candles, period=14):
    ranges = true_ranges(candles)

    if len(ranges) < period:
        return None

    value = sum(ranges[:period]) / period

    for item in ranges[period:]:
        value = (
            (value * (period - 1)) + item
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

    current_rsi = rsi(closes, 14)
    current_macd = macd(closes)

    if (
        not e20
        or not e50
        or not e200
        or current_rsi is None
        or current_macd is None
    ):
        return None

    ema20_rising = e20[-1] > e20[-2]

    previous_volumes = volumes[-21:-1]

    average_volume = (
        sum(previous_volumes) / len(previous_volumes)
        if previous_volumes else 0
    )

    volume_ok = (
        average_volume > 0
        and volumes[-1] > average_volume
    )

    return {
        "close": closes[-1],
        "ema20": e20[-1],
        "ema50": e50[-1],
        "ema200": e200[-1],
        "ema20_rising": ema20_rising,
        "rsi": current_rsi,
        "macd_hist": current_macd,
        "volume_ok": volume_ok
    }


# =========================================================
# CANDLE DATA
# =========================================================

def get_candles(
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

    raw = api("/api/v3/klines", params)

    now_ms = utc_now_ms()
    candles = []

    for row in raw:
        close_time = int(row[6])

        # Closed candles only.
        if close_time >= now_ms:
            continue

        candles.append({
            "open_time": int(row[0]),
            "open": float(row[1]),
            "high": float(row[2]),
            "low": float(row[3]),
            "close": float(row[4]),
            "volume": float(row[5]),
            "close_time": close_time
        })

    return candles


def daily_vwap(symbol):
    start_ms = utc_day_start_ms()
    end_ms = utc_now_ms()

    candles = get_candles(
        symbol,
        "5m",
        limit=1000,
        start_time=start_ms,
        end_time=end_ms
    )

    if not candles:
        return None

    total_price_volume = 0.0
    total_volume = 0.0

    for candle in candles:
        typical_price = (
            candle["high"]
            + candle["low"]
            + candle["close"]
        ) / 3

        total_price_volume += (
            typical_price * candle["volume"]
        )

        total_volume += candle["volume"]

    if total_volume == 0:
        return None

    return total_price_volume / total_volume


# =========================================================
# MARKET UNIVERSE / FILTERS
# =========================================================

def get_trading_symbols():
    info = api("/api/v3/exchangeInfo")
    allowed = set()

    for item in info["symbols"]:
        if item.get("status") != "TRADING":
            continue

        if item.get("quoteAsset") != "USDT":
            continue

        if not item.get("isSpotTradingAllowed", False):
            continue

        base = item.get("baseAsset", "")

        if base in STABLE_BASE_ASSETS:
            continue

        allowed.add(item["symbol"])

    return allowed


def get_market_candidates():
    allowed_symbols = get_trading_symbols()
    tickers = api("/api/v3/ticker/24hr")

    candidates = []

    for ticker in tickers:
        symbol = ticker.get("symbol")

        if symbol not in allowed_symbols:
            continue

        quote_volume = float(
            ticker.get("quoteVolume", 0)
        )

        bid = float(ticker.get("bidPrice", 0))
        ask = float(ticker.get("askPrice", 0))

        if quote_volume < MIN_QUOTE_VOLUME:
            continue

        if bid <= 0 or ask <= 0 or ask < bid:
            continue

        midpoint = (bid + ask) / 2

        spread = (ask - bid) / midpoint

        if spread > MAX_SPREAD:
            continue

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


def select_symbols():
    candidates = get_market_candidates()
    selected = []

    for item in candidates:
        symbol = item["symbol"]

        try:
            candles_1h = get_candles(
                symbol,
                "1h",
                250
            )

            if len(candles_1h) < 210:
                continue

            current_atr = atr(candles_1h, 14)

            if current_atr is None:
                continue

            current_close = candles_1h[-1]["close"]

            if current_close <= 0:
                continue

            atr_pct = (
                current_atr / current_close
            ) * 100

            if not (
                MIN_ATR_PCT <= atr_pct <= MAX_ATR_PCT
            ):
                continue

            item["atr_pct"] = atr_pct
            item["candles_1h"] = candles_1h

            selected.append(item)

        except Exception as error:
            print(
                f"Universe filter error {symbol}: {error}"
            )

        if len(selected) >= MAX_SYMBOLS:
            break

    return selected


# =========================================================
# ORDER BOOK LIQUIDITY
# =========================================================

def check_order_book(symbol):
    book = api("/api/v3/depth", {
        "symbol": symbol,
        "limit": DEPTH_LIMIT
    })

    bids = [
        (float(price), float(quantity))
        for price, quantity in book.get("bids", [])
    ]

    asks = [
        (float(price), float(quantity))
        for price, quantity in book.get("asks", [])
    ]

    if not bids or not asks:
        return False, 0.0, 0.0

    best_bid = bids[0][0]
    best_ask = asks[0][0]

    if best_bid <= 0 or best_ask <= 0:
        return False, 0.0, 0.0

    midpoint = (best_bid + best_ask) / 2

    lower = midpoint * (1 - BOOK_RANGE)
    upper = midpoint * (1 + BOOK_RANGE)

    bid_value = sum(
        price * quantity
        for price, quantity in bids
        if price >= lower
    )

    ask_value = sum(
        price * quantity
        for price, quantity in asks
        if price <= upper
    )

    passed = (
        bid_value >= 10_000
        and ask_value >= 10_000
    )

    return passed, bid_value, ask_value


# =========================================================
# SIGNAL STATE - PERSISTENT FILE
# =========================================================

def load_state():
    if not os.path.exists(STATE_FILE):
        return {"sent_signals": []}

    try:
        with open(STATE_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)

    except json.JSONDecodeError as error:
        raise RuntimeError(
            f"Invalid JSON in {STATE_FILE}: {error}"
        )

    if not isinstance(data, dict):
        raise RuntimeError(
            f"{STATE_FILE} must contain a JSON object."
        )

    signals = data.get("sent_signals", [])

    if not isinstance(signals, list):
        raise RuntimeError(
            "sent_signals must be a JSON list."
        )

    cleaned_signals = []

    for signal in signals:
        if not isinstance(signal, str):
            continue

        if not signal:
            continue

        # Remove temporary test IDs.
        if signal.startswith("TEST_"):
            continue

        if signal not in cleaned_signals:
            cleaned_signals.append(signal)

    return {
        "sent_signals": cleaned_signals[-MAX_SAVED_SIGNALS:]
    }


def save_state(state):
    temporary_file = STATE_FILE + ".tmp"

    with open(
        temporary_file,
        "w",
        encoding="utf-8"
    ) as file:
        json.dump(
            state,
            file,
            ensure_ascii=False,
            indent=2
        )

        file.write("\n")

    # Replace the old file only after the new file is complete.
    os.replace(temporary_file, STATE_FILE)

    print(
        f"Signal state saved: "
        f"{len(state['sent_signals'])} signal IDs"
    )


# =========================================================
# ENTRY ANALYSIS
# =========================================================

def trend_1h(data):
    return (
        data["close"] > data["ema20"] > data["ema50"]
        and data["close"] > data["ema200"]
        and data["rsi"] > 45
    )


def watch_1h(data):
    # Monitoring only. Never an entry signal.
    return (
        data["close"] > data["ema20"]
        and data["ema20_rising"]
        and data["rsi"] >= 48
    )


def setup_15m(data):
    return (
        data["close"] > data["ema20"] > data["ema50"]
        and data["macd_hist"] > 0
        and 50 <= data["rsi"] <= 70
    )


def confirm_5m(data, vwap):
    return (
        data["close"] > data["ema20"] > data["ema50"]
        and data["macd_hist"] > 0
        and 50 <= data["rsi"] <= 68
        and data["volume_ok"]
        and vwap is not None
        and data["close"] > vwap
    )


def calculate_trade(candles_5m):
    current_atr = atr(candles_5m, 14)

    if current_atr is None:
        return None

    entry = candles_5m[-1]["close"]

    swing_low = min(
        candle["low"]
        for candle in candles_5m[-12:]
    )

    stop = swing_low - (0.2 * current_atr)

    if stop <= 0 or stop >= entry:
        return None

    risk_pct = (entry - stop) / entry

    if not (
        MIN_RISK_PCT
        <= risk_pct
        <= MAX_TREND_RISK_PCT
    ):
        return None

    cost = FEE_RATE + SLIPPAGE_RATE

    net_risk = (
        entry * (1 + cost)
        - stop * (1 - cost)
    )

    if net_risk <= 0:
        return None

    target = (
        entry * (1 + cost)
        + (2 * net_risk)
    ) / (1 - cost)

    net_reward = (
        target * (1 - cost)
        - entry * (1 + cost)
    )

    net_rr = net_reward / net_risk

    if net_rr < 2:
        return None

    return {
        "entry": entry,
        "stop": stop,
        "target": target,
        "risk_pct": risk_pct * 100,
        "net_rr": net_rr
    }


# =========================================================
# FORMATTING
# =========================================================

def fmt_price(value):
    if value >= 1000:
        return f"{value:,.3f}"

    if value >= 1:
        return f"{value:.5f}"

    return f"{value:.8f}"


def diagnostic_message(stats, details, watch_items):
    lines = [
        "تقرير تشخيص ماسح Binance Spot",
        "",
        f"الأزواج التي اجتازت فلاتر السوق: {stats['eligible']}",
        f"الأزواج التي بدأ فحصها: {stats['checked']}",
        f"بيانات شموع غير كافية: {stats['insufficient']}",
        f"فشل المؤشرات: {stats['indicator_errors']}",
        f"لم يجتز اتجاه 1H: {stats['failed_1h']}",
        f"فشل سيناريو 15M: {stats['failed_15m']}",
        f"فشل تأكيد 5M: {stats['failed_5m']}",
        f"فشل المخاطرة: {stats['failed_risk']}",
        f"فشل دفتر الأوامر: {stats['failed_book']}",
        f"أخطاء API أو التحليل: {stats['errors']}",
        f"اتجاه TREND على 1H مبدئيًا: {stats['trend_1h']}",
        f"قائمة WATCH على 1H: {len(watch_items)}",
        f"إشارات الدخول الجديدة: {stats['new_signals']}",
        "",
        "ملاحظة: WATCH للمراقبة فقط وليست إشارة دخول.",
        "",
        "تفاصيل فريم الساعة 1H:"
    ]

    lines.extend(
        details or ["لا توجد تفاصيل متاحة."]
    )

    lines.extend([
        "",
        "قائمة المراقبة WATCH:"
    ])

    if watch_items:
        for item in watch_items:
            lines.append(
                f"{item['symbol']} | "
                f"Close {fmt_price(item['close'])}"
                f" | EMA20 {fmt_price(item['ema20'])}"
                f" | EMA50 {fmt_price(item['ema50'])}"
                f" | RSI {item['rsi']:.1f}"
                " | مراقبة فقط، لا دخول"
            )
    else:
        lines.append(
            "لا توجد أزواج تحقق شروط WATCH حاليًا."
        )

    lines.extend([
        "",
        "النظام يفحص Binance Spot ببيانات عامة فقط.",
        "لا ينفذ صفقات ولا يملك صلاحية تداول أو سحب."
    ])

    return "\n".join(lines)


def send_long_telegram_message(message):
    max_length = 3800

    while message:
        if len(message) <= max_length:
            send_telegram(message)
            break

        split_at = message.rfind(
            "\n",
            0,
            max_length
        )

        if split_at < 1:
            split_at = max_length

        send_telegram(message[:split_at])

        message = message[split_at:].lstrip()


# =========================================================
# MAIN
# =========================================================

def main():
    manual_run = (
        os.environ.get("GITHUB_EVENT_NAME")
        == "workflow_dispatch"
    )

    stats = {
        "eligible": 0,
        "checked": 0,
        "insufficient": 0,
        "indicator_errors": 0,
        "failed_1h": 0,
        "failed_15m": 0,
        "failed_5m": 0,
        "failed_risk": 0,
        "failed_book": 0,
        "errors": 0,
        "trend_1h": 0,
        "new_signals": 0
    }

    details = []
    watch_items = []

    # Load previously saved signals.
    state = load_state()

    sent_signals = list(state["sent_signals"])
    sent_signal_set = set(sent_signals)

    print(
        f"Loaded signal state: "
        f"{len(sent_signals)} saved IDs"
    )

    selected = select_symbols()

    stats["eligible"] = len(selected)

    for item in selected:
        symbol = item["symbol"]

        stats["checked"] += 1

        try:
            candles_1h = item["candles_1h"]
            data_1h = indicators(candles_1h)

            if data_1h is None:
                stats["indicator_errors"] += 1
                continue

            trend_ok = trend_1h(data_1h)

            watch_ok = (
                watch_1h(data_1h)
                and not trend_ok
            )

            if trend_ok:
                stats["trend_1h"] += 1
                status = "TREND"

            elif watch_ok:
                status = "WATCH"

                watch_items.append({
                    "symbol": symbol,
                    "close": data_1h["close"],
                    "ema20": data_1h["ema20"],
                    "ema50": data_1h["ema50"],
                    "rsi": data_1h["rsi"]
                })

            else:
                status = "NO SETUP"
                stats["failed_1h"] += 1

            details.append(
                f"{symbol} | {status}\n"
                f"Close {fmt_price(data_1h['close'])}"
                f" | EMA20 {fmt_price(data_1h['ema20'])}"
                f" | EMA50 {fmt_price(data_1h['ema50'])}"
                f" | EMA200 {fmt_price(data_1h['ema200'])}"
                f" | RSI {data_1h['rsi']:.1f}"
                f" | EMA20 Rising: "
                f"{'YES' if data_1h['ema20_rising'] else 'NO'}"
                f" | ATR% {item['atr_pct']:.2f}"
            )

            # WATCH is never an entry.
            if not trend_ok:
                continue

            candles_15m = get_candles(
                symbol,
                "15m",
                250
            )

            candles_5m = get_candles(
                symbol,
                "5m",
                250
            )

            # Both timeframes need at least 210 candles
            # because indicators() requires 210.
            if (
                len(candles_15m) < 210
                or len(candles_5m) < 210
            ):
                stats["insufficient"] += 1
                continue

            data_15m = indicators(candles_15m)
            data_5m = indicators(candles_5m)

            if data_15m is None or data_5m is None:
                stats["indicator_errors"] += 1
                continue

            if not setup_15m(data_15m):
                stats["failed_15m"] += 1
                continue

            vwap = daily_vwap(symbol)

            if not confirm_5m(data_5m, vwap):
                stats["failed_5m"] += 1
                continue

            trade = calculate_trade(candles_5m)

            if trade is None:
                stats["failed_risk"] += 1
                continue

            (
                book_ok,
                bid_liquidity,
                ask_liquidity
            ) = check_order_book(symbol)

            if not book_ok:
                stats["failed_book"] += 1
                continue

            signal_id = (
                f"{symbol}_{candles_5m[-1]['close_time']}"
            )

            # Do not resend an already saved signal.
            if signal_id in sent_signal_set:
                continue

            message = (
                f"فرصة Spot جديدة - TREND\n\n"
                f"الزوج: {symbol}\n"
                f"السعر المرجعي: {fmt_price(trade['entry'])}\n"
                f"وقف الخسارة: {fmt_price(trade['stop'])}\n"
                f"الهدف: {fmt_price(trade['target'])}\n"
                f"المخاطرة السعرية: {trade['risk_pct']:.2f}%\n"
                f"صافي R:R التقديري: {trade['net_rr']:.2f}\n\n"
                f"1H: اتجاه صاعد مستوفٍ للشروط\n"
                f"15M: السيناريو مستوفٍ للشروط\n"
                f"5M: التأكيد مستوفٍ للشروط\n"
                f"VWAP اليومي UTC: {fmt_price(vwap)}\n"
                f"سيولة Bid ضمن النطاق: ${bid_liquidity:,.0f}\n"
                f"سيولة Ask ضمن النطاق: ${ask_liquidity:,.0f}\n\n"
                f"التكاليف المستخدمة تقديرية وليست رسوم حسابك الفعلية.\n"
                f"تنبيه تحليلي فقط؛ لا يتم تنفيذ أي صفقة."
            )

            # Send first. Save the ID only after Telegram confirms.
            send_telegram(message)

            sent_signals.append(signal_id)
            sent_signal_set.add(signal_id)

            # Keep the latest 2000 signal IDs.
            if len(sent_signals) > MAX_SAVED_SIGNALS:
                sent_signals = sent_signals[
                    -MAX_SAVED_SIGNALS:
                ]

                sent_signal_set = set(sent_signals)

            stats["new_signals"] += 1

        except Exception as error:
            stats["errors"] += 1

            print(
                f"Error processing {symbol}: {error}"
            )

        time.sleep(0.15)

    # Save state on every successful scanner run.
    # This also removes the temporary TEST_ ID.
    state["sent_signals"] = sent_signals[
        -MAX_SAVED_SIGNALS:
    ]

    save_state(state)

    print("Scanner completed.")

    print(
        json.dumps(
            stats,
            ensure_ascii=False,
            indent=2
        )
    )

    if manual_run:
        report = diagnostic_message(
            stats,
            details,
            watch_items
        )

        send_long_telegram_message(report)


if __name__ == "__main__":
    main()
