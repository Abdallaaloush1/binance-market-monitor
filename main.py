"""
main.py - المنسق الكامل - غير الملف كله
يشغل 3 أنظمة مستقلة جنب بعض، لو واحد فشل التانيين يكملوا:
- Reversal كما هو دون تغيير (futures_multi.py)
- Early Trend مستقل + Liquidity Burst (early_trend.py - V3)
- Early Money Flow مستقل (early_money_flow.py - جديد)
"""

import os
import requests
from datetime import datetime, timezone

from futures_multi import run_reversal
from early_trend import run_early_trend

# Early Money Flow - لو الملف مش موجود، البوت يكمل من غيره وميفشلش
try:
    from early_money_flow import run_early_money_flow
    HAS_MONEY_FLOW = True
except Exception as e:
    print(f"Early Money Flow not loaded: {e}")
    HAS_MONEY_FLOW = False
    def run_early_money_flow(send_func, btc_trend=None):
        return {"checked": 0, "new_early": 0, "new_confirmed": 0, "state_total": 0}

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")


def send_telegram(msg: str):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print(f"[TELEGRAM SKIP] {msg[:200]}")
        return
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        requests.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": msg}, timeout=15)
    except Exception as e:
        print(f"Telegram error: {e}")


def get_btc_trend():
    """
    توافق اتجاه BTC - للـ Early Money Flow
    ترجع True لو BTC فوق EMA50 و RSI > 50، False لو هابط، None لو مش قادر نجيب البيانات
    عشان لو BTC هابط، منبعتش إشارات LONG قوية
    """
    try:
        import ccxt
        ex = ccxt.binance({"enableRateLimit": True, "timeout": 15000})
        ohlcv = ex.fetch_ohlcv("BTC/USDT", "1h", limit=60)
        closes = [c[4] for c in ohlcv]
        if len(closes) < 50:
            return None
        # EMA50
        k = 2 / (50 + 1)
        ema = sum(closes[:50]) / 50
        for c in closes[50:]:
            ema = c * k + ema * (1 - k)
        # RSI 14
        gains, losses = [], []
        for i in range(1, 15):
            diff = closes[i] - closes[i-1]
            gains.append(max(diff, 0))
            losses.append(max(-diff, 0))
        avg_gain = sum(gains) / 14
        avg_loss = sum(losses) / 14
        for i in range(15, len(closes)):
            diff = closes[i] - closes[i-1]
            avg_gain = (avg_gain * 13 + max(diff, 0)) / 14
            avg_loss = (avg_loss * 13 + max(-diff, 0)) / 14
        if avg_loss == 0:
            rsi = 100.0
        else:
            rs = avg_gain / avg_loss
            rsi = 100 - (100 / (1 + rs))
        current = closes[-1]
        btc_ok = current > ema and rsi > 50
        print(f"BTC trend: price {current:.1f} EMA50 {ema:.1f} RSI {rsi:.1f} -> ok={btc_ok}")
        return btc_ok
    except Exception as e:
        print(f"BTC trend error: {e}")
        return None


def main():
    print(f"Start {datetime.now(timezone.utc).isoformat()}")

    # BTC Trend مرة واحدة - بنستخدمه في Money Flow
    btc_ok = get_btc_trend()

    # 1. Reversal - دون تغيير
    try:
        rev = run_reversal(send_telegram)
    except Exception as e:
        print(f"Reversal error: {e}")
        rev = {"checked": 0, "failed_1h": 0, "new_signals": 0}

    # 2. Early Trend - مستقل + Liquidity Burst جواه
    try:
        trend = run_early_trend(send_telegram)
    except Exception as e:
        print(f"Early Trend error: {e}")
        trend = {"checked": 0, "failed": 0, "watchlist_total": 0, "new_watches": 0, "new_entries": 0}

    # 3. Early Money Flow - مستقل جديد
    try:
        if HAS_MONEY_FLOW:
            flow = run_early_money_flow(send_telegram, btc_trend=btc_ok)
        else:
            flow = {"checked": 0, "new_early": 0, "new_confirmed": 0, "state_total": 0}
    except Exception as e:
        print(f"Early Money Flow error: {e}")
        flow = {"checked": 0, "new_early": 0, "new_confirmed": 0, "state_total": 0}

    diag = (
        "تقرير تشخيص Binance Spot + Multi-Exchange Perpetuals\n\n"
        "--- REVERSAL | كما هو دون تغيير ---\n"
        f"الأزواج المفحوصة: {rev.get('checked')}\n"
        f"فشل اتجاه 1H: {rev.get('failed_1h')}\n"
        f"إشارات جديدة: {rev.get('new_signals')}\n\n"
        "--- EARLY TREND | مستقل ---\n"
        f"الأزواج المفحوصة: {trend.get('checked')}\n"
        f"أخطاء: {trend.get('failed')}\n"
        f"قايمة المراقبة الحالية: {trend.get('watchlist_total')}\n"
        f"مراقبة جديدة WATCH: {trend.get('new_watches')}\n"
        f"دخول جديد ENTRY: {trend.get('new_entries')}\n\n"
        "--- EARLY MONEY FLOW | مستقل جديد ---\n"
        f"الأزواج المفحوصة: {flow.get('checked')}\n"
        f"تجميع مبكر جديد: {flow.get('new_early')}\n"
        f"تأكيد LONG WATCH جديد: {flow.get('new_confirmed')}\n"
        f"الحالات المحفوظة: {flow.get('state_total')}\n\n"
        "ملاحظة: WATCH = مراقبة فقط، متدخلش. ENTRY = دخول بعد التأكيد."
    )
    send_telegram(diag)
    print(diag)


if __name__ == "__main__":
    main()
