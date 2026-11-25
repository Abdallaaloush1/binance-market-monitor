"""Main coordinator. Runs independent scanners; alert-only, no order execution."""
import os, time, requests
from datetime import datetime, timezone
import ccxt
from market_utils import closed_ohlcv, ema, rsi
from futures_multi import run_reversal
from early_trend import run_early_trend
from early_money_flow import run_early_money_flow

TELEGRAM_BOT_TOKEN=os.getenv("TELEGRAM_BOT_TOKEN","")
TELEGRAM_CHAT_ID=os.getenv("TELEGRAM_CHAT_ID","")


def send_telegram(msg):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print(f"[TELEGRAM SKIP] {msg[:200]}"); return False
    try:
        response=requests.post(f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
            json={"chat_id":TELEGRAM_CHAT_ID,"text":msg},timeout=20)
        response.raise_for_status()
        payload=response.json()
        if not payload.get("ok"): raise RuntimeError(str(payload))
        return True
    except Exception as exc:
        print(f"Telegram error: {type(exc).__name__}: {exc}"); return False


def get_btc_trend():
    """Use the first available BTC/USDT 1h market among supported venues."""
    for name in ("okx","bitget","gate"):
        try:
            ex=getattr(ccxt,name)({"enableRateLimit":True,"timeout":15000})
            ex.load_markets()
            symbol=next((s for s,m in ex.markets.items() if m.get("base")=="BTC" and m.get("quote")=="USDT" and m.get("swap") and m.get("active") is not False),None)
            if not symbol:
                symbol=next((s for s,m in ex.markets.items() if m.get("base")=="BTC" and m.get("quote")=="USDT" and m.get("spot") and m.get("active") is not False),None)
            if not symbol: continue
            rows=closed_ohlcv(ex,symbol,"1h",limit=230)
            closes=[x[4] for x in rows]
            if len(closes)<60: continue
            e=ema(closes,50); r=rsi(closes,14); current=closes[-1]
            result=bool(e is not None and r is not None and current>e and r>50)
            print(f"BTC trend via {name}: close={current:.2f}, EMA50={e:.2f}, RSI={r:.1f}, aligned={result}")
            return result
        except Exception as exc:
            print(f"BTC {name} unavailable: {type(exc).__name__}: {exc}")
    return None


def _run(label,func,*args,**kwargs):
    started=time.monotonic()
    try:
        result=func(*args,**kwargs)
        result=result or {}
        print(f"{label} completed in {time.monotonic()-started:.1f}s: {result}")
        return result
    except Exception as exc:
        print(f"{label} FAILED: {type(exc).__name__}: {exc}")
        return {"error":f"{type(exc).__name__}: {exc}"}


def main():
    started=time.monotonic()
    print(f"Scanner start: {datetime.now(timezone.utc).isoformat()}")
    btc_ok=get_btc_trend()
    rev=_run("REVERSAL",run_reversal,send_telegram)
    trend=_run("EARLY TREND",run_early_trend,send_telegram)
    flow=_run("EARLY MONEY FLOW",run_early_money_flow,send_telegram,btc_trend=btc_ok)
    report=("تقرير الفحص متعدد المنصات | دورة 5 دقائق\n\n"
        f"BTC alignment: {'صاعد' if btc_ok is True else 'هابط' if btc_ok is False else 'غير متاح'}\n\n"
        f"--- REVERSAL ---\nفُحص: {rev.get('checked',0)} | أخطاء: {rev.get('failed_1h',0)} | إشارات: {rev.get('new_signals',0)}\n\n"
        f"--- EARLY TREND ---\nفُحص: {trend.get('checked',0)} | أخطاء: {trend.get('failed',0)} | WATCH: {trend.get('new_watches',0)} | ENTRY: {trend.get('new_entries',0)}\n\n"
        f"--- EARLY MONEY FLOW ---\nفُحص: {flow.get('checked',0)} | أخطاء: {flow.get('failed',0)} | EARLY: {flow.get('new_early',0)} | CONFIRMED: {flow.get('new_confirmed',0)}\n\n"
        f"العملات في النطاق العالمي: {max(rev.get('universe',0),trend.get('universe',0),flow.get('universe',0))}\n"
        f"مدة الدورة: {time.monotonic()-started:.1f} ثانية\nتنبيه: جميع الإشعارات للمراقبة فقط؛ لا يوجد تنفيذ تداول آلي.")
    send_telegram(report); print(report)

if __name__=="__main__": main()
