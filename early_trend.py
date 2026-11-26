"""
Early Trend - نظام مستقل تماما عن Reversal
V3 + إصلاحات المراجعة:
- صلاحية 4 ساعات مش 12 (كان 12 في ملفك)
- RSI 55-65 فقط، فوق 68 مبياخدش نقطة (ملفك كان 55-70 +1)
- الدعم = مستوى الكسر نفسه *0.98، مش low_24h (ملفك كان low_24h -> ترييحة 18% مستحيلة)
- ترييحة ENTRY 2-6% مش 5-12%
- Liquidity Burst موجود
- شموع مغلقة فقط + 4H حقيقي + Universe عالمي 150 من market_utils
"""

import json
import os
from datetime import datetime, timezone, timedelta
import ccxt
from market_utils import closed_ohlcv, aggregate_ohlcv, collect_global_universe, atomic_json_write, ema as mu_ema, rsi as mu_rsi

WATCHLIST_FILE = ".early_trend_watchlist.json"
WATCH_EXPIRY_HOURS = 4
WATCH_MIN_SCORE = 6
ENTRY_MIN_SCORE = 8
MIN_QUOTE_VOLUME = 2_000_000
UNIVERSE_SIZE = 150
MAX_PUMP_24H = 50.0
MAX_FUNDING = 0.001
MIN_VOLUME_SPIKE = 2.0

def calc_ema(closes, period):
    return mu_ema(closes, period)
def calc_rsi(closes, period=14):
    return mu_rsi(closes, period)

def is_rejection_candle(ohlcv):
    if len(ohlcv) < 2:
        return False
    o, h, l, c, v = ohlcv[-1]
    prev_o, prev_h, prev_l, prev_c, prev_v = ohlcv[-2]
    body = abs(c - o)
    lower_wick = min(o, c) - l
    upper_wick = h - max(o, c)
    if body > 0 and lower_wick > body * 2 and upper_wick < body * 0.5:
        return True
    if prev_c < prev_o and c > o and c > prev_o and o < prev_c:
        return True
    if c > o and lower_wick > body * 1.5:
        return True
    return False

def load_watchlist():
    try:
        with open(WATCHLIST_FILE, "r") as f:
            data = json.load(f)
        now = datetime.now(timezone.utc)
        fresh = []
        for w in data:
            try:
                exp = datetime.fromisoformat(w["expires_at"])
                if now < exp:
                    fresh.append(w)
            except Exception:
                continue
        return fresh
    except Exception:
        return []

def save_watchlist(watchlist):
    atomic_json_write(WATCHLIST_FILE, watchlist)

def format_watch_msg(item, score_detail):
    return (
        f"👀 [EARLY TREND - WATCH] {item['symbol']} | {item['exchange']}\n"
        f"التقييم: {item['score']}/10 | مراقبة فقط - متدخلش\n"
        f"كسر: {item['breakout_price']:.4f} | السعر الحالي: {item['current_price']:.4f}\n"
        f"مستني ترييحة لـ: {item['entry_zone_low']:.4f} - {item['entry_zone_high']:.4f}\n"
        f"الإلغاء: قفلة ساعة تحت {item['invalidation']:.4f}\n"
        f"التفاصيل: {score_detail}\n"
        f"الصلاحية: 4 ساعات"
    )

def format_entry_msg(item, score_detail):
    return (
        f"🟢 [EARLY TREND - ENTRY] {item['symbol']} | {item['exchange']}\n"
        f"التقييم: {item['score']}/10 | استراتيجية: Early Trend\n"
        f"دخول: {item['entry_price']:.4f}\n"
        f"وقف: قفلة ساعة تحت {item['stop']:.4f}\n"
        f"هدف 1: {item['tp1']:.4f} | هدف 2: {item['tp2']:.4f} | هدف 3: {item['tp3']:.4f}\n"
        f"التفاصيل: {score_detail}\n"
        f"إدارة: بيع 25% عند هدف 1 وانقل الوقف على الدخول، 50% عند هدف 2، 25% عند هدف 3"
    )

def format_liquidity_msg(item):
    return (
        f"💥 [LIQUIDITY BURST - ENTRY] {item['symbol']} | {item['exchange']}\n"
        f"التقييم: {item['score']}/10 | استراتيجية: Liquidity Burst - بداية انفجار\n"
        f"دخول: {item['entry_price']:.4f}\n"
        f"وقف: قفلة ساعة تحت {item['stop']:.4f}\n"
        f"هدف 1: {item['tp1']:.4f} | هدف 2: {item['tp2']:.4f} | هدف 3: {item['tp3']:.4f}\n"
        f"التفاصيل: {item['details']}\n"
        f"إدارة: بيع 25% عند هدف 1 وانقل الوقف على الدخول، 50% عند هدف 2، 25% عند هدف 3"
    )

def detect_liquidity_burst(symbol, exchange, ohlcv_1h, ticker, funding, oi_change):
    if len(ohlcv_1h) < 30:
        return None
    closes = [c[4] for c in ohlcv_1h]
    volumes = [c[5] for c in ohlcv_1h]
    current = closes[-1]
    prev = closes[-2] if len(closes) >= 2 else current
    change_1h = (current - prev) / prev * 100 if prev else 0
    avg_vol = sum(volumes[-20:-1]) / max(1, len(volumes[-20:-1]))
    last_vol = volumes[-1]
    vol_spike = last_vol / avg_vol if avg_vol > 0 else 0
    rsi_1h = calc_rsi(closes, 14)
    if vol_spike < 2.5:
        return None
    if not (oi_change and oi_change > 8):
        if vol_spike < 4.0:
            return None
    if not (2 <= change_1h <= 8):
        return None
    if not (rsi_1h and 50 <= rsi_1h <= 65):
        return None
    if funding is not None and funding > 0.0005:
        return None
    low_4h = min([c[3] for c in ohlcv_1h[-4:]])
    stop = low_4h * 0.98
    risk = current - stop
    if risk <= 0:
        return None
    tp1 = current + risk * 2
    tp2 = current + risk * 3.5
    tp3 = current + risk * 5
    details = f"سيولة دخلت بدري: فوليوم x{vol_spike:.1f}, OI +{oi_change:.1f}% لو متاح, سعر +{change_1h:.1f}% بس, RSI {rsi_1h:.1f}"
    return {"symbol": symbol, "exchange": exchange, "score": 8, "entry_price": float(current), "stop": float(stop), "tp1": float(tp1), "tp2": float(tp2), "tp3": float(tp3), "details": details, "kind": "LIQUIDITY_BURST"}

def analyze_watch(symbol, exchange, ohlcv_1h, ticker, funding, oi_change):
    if len(ohlcv_1h) < 60:
        return None
    closes = [c[4] for c in ohlcv_1h]
    volumes = [c[5] for c in ohlcv_1h]
    current = closes[-1]
    high_24h = max([c[2] for c in ohlcv_1h[-24:]])
    change_24h = (current - closes[-24]) / closes[-24] * 100 if closes[-24] != 0 else 0
    if change_24h > MAX_PUMP_24H:
        return None
    if funding is not None and funding > MAX_FUNDING:
        return None
    ema50 = calc_ema(closes, 50)
    ema200 = calc_ema(closes, 200) if len(closes) >= 200 else calc_ema(closes, 50)
    rsi_1h = calc_rsi(closes, 14)
    # 4H حقيقي من aggregate مش closes[::4]
    ohlcv_4h = aggregate_ohlcv(ohlcv_1h, factor=4)
    closes_4h = [c[4] for c in ohlcv_4h]
    rsi_4h = calc_rsi(closes_4h, 14) if len(closes_4h) > 15 else 55
    avg_vol = sum(volumes[-20:-1]) / max(1, len(volumes[-20:-1]))
    last_vol = volumes[-1]
    vol_spike = last_vol / avg_vol if avg_vol > 0 else 0
    score = 0
    details = []
    if current >= high_24h * 0.999:
        score += 2; details.append("كسر قمة 24H +2")
    if ema50 and current > ema50:
        score += 1; details.append("فوق EMA50 +1")
    if ema200 and current > ema200:
        score += 1; details.append("فوق EMA200 +1")
    if vol_spike >= MIN_VOLUME_SPIKE:
        score += 2; details.append(f"فوليوم x{vol_spike:.1f} +2")
    # إصلاح RSI: 55-65 فقط، فوق 68 مبياخدش نقطة
    if rsi_1h and 55 <= rsi_1h <= 65:
        score += 1; details.append(f"RSI 1H {rsi_1h:.1f} +1")
    elif rsi_1h and rsi_1h > 68:
        details.append(f"RSI 1H {rsi_1h:.1f} أوفر بوت - مش +1")
    if rsi_4h and 50 <= rsi_4h <= 65:
        score += 1; details.append(f"RSI 4H {rsi_4h:.1f} +1")
    if oi_change and oi_change > 5:
        score += 1; details.append(f"OI +{oi_change:.1f}% +1")
    if funding is not None and 0 <= funding <= MAX_FUNDING:
        score += 1; details.append(f"Funding {funding:.5f} +1")
    if score < WATCH_MIN_SCORE:
        return None
    # إصلاح الدعم: مستوى الكسر نفسه، مش low_24h
    breakout = float(current)
    support = breakout * 0.98
    entry_low = support * 0.99
    entry_high = support * 1.01
    invalidation = support * 0.96
    return {
        "symbol": symbol, "exchange": exchange, "score": score,
        "breakout_price": float(breakout), "current_price": float(current),
        "entry_zone_low": float(entry_low), "entry_zone_high": float(entry_high),
        "invalidation": float(invalidation), "support": float(support),
        "details": ", ".join(details), "high": float(current),
        "expires_at": (datetime.now(timezone.utc) + timedelta(hours=WATCH_EXPIRY_HOURS)).isoformat(),
    }

def analyze_entry(watch, ohlcv_1h, ticker, funding):
    if len(ohlcv_1h) < 20:
        return None
    closes = [c[4] for c in ohlcv_1h]
    volumes = [c[5] for c in ohlcv_1h]
    current = closes[-1]
    support = watch["support"]
    if current < watch["invalidation"]:
        return {"cancel": True}
    # ترييحة 2-6% مش 5-12%
    pullback_pct = (watch["breakout_price"] - current) / watch["breakout_price"] * 100 if watch["breakout_price"] else 0
    score = 0; details = []
    if 2 <= pullback_pct <= 6:
        score += 1; details.append(f"ترييحة صغيرة {pullback_pct:.1f}% +1")
    elif 0 <= pullback_pct < 2:
        score += 0; details.append(f"ترييحة {pullback_pct:.1f}% لسه صغيرة")
    else:
        return None
    dist_support = abs(current - support) / support * 100 if support else 100
    if dist_support <= 2:
        score += 2; details.append(f"عند الدعم {support:.4f} +2")
    elif dist_support <= 4:
        score += 1; details.append("قريب من الدعم +1")
    if is_rejection_candle(ohlcv_1h):
        score += 2; details.append("شمعة رفض +2")
    rsi_1h = calc_rsi(closes, 14)
    if rsi_1h and 50 <= rsi_1h <= 60:
        score += 1; details.append(f"RSI برد {rsi_1h:.1f} +1")
    avg_vol = sum(volumes[-20:-1]) / max(1, len(volumes[-20:-1]))
    if volumes[-1] < avg_vol * 1.2:
        score += 1; details.append("فوليوم هادي في الترييحة +1")
    ema50 = calc_ema(closes, 50)
    if ema50 and current > ema50:
        score += 1; details.append("فوق EMA50 +1")
    if funding is not None and funding <= MAX_FUNDING:
        score += 1; details.append("فاندينج مقبول +1")
    if score < ENTRY_MIN_SCORE:
        return None
    stop = watch["invalidation"]
    risk = current - stop
    tp1 = current + risk * 1.5; tp2 = current + risk * 3; tp3 = current + risk * 5
    return {"symbol": watch["symbol"], "exchange": watch["exchange"], "score": score, "entry_price": float(current), "stop": float(stop), "tp1": float(tp1), "tp2": float(tp2), "tp3": float(tp3), "details": ", ".join(details)}

def run_early_trend(send_func):
    instances, mapped, total = collect_global_universe(["okx", "bitget", "gate"], min_quote_volume=MIN_QUOTE_VOLUME, limit=UNIVERSE_SIZE)
    watchlist = load_watchlist()
    existing = {(w["symbol"], w["exchange"]) for w in watchlist}
    existing_bases = {w["symbol"].split("/")[0].split(":")[0].upper() for w in watchlist}  # Dedup على العملة
    new_watches = []; new_entries = []; checked = 0; failed = 0
    sent_burst_bases = set()
    # OI history file for real OI change
    oi_state = {}
    try:
        import json as _j
        with open(".oi_state.json") as f:
            oi_state = _j.load(f)
    except Exception:
        oi_state = {}
    for ex_name, items in mapped.items():
        ex = instances.get(ex_name)
        if not ex:
            continue
        for sym, vol, ticker in items:
            checked += 1
            try:
                ohlcv = closed_ohlcv(ex, sym, "1h", limit=220)
                if len(ohlcv) < 60:
                    continue
                funding = None
                try:
                    if ex.has.get("fetchFundingRate"):
                        fr = ex.fetch_funding_rate(sym)
                        funding = fr.get("fundingRate")
                except Exception:
                    funding = None
                # OI حقيقي: أول قراءة مبتعملش نسبة، لازم تشغيل لاحق
                oi_change = None
                try:
                    if ex.has.get("fetchOpenInterest"):
                        oi_now = ex.fetch_open_interest(sym)
                        oi_val = oi_now.get("openInterest") if isinstance(oi_now, dict) else None
                        if oi_val is not None:
                            key = f"{sym}|{ex_name}"
                            prev = oi_state.get(key)
                            if prev is not None and prev > 0:
                                oi_change = (oi_val - prev) / prev * 100
                            oi_state[key] = float(oi_val)
                except Exception:
                    oi_change = None
                key = (sym, ex_name)
                # Liquidity Burst أولا - Dedup على العملة
                _b = sym.split("/")[0].split(":")[0].upper()
                if key not in existing and _b not in sent_burst_bases and _b not in existing_bases:
                    burst = detect_liquidity_burst(sym, ex_name, ohlcv, ticker, funding, oi_change)
                    if burst:
                        send_func(format_liquidity_msg(burst))
                        sent_burst_bases.add(_b)
                        new_entries.append(burst)
                        continue
                watch_item = next((w for w in watchlist if (w["symbol"], w["exchange"]) == key), None)
                if watch_item:
                    entry = analyze_entry(watch_item, ohlcv, ticker, funding)
                    if entry and entry.get("cancel"):
                        watchlist = [w for w in watchlist if (w["symbol"], w["exchange"]) != key]
                        continue
                    if entry:
                        new_entries.append(entry)
                        watchlist = [w for w in watchlist if (w["symbol"], w["exchange"]) != key]
                        send_func(format_entry_msg(entry, entry["details"]))
                    else:
                        closes = [c[4] for c in ohlcv]
                        if closes and closes[-1] > watch_item["high"]:
                            watch_item["high"] = float(closes[-1])
                    continue
                w = analyze_watch(sym, ex_name, ohlcv, ticker, funding, oi_change)
                _base = sym.split("/")[0].split(":")[0].upper()
                if w and key not in existing and _base not in existing_bases:
                    watchlist.append(w)
                    existing_bases.add(_base)
                    new_watches.append(w)
                    send_func(format_watch_msg(w, w["details"]))
            except Exception:
                failed += 1
                continue
    try:
        import json as _j
        with open(".oi_state.json", "w") as f:
            _j.dump(oi_state, f)
    except Exception:
        pass
    save_watchlist(watchlist)
    return {"checked": checked, "failed": failed, "watchlist_total": len(watchlist), "new_watches": len(new_watches), "new_entries": len(new_entries)}
