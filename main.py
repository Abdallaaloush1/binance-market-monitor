"""
main.py - المنسق الكامل - غير الملف كله
3 أنظمة مستقلة + ماكرو + باك تيست حي (تقرير فقط)
- Reversal (futures_multi.py)
- Early Trend + Liquidity Burst (early_trend.py)
- Early Money Flow (early_money_flow.py) + Extra Confirmations
"""
import os
import time
import requests
from datetime import datetime, timezone
from futures_multi import run_reversal
from early_trend import run_early_trend
try:
    from early_money_flow import run_early_money_flow
    HAS_MONEY_FLOW = True
except Exception as e:
    print(f"Early Money Flow not loaded: {e}")
    HAS_MONEY_FLOW = False
    def run_early_money_flow(send_func, btc_trend=None):
        return {"checked": 0, "new_early": 0, "new_confirmed": 0, "state_total": 0}
try:
    from extra_confirmations import get_macro_context, live_backtest_hourly
    HAS_EXTRA_MAIN = True
except Exception:
    HAS_EXTRA_MAIN = False
    def get_macro_context():
        return {"notes": [], "total_adj": 0}
    def live_backtest_hourly():
        return {"signals_24h": 0, "note": "باك تيست غير متاح"}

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
    try:
        import ccxt
        from market_utils import closed_ohlcv, rsi as mu_rsi, ema as mu_ema
        ex = ccxt.binance({"enableRateLimit": True, "timeout": 15000})
        ohlcv = closed_ohlcv(ex, "BTC/USDT", "1h", limit=60)
        closes = [c[4] for c in ohlcv]
        if len(closes) < 50:
            return None
        ema = mu_ema(closes, 50)
        rsi = mu_rsi(closes, 14)
        current = closes[-1]
        btc_ok = current > ema and rsi > 50 if ema and rsi else None
        print(f"BTC trend: price {current:.1f} EMA50 {ema:.1f} RSI {rsi:.1f} -> ok={btc_ok}")
        return btc_ok
    except Exception as e:
        print(f"BTC trend error: {e}")
        return None

def main():
    print(f"Start {datetime.now(timezone.utc).isoformat()}")
    btc_ok = get_btc_trend()
    macro_ctx = get_macro_context() if HAS_EXTRA_MAIN else {"notes": [], "total_adj": 0}
    backtest = live_backtest_hourly() if HAS_EXTRA_MAIN else {"signals_24h": 0, "note": "باك تيست غير متاح"}
    try:
        rev = run_reversal(send_telegram, btc_ok=btc_ok, macro_adj=macro_ctx.get('total_adj', 0))
    except Exception as e:
        print(f"Reversal error: {e}")
        rev = {"checked": 0, "failed_1h": 0, "new_signals": 0}
    try:
        trend = run_early_trend(send_telegram)
    except Exception as e:
        print(f"Early Trend error: {e}")
        trend = {"checked": 0, "failed": 0, "watchlist_total": 0, "new_watches": 0, "new_entries": 0}
    # FIX: راحة 25 ثانية قبل Money Flow - Reversal + Early Trend بيستهلكوا Rate Limit، فلو Money Flow دخل وراهم على طول الـ fetch_tickers بيفشل ويرجع 23 بدل 193
    print('Waiting 25s before Money Flow to avoid rate limit...')
    time.sleep(25)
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
        "--- EARLY MONEY FLOW | مستقل ---\n"
        f"الأزواج المفحوصة: {flow.get('checked')}\n"
        f"تجميع مبكر جديد: {flow.get('new_early')}\n"
        f"تأكيد LONG WATCH جديد: {flow.get('new_confirmed')}\n"
        f"الحالات المحفوظة: {flow.get('state_total')}\n\n"
        "--- MACRO | تأكيدات إضافية ---\n"
        f"{' | '.join(macro_ctx.get('notes', []))}\n\n"
        "--- باك تيست حي 24h | تقرير فقط، مش تعديل ---\n"
        f"إشارات محفوظة: {backtest.get('signals_24h', 0)} - {backtest.get('note', '')}\n\n"
        "ملاحظة: WATCH = مراقبة فقط، متدخلش. ENTRY = دخول بعد التأكيد."
    )
    send_telegram(diag)
    print(diag)

if __name__ == "__main__":
    main()
