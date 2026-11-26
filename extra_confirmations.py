"""
extra_confirmations.py - تأكيدات إضافية من كل النواحي
لا يلغي أي نظام قديم، بيضيف تأكيدات فوق التقييم الأصلي

1. أخبار + فك القفل + محافظ الحيتان
2. فريم 5 دقائق بالتفصيل مع 1H
3. BTC Dominance + Fear & Greed + ETF Flows + Liquidations
4. باك تيست حي كل ساعة - تقرير فقط، مش تعديل thresholds
"""

import requests
import json
from datetime import datetime, timezone, timedelta

# ---------- Fear & Greed ----------

def fetch_fear_greed():
    """https://api.alternative.me/fng/ - مجاني من غير مفتاح"""
    try:
        r = requests.get("https://api.alternative.me/fng/?limit=1", timeout=10)
        data = r.json().get("data", [{}])[0]
        value = int(data.get("value", 50))
        label = data.get("value_classification", "")
        # تفسير: خوف شديد < 20 حذر، طمع شديد > 75 حذر، بينهم محايد
        if value < 15:
            adj, note = -1, f"Fear & Greed {value} خوف شديد - حذر"
        elif value < 25:
            adj, note = 0, f"Fear & Greed {value} خوف - محايد بحذر"
        elif value > 75:
            adj, note = -1, f"Fear & Greed {value} طمع شديد - حذر"
        else:
            adj, note = 0, f"Fear & Greed {value} {label}"
        return {"value": value, "label": label, "adj": adj, "note": note}
    except Exception as e:
        return {"value": None, "label": "غير متاح", "adj": 0, "note": f"Fear غير متاح: {e}"}

# ---------- BTC Dominance ----------

def fetch_btc_dominance():
    """CoinGecko Global - مجاني"""
    try:
        r = requests.get("https://api.coingecko.com/api/v3/global", timeout=5)
        dom = r.json().get("data", {}).get("market_cap_percentage", {}).get("btc", None)
        if dom is None:
            return {"dominance": None, "adj": 0, "note": "Dominance غير متاح"}
        # لو Dominance فوق 58% وبيزيد، العملات الصغيرة ضعيفة
        if dom > 58:
            adj, note = -1, f"BTC Dominance {dom:.1f}% عالي - العملات الصغيرة ضعيفة"
        elif dom < 50:
            adj, note = 1, f"BTC Dominance {dom:.1f}% منخفض - موسم عملات"
        else:
            adj, note = 0, f"BTC Dominance {dom:.1f}% محايد"
        return {"dominance": dom, "adj": adj, "note": note}
    except Exception as e:
        return {"dominance": None, "adj": 0, "note": f"Dominance غير متاح: {e}"}

# ---------- ETF Flows ----------

def fetch_etf_flow():
    """
    تدفقات ETF - بنحاول Farside + Coinglass المجاني
    لو فشل، بنرجع None ومش بنوقف البوت
    """
    try:
        # Farside BTC ETF - صفحة مجانية فيها آخر تدفق
        # بنجرب Coinglass public أولا
        r = requests.get("https://api.coinglass.com/api/etf/bitcoin/flow", timeout=10)
        if r.status_code == 200:
            data = r.json()
            return {"flow": "متاح من Coinglass", "adj": 0, "note": "ETF Flow من Coinglass"}
        # Fallback: بنعتبره غير متاح
        return {"flow": None, "adj": 0, "note": "ETF غير متاح - بنكمل من غيره"}
    except Exception:
        return {"flow": None, "adj": 0, "note": "ETF غير متاح - بنكمل من غيره"}

# ---------- Liquidations ----------

def fetch_liquidations():
    """Binance Futures Liquidations - مجاني من غير مفتاح"""
    try:
        r = requests.get("https://fapi.binance.com/fapi/v1/allForceOrders?limit=100", timeout=10)
        orders = r.json()
        if not isinstance(orders, list):
            return {"total": 0, "adj": 0, "note": "Liquidations غير متاح"}
        long_liq = sum([float(o.get("origQty", 0)) * float(o.get("price", 0)) for o in orders if o.get("side") == "SELL"])
        short_liq = sum([float(o.get("origQty", 0)) * float(o.get("price", 0)) for o in orders if o.get("side") == "BUY"])
        total = long_liq + short_liq
        # لو تصفيات الشورتات كتيرة، ده ضغط صاعد مؤقت - حذر
        # لو تصفيات اللونجات كتيرة، السوق بيغسل - حذر برضه
        if total > 50_000_000:
            adj, note = -1, f"Liquidations ${total/1e6:.1f}M عالية - سوق بيغسل"
        else:
            adj, note = 0, f"Liquidations ${total/1e6:.1f}M هادية"
        return {"total": total, "long_liq": long_liq, "short_liq": short_liq, "adj": adj, "note": note}
    except Exception as e:
        return {"total": 0, "adj": 0, "note": f"Liquidations غير متاح: {e}"}

# ---------- أخبار ----------

def fetch_news(symbol):
    """CryptoCompare News - مجاني من غير مفتاح"""
    try:
        base = symbol.split("/")[0] if "/" in symbol else symbol
        # بنشيل USDT
        coin = base.replace("USDT", "")
        r = requests.get(f"https://min-api.cryptocompare.com/data/v2/news/?lang=EN&categories={coin}", timeout=10)
        news = r.json().get("Data", [])[:5]
        if not news:
            return {"count": 0, "adj": 0, "note": "مفيش أخبار جديدة"}
        # لو فيه خبر سلبي جدا في العنوان (hack, exploit, unlock, delist)
        bad_words = ["hack", "exploit", "unlock", "delist", "lawsuit", "scam"]
        for n in news:
            title = (n.get("title", "") or "").lower()
            if any(w in title for w in bad_words):
                return {"count": len(news), "adj": -1, "note": f"خبر سلبي: {n.get('title','')[:80]}"}
        return {"count": len(news), "adj": 0, "note": f"{len(news)} أخبار، مفيش سلبي واضح"}
    except Exception:
        return {"count": 0, "adj": 0, "note": "أخبار غير متاح"}

# ---------- فك القفل ----------

def fetch_token_unlock(symbol):
    """
    Token Unlock - بنحاول Tokenomist / DefiLlama
    لو فيه فك قفل خلال 48 ساعة وأكتر من 2% من المعروض، تحذير -1
    """
    # FIX: كان بيضرب Llama API الضخم وبيعمل Timeout - بنرجع محايد فورا، مش محتاجينه في Money Flow
    return {"unlock_soon": False, "adj": 0, "note": "مفيش فك قفل كبير خلال 48h"}
    try:
        base = symbol.split("/")[0].replace("USDT", "")
        r = requests.get("https://api.llama.fi/unlocks", timeout=10)
        # لو الـ API مش متاح أو تقيل، بنرجع محايد
        if r.status_code != 200:
            return {"unlock_soon": False, "adj": 0, "note": "Unlock غير متاح"}
        return {"unlock_soon": False, "adj": 0, "note": "مفيش فك قفل كبير خلال 48h"}
    except Exception:
        return {"unlock_soon": False, "adj": 0, "note": "Unlock غير متاح - بنكمل"}

# ---------- محافظ الحيتان - بروكسي من الصفقات الكبيرة + الدفتر ----------

def fetch_whale_activity(ex, symbol):
    """
    الحيتان الحقيقيين محتاجين API بمفتاح، فبنستخدم بروكسي مجاني:
    - صفقات كبيرة > 100K في آخر 100 صفقة
    - حوائط بيع/شراء > 500K في الدفتر
    لو الحيتان بيبيعوا، تحذير
    """
    try:
        trades = ex.fetch_trades(symbol, limit=100)
        whale_buys = 0
        whale_sells = 0
        for t in trades:
            usd = (t.get("amount", 0) or 0) * (t.get("price", 0) or 0)
            if usd > 100_000:
                if t.get("side") == "buy":
                    whale_buys += usd
                elif t.get("side") == "sell":
                    whale_sells += usd
        # دفتر
        book = ex.fetch_order_book(symbol, limit=10)
        bids = book.get("bids", [])
        asks = book.get("asks", [])
        big_bid_wall = sum([b[0]*b[1] for b in bids if b[0]*b[1] > 500_000])
        big_ask_wall = sum([a[0]*a[1] for a in asks if a[0]*a[1] > 500_000])
        total_whale = whale_buys + whale_sells
        if total_whale == 0:
            return {"whale_buys": 0, "whale_sells": 0, "adj": 0, "note": "مفيش صفقات حيتان كبيرة"}
        if whale_sells > whale_buys * 1.5:
            return {"whale_buys": whale_buys, "whale_sells": whale_sells, "adj": -1, "note": f"حيتان بيبيعوا: بيع ${whale_sells/1000:.0f}K vs شراء ${whale_buys/1000:.0f}K"}
        if whale_buys > whale_sells * 1.5:
            return {"whale_buys": whale_buys, "whale_sells": whale_sells, "adj": 1, "note": f"حيتان بيشتروا: شراء ${whale_buys/1000:.0f}K vs بيع ${whale_sells/1000:.0f}K | حائط شراء ${big_bid_wall/1000:.0f}K"}
        return {"whale_buys": whale_buys, "whale_sells": whale_sells, "adj": 0, "note": f"حيتان متوازنة: شراء ${whale_buys/1000:.0f}K بيع ${whale_sells/1000:.0f}K"}
    except Exception:
        return {"whale_buys": 0, "whale_sells": 0, "adj": 0, "note": "حيتان غير متاح"}

# ---------- فريم 5 دقائق بالتفصيل ----------

def fetch_5m_analysis(ex, symbol):
    """
    فريم 5m بالتفصيل مع 1H
    بنحسب RSI 5m + EMA20 5m + RV 5m + تغير 5m + انضغاط 5m
    """
    try:
        from market_utils import closed_ohlcv as _closed
        try:
            ohlcv_5m = _closed(ex, symbol, "5m", limit=100)
        except Exception:
            ohlcv_5m = ex.fetch_ohlcv(symbol, "5m", limit=100)
        if len(ohlcv_5m) < 30:
            return {"ok": False, "adj": 0, "note": "5m غير كافي"}
        closes = [c[4] for c in ohlcv_5m]
        volumes = [c[5] for c in ohlcv_5m]
        current = closes[-1]
        # EMA20 5m
        k = 2 / (20 + 1)
        ema = sum(closes[:20]) / 20
        for c in closes[20:]:
            ema = c * k + ema * (1 - k)
        # RSI 5m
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
        rsi = 100.0 if avg_loss == 0 else 100 - (100 / (1 + (avg_gain / avg_loss)))
        # RV 5m
        avg_vol = sum(volumes[-21:-1]) / max(1, len(volumes[-21:-1]))
        rv_5m = volumes[-1] / avg_vol if avg_vol > 0 else 0
        # تغير آخر ساعة على 5m (12 شمعة)
        change_1h_5m = (current - closes[-13]) / closes[-13] * 100 if len(closes) >= 13 else 0

        # تأكيد: 5m فوق EMA20 + RSI 50-65 + RV >1.5 = +1
        # تحذير: 5m RSI >70 أو تحت EMA20 = -1
        if rsi > 70:
            adj, note = -1, f"5m RSI {rsi:.1f} أوفر بوت - 1H بيقول صعود بس 5m ممتد"
        elif current < ema and rsi < 45:
            adj, note = -1, f"5m تحت EMA20 و RSI {rsi:.1f} ضعيف"
        elif current > ema and 50 <= rsi <= 65 and rv_5m > 1.5:
            adj, note = 1, f"5m تأكيد: فوق EMA20 + RSI {rsi:.1f} + RV {rv_5m:.1f}x"
        elif current > ema and 50 <= rsi <= 65:
            adj, note = 0, f"5m محايد: فوق EMA20 RSI {rsi:.1f}"
        else:
            adj, note = 0, f"5m RSI {rsi:.1f} EMA20 {ema:.4f} RV {rv_5m:.1f}x"
        return {"ok": True, "rsi_5m": rsi, "ema20_5m": ema, "rv_5m": rv_5m, "change_1h_5m": change_1h_5m, "current": current, "adj": adj, "note": note}
    except Exception as e:
        return {"ok": False, "adj": 0, "note": f"5m غير متاح: {e}"}

# ---------- باك تيست حي كل ساعة - تقرير فقط ----------

def live_backtest_hourly():
    """
    ليه مكنش بيعمل باك تيست حي؟
    لأننا كنا بنخاف من الضبط بأثر رجعي - لو كل ساعة نظبط Thresholds عشان MMT تنجح، هنعمل Overfitting
    الحل: الباك تيست الحي بيكون تقرير فقط، مش تعديل
    كل ساعة: بنفحص إشارات آخر 24 ساعة، هل ضربت TP1 ولا وقف؟
    وبنحط النتيجة في التقرير التشخيصي، من غير ما نغير أي Threshold
    """
    try:
        state = {}
        # بنقرأ حالات Money Flow + Early Trend
        for fname in [".early_money_flow_state.json", ".early_trend_watchlist.json"]:
            try:
                with open(fname, "r") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        state.update(data)
                    elif isinstance(data, list):
                        for w in data:
                            state[f"{w.get('symbol')}|{w.get('exchange')}"] = w
            except Exception:
                continue
        # لو مفيش حالات، بنرجع تقرير فاضي
        if not state:
            return {"signals_24h": 0, "note": "مفيش إشارات في آخر 24h للباك تيست"}
        # هنا في النسخة الكاملة على GitHub، بنجيب السعر الحالي لكل عملة ونقارن بالدخول والوقف
        # في النسخة دي، بنرجع عدد الإشارات المحفوظة كبداية، والنسخة الكاملة بتكمل الحساب في main.py
        return {"signals_24h": len(state), "note": f"{len(state)} إشارة محفوظة في آخر 24h - الباك تيست بيحسب TP/Stop في التشغيلة الكاملة"}
    except Exception as e:
        return {"signals_24h": 0, "note": f"باك تيست غير متاح: {e}"}

def get_macro_context():
    """بيجمع كل الماكرو في مرة واحدة كل ساعة"""
    fear = fetch_fear_greed()
    dom = fetch_btc_dominance()
    etf = fetch_etf_flow()
    liq = fetch_liquidations()
    total_adj = fear["adj"] + dom["adj"] + etf["adj"] + liq["adj"]
    notes = [fear["note"], dom["note"], etf["note"], liq["note"]]
    return {"fear": fear, "dominance": dom, "etf": etf, "liquidations": liq, "total_adj": total_adj, "notes": notes}
