
import os
import json
import time
import urllib.request
import urllib.parse
from datetime import datetime, timezone

BASE_URL = "https://data-api.binance.vision"
TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

MIN_QUOTE_VOLUME = 5_000_000
MAX_SYMBOLS = 15
MAX_SPREAD = 0.001
FEE_RATE = 0.001
SLIPPAGE_RATE = 0.0005
STATE_FILE = "signal_state.json"


def api(path, params=None):
    query = urllib.parse.urlencode(params or {})
    url = BASE_URL + path + ("?" + query if query else "")
    req = urllib.request.Request(
        url, headers={"User-Agent": "MarketMonitor/1.0"}
    )
    with urllib.request.urlopen(req, timeout=20) as response:
        return json.loads(response.read().decode())


def send_telegram(message):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        raise RuntimeError("Telegram secrets are missing")

    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    data = urllib.parse.urlencode({
        "chat_id": TELEGRAM_CHAT_ID,
        "text": message
    }).encode()

    req = urllib.request.Request(url, data=data)
    with urllib.request.urlopen(req, timeout=20) as response:
        result = json.loads(response.read().decode())

    if not result.get("ok"):
        raise RuntimeError("Telegram message failed")


def ema(values, period):
    if len(values) < period:
        return None

    current = sum(values[:period]) / period
    multiplier = 2 / (period + 1)

    for value in values[period:]:
        current = (value - current) * multiplier + current

    return current


def rsi(values, period=14):
    if len(values) < period + 1:
        return None

    changes = [
        values[i] - values[i - 1]
        for i in range(1, len(values))
    ]

    gains = [max(x, 0) for x in changes]
    losses = [max(-x, 0) for x in changes]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(changes)):
        avg_gain = (
            avg_gain * (period - 1) + gains[i]
        ) / period
        avg_loss = (
            avg_loss * (period - 1) + losses[i]
        ) / period

    if avg_loss == 0:
        return 100.0

    return 100 - (100 / (1 + avg_gain / avg_loss))


def macd(values):
    if len(values) < 35:
        return None

    fast = []
    slow = []

    for i in range(len(values)):
        fast.append(ema(values[:i + 1], 12))
        slow.append(ema(values[:i + 1], 26))

    line = [
        fast[i] - slow[i]
        for i in range(len(values))
        if fast[i] is not None and slow[i] is not None
    ]

    if len(line) < 9:
        return None

    signal = ema(line, 9)
    return line[-1] - signal


def get_candles(symbol, interval, limit=250):
    data = api("/api/v3/klines", {
        "symbol": symbol,
        "interval": interval,
        "limit": limit
    })

    now_ms = int(time.time() * 1000)
    closed = [
        row for row in data
        if int(row[6]) < now_ms
    ]

    return [{
        "open_time": int(row[0]),
        "close_time": int(row[6]),
        "open": float(row[1]),
        "high": float(row[2]),
        "low": float(row[3]),
        "close": float(row[4]),
        "volume": float(row[5]),
    } for row in closed]


def indicators(candles):
    closes = [c["close"] for c in candles]

    return {
        "close": closes[-1],
        "ema20": ema(closes, 20),
        "ema50": ema(closes, 50),
        "ema200": ema(closes, 200),
        "rsi": rsi(closes),
        "hist": macd(closes),
        "candle_time": candles[-1]["close_time"]
    }


def daily_vwap(candles):
    today = datetime.now(timezone.utc).date()
    numerator = 0.0
    denominator = 0.0

    for c in candles:
        candle_date = datetime.fromtimestamp(
            c["open_time"] / 1000, timezone.utc
        ).date()

        if candle_date == today:
            typical = (
                c["high"] + c["low"] + c["close"]
            ) / 3
            numerator += typical * c["volume"]
            denominator += c["volume"]

    return numerator / denominator if denominator else None


def atr(candles, period=14):
    if len(candles) < period + 1:
        return None

    ranges = []

    for i in range(1, len(candles)):
        current = candles[i]
        previous_close = candles[i - 1]["close"]

        ranges.append(max(
            current["high"] - current["low"],
            abs(current["high"] - previous_close),
            abs(current["low"] - previous_close)
        ))

    value = sum(ranges[:period]) / period

    for item in ranges[period:]:
        value = (
            value * (period - 1) + item
        ) / period

    return value


def load_state():
    try:
        with open(STATE_FILE, "r") as file:
            return set(json.load(file))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()


def save_state(state):
    with open(STATE_FILE, "w") as file:
        json.dump(sorted(state), file)


def main():
    print("Starting Spot market scanner...")

    stats = {
        "candidates": 0,
        "scanned": 0,
        "short_data": 0,
        "indicator_error": 0,
        "trend_fail": 0,
        "setup_fail": 0,
        "confirmation_fail": 0,
        "risk_fail": 0,
        "depth_fail": 0,
        "api_error": 0,
        "qualified": 0
    }

    # تشخيص قيم وشروط فريم الساعة
    hourly_diagnostics = []

    tickers = api("/api/v3/ticker/24hr")
    exchange = api("/api/v3/exchangeInfo")

    stablecoins = {
        "USDC", "FDUSD", "TUSD", "USDP", "USDE",
        "DAI", "USDS", "BUSD", "EUR", "USTC"
    }

    tradable = {
        item["symbol"]
        for item in exchange["symbols"]
        if item.get("status") == "TRADING"
        and item.get("quoteAsset") == "USDT"
        and item.get("isSpotTradingAllowed", True)
        and item.get("baseAsset") not in stablecoins
        and not any(
            tag in item.get("baseAsset", "")
            for tag in ("UP", "DOWN", "BULL", "BEAR")
        )
    }

    candidates = []

    for ticker in tickers:
        symbol = ticker.get("symbol", "")

        if symbol not in tradable:
            continue

        volume = float(ticker.get("quoteVolume", 0))
        bid = float(ticker.get("bidPrice", 0))
        ask = float(ticker.get("askPrice", 0))

        if volume < MIN_QUOTE_VOLUME or bid <= 0 or ask <= 0:
            continue

        spread = (ask - bid) / ((ask + bid) / 2)

        if spread <= MAX_SPREAD:
            candidates.append({
                "symbol": symbol,
                "volume": volume,
                "bid": bid,
                "ask": ask,
                "spread": spread
            })

    candidates.sort(
        key=lambda x: x["volume"],
        reverse=True
    )
    candidates = candidates[:MAX_SYMBOLS]
    stats["candidates"] = len(candidates)

    print(f"Scanning {len(candidates)} liquid USDT pairs...")

    opportunities = []

    for item in candidates:
        symbol = item["symbol"]
        stats["scanned"] += 1

        try:
            h1 = get_candles(symbol, "1h")
            m15 = get_candles(symbol, "15m")
            m5 = get_candles(symbol, "5m")

            if min(len(h1), len(m15), len(m5)) < 205:
                stats["short_data"] += 1
                continue

            a = indicators(h1)
            b = indicators(m15)
            c = indicators(m5)

            if any(x is None for x in (
                a["ema20"], a["ema50"], a["ema200"],
                a["rsi"], a["hist"],
                b["ema20"], b["ema50"], b["rsi"], b["hist"],
                c["ema20"], c["ema50"], c["rsi"], c["hist"]
            )):
                stats["indicator_error"] += 1
                continue

            # تسجيل تفاصيل اتجاه 1H قبل اتخاذ قرار الاستبعاد
            check_close_ema20 = a["close"] > a["ema20"]
            check_ema20_ema50 = a["ema20"] > a["ema50"]
            check_close_ema200 = a["close"] > a["ema200"]
            check_rsi = a["rsi"] > 45

            hourly_diagnostics.append(
                f"{symbol} | Close {a['close']:.8g} | "
                f"E20 {a['ema20']:.8g} | "
                f"E50 {a['ema50']:.8g} | "
                f"E200 {a['ema200']:.8g} | "
                f"RSI {a['rsi']:.1f}\n"
                f"  Close>E20: {'YES' if check_close_ema20 else 'NO'} | "
                f"E20>E50: {'YES' if check_ema20_ema50 else 'NO'} | "
                f"Close>E200: {'YES' if check_close_ema200 else 'NO'} | "
                f"RSI>45: {'YES' if check_rsi else 'NO'}"
            )

            # اتجاه 1H - الشروط الأصلية دون تغيير
            trend_ok = (
                a["close"] > a["ema20"] > a["ema50"]
                and a["close"] > a["ema200"]
                and a["rsi"] > 45
            )

            if not trend_ok:
                stats["trend_fail"] += 1
                continue

            # سيناريو 15M
            setup_ok = (
                b["close"] > b["ema20"] > b["ema50"]
                and b["hist"] > 0
                and 50 <= b["rsi"] <= 70
            )

            if not setup_ok:
                stats["setup_fail"] += 1
                continue

            # تأكيد 5M
            volume_avg = sum(
                x["volume"] for x in m5[-21:-1]
            ) / 20

            volume_ok = m5[-1]["volume"] > volume_avg
            entry = item["ask"]
            vwap = daily_vwap(m5)

            confirmation_ok = (
                c["close"] > c["ema20"] > c["ema50"]
                and c["hist"] > 0
                and 50 <= c["rsi"] <= 68
                and volume_ok
                and vwap is not None
                and c["close"] > vwap
            )

            if not confirmation_ok:
                stats["confirmation_fail"] += 1
                continue

            # إدارة المخاطر
            volatility = atr(m5)

            if volatility is None or volatility <= 0:
                stats["risk_fail"] += 1
                continue

            swing_low = min(
                x["low"] for x in m5[-12:]
            )
            stop = swing_low - (0.2 * volatility)
            risk_pct = (entry - stop) / entry

            if not 0.003 <= risk_pct <= 0.025:
                stats["risk_fail"] += 1
                continue

            cost = FEE_RATE + SLIPPAGE_RATE
            net_risk = (
                entry * (1 + cost)
                - stop * (1 - cost)
            )

            target = (
                2 * net_risk + entry * (1 + cost)
            ) / (1 - cost)

            net_reward = (
                target * (1 - cost)
                - entry * (1 + cost)
            )

            net_rr = (
                net_reward / net_risk
                if net_risk > 0 else 0
            )

            if net_rr < 2:
                stats["risk_fail"] += 1
                continue

            # فحص دفتر الأوامر
            try:
                book = api("/api/v3/depth", {
                    "symbol": symbol,
                    "limit": 500
                })

                midpoint = (
                    item["bid"] + item["ask"]
                ) / 2

                lower = midpoint * 0.999
                upper = midpoint * 1.001

                bids = [
                    (float(p), float(q))
                    for p, q in book["bids"]
                ]

                asks = [
                    (float(p), float(q))
                    for p, q in book["asks"]
                ]

                if not bids or not asks:
                    stats["depth_fail"] += 1
                    continue

                bid_coverage = min(
                    p for p, q in bids
                ) <= lower

                ask_coverage = max(
                    p for p, q in asks
                ) >= upper

                if not (bid_coverage and ask_coverage):
                    stats["depth_fail"] += 1
                    continue

                bid_liquidity = sum(
                    p * q for p, q in bids
                    if lower <= p <= midpoint
                )

                ask_liquidity = sum(
                    p * q for p, q in asks
                    if midpoint <= p <= upper
                )

                if bid_liquidity + ask_liquidity <= 0:
                    stats["depth_fail"] += 1
                    continue

            except Exception as error:
                print(
                    f"{symbol}: order book error - {error}"
                )
                stats["depth_fail"] += 1
                continue

            signal_id = (
                f"{symbol}:{c['candle_time']}"
            )

            opportunities.append({
                "id": signal_id,
                "symbol": symbol,
                "entry": entry,
                "stop": stop,
                "target": target,
                "rr": net_rr,
                "volume": item["volume"],
                "spread": item["spread"],
                "bid_liquidity": bid_liquidity,
                "ask_liquidity": ask_liquidity,
                "candle_time": c["candle_time"]
            })

            stats["qualified"] += 1
            time.sleep(0.15)

        except Exception as error:
            print(f"{symbol}: skipped - {error}")
            stats["api_error"] += 1
            continue

    opportunities.sort(
        key=lambda x: x["volume"],
        reverse=True
    )
    opportunities = opportunities[:5]

    state = load_state()

    new_signals = [
        x for x in opportunities
        if x["id"] not in state
    ]

    for signal in new_signals:
        candle_time = datetime.fromtimestamp(
            signal["candle_time"] / 1000,
            timezone.utc
        ).strftime("%Y-%m-%d %H:%M UTC")

        message = (
            "فرصة Spot مرشحة - Binance\n\n"
            f"الزوج: {signal['symbol']}\n"
            f"الدخول التقريبي: {signal['entry']:.8g}\n"
            f"وقف الخسارة: {signal['stop']:.8g}\n"
            f"الهدف الأول: {signal['target']:.8g}\n"
            f"صافي R:R التقديري: {signal['rr']:.2f}\n"
            f"السبريد: {signal['spread'] * 100:.4f}%\n"
            f"سيولة الشراء: {signal['bid_liquidity']:,.0f} USDT\n"
            f"سيولة البيع: {signal['ask_liquidity']:,.0f} USDT\n"
            f"شمعة التأكيد: {candle_time}\n\n"
            "الرسوم والانزلاق افتراضات تقديرية. "
            "الأسعار والسيولة قابلة للتغيير. "
            "هذه إشارة فحص وليست ضمانًا للتنفيذ أو الربح. "
            "لا يوجد تنفيذ تداول آلي."
        )

        send_telegram(message)
        state.add(signal["id"])

    save_state(state)

    # تقرير التشخيص في سجل التشغيل
    print("----- SCAN DIAGNOSTICS -----")

    for key, value in stats.items():
        print(f"{key}: {value}")

    print(f"New alerts: {len(new_signals)}")

    # إرسال التشخيص عند التشغيل اليدوي فقط
    if os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch":
        hourly_text = "\n\n".join(hourly_diagnostics)

        if not hourly_text:
            hourly_text = "لا توجد بيانات تشخيص ساعة متاحة."

        diagnostic = (
            "تقرير تشخيص ماسح Spot\n\n"
            f"الأزواج المؤهلة للفحص الأولي: {stats['candidates']}\n"
            f"الأزواج التي بدأ فحصها: {stats['scanned']}\n"
            f"بيانات شموع غير كافية: {stats['short_data']}\n"
            f"فشل حساب المؤشرات: {stats['indicator_error']}\n"
            f"لم يجتز اتجاه 1H: {stats['trend_fail']}\n"
            f"لم يجتز سيناريو 15M: {stats['setup_fail']}\n"
            f"لم يجتز تأكيد 5M: {stats['confirmation_fail']}\n"
            f"فشل شروط المخاطرة: {stats['risk_fail']}\n"
            f"فشل فحص دفتر الأوامر: {stats['depth_fail']}\n"
            f"أخطاء API أخرى: {stats['api_error']}\n"
            f"الفرص المطابقة: {stats['qualified']}\n"
            f"الإشارات الجديدة: {len(new_signals)}\n\n"
            "----- تفاصيل فريم الساعة 1H -----\n"
            "YES = اجتاز الشرط | NO = لم يجتزه\n\n"
            f"{hourly_text}\n\n"
            "النظام يفحص Spot فقط ولا ينفذ صفقات."
        )

        # حد Telegram للرسالة الواحدة 4096 حرفًا
        if len(diagnostic) <= 4000:
            send_telegram(diagnostic)
        else:
            send_telegram(
                diagnostic[:3900]
                + "\n\nتم اختصار التقرير لتجاوز حد طول رسالة Telegram."
            )


if __name__ == "__main__":
    main()
