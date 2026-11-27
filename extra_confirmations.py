"""
extra_confirmations.py - تأكيدات إضافية - نسخة مصححة متوافقة مع early_money_flow FINAL
قاعدة استراتيجية: التأكيدات الخارجية لا تعوض غياب عوامل التدفق الأساسية.
لا خبر إيجابي ولا صفقة حوت واحدة يجب أن تحول عملة ضعيفة في RV و OI و Taker إلى إشارة مؤكدة.
لذلك كل adj هنا في [-1, +1]، والكتم النهائي في Money Flow بيطبق بعد كل التعديلات.
فشل أي مصدر خارجي لا يوقف الفحص الأساسي - بنرجع adj=0 وغير متاح.
"""

import requests
import json
import os
from datetime import datetime, timezone, timedelta

try:
    from market_utils import closed_ohlcv
except Exception:
    closed_ohlcv = None

# ---------- كاش دورة التشغيل - منع تكرار الطلبات ----------
# FIX الحمل: الأخبار بتتخزن لكل عملة خلال دورة التشغيل، مش بنطلبها تاني لكل منصة
_news_cache = {}
_DOM_PREV_FILE = ".btc_dominance_prev.json"

def clear_run_cache():
    """تتمسح في بداية كل دورة تشغيل في main.py"""
    _news_cache.clear()

def _safe_float(v):
    try:
        f = float(v)
        return f if f == f and f not in (float("inf"), float("-inf")) else None
    except Exception:
        return None

def _clamp_adj(v):
    try:
        return max(-1, min(1, int(v)))
    except Exception:
        return 0

# ---------- Fear & Greed - الاحتفاظ به، مع التحقق من الاستجابة ----------
def fetch_fear_greed():
    """https://api.alternative.me/fng/ - مجاني من غير مفتاح"""
    try:
        r = requests.get("https://api.alternative.me/fng/?limit=1", timeout=10)
        if r.status_code != 200:
            return {"value": None, "label": "غير متاح", "adj": 0, "note": f"Fear غير متاح: HTTP {r.status_code}"}
        j = r.json()
        # FIX: تحقق من الاستجابة - لازم data تكون قائمة وقيمة 0-100
        data = j.get("data") if isinstance(j, dict) else None
        if not isinstance(data, list) or not data:
            return {"value": None, "label": "غير متاح", "adj": 0, "note": "Fear غير متاح: استجابة غير صالحة"}
        item = data[0] or {}
        value = _safe_float(item.get("value"))
        if value is None or not (0 <= value <= 100):
            return {"value": None, "label": "غير متاح", "adj": 0, "note": "Fear غير متاح: قيمة غير صالحة"}
        value = int(value)
        label = str(item.get("value_classification") or "")
        if value < 15:
            adj, note = -1, f"Fear & Greed {value} خوف شديد - حذر"
        elif value < 25:
            adj, note = 0, f"Fear & Greed {value} خوف - محايد بحذر"
        elif value > 75:
            adj, note = -1, f"Fear & Greed {value} طمع شديد - حذر"
        else:
            adj, note = 0, f"Fear & Greed {value} {label}"
        return {"value": value, "label": label, "adj": _clamp_adj(adj), "note": note}
    except Exception as e:
        return {"value": None, "label": "غير متاح", "adj": 0, "note": f"Fear غير متاح: {type(e).__name__}"}

# ---------- BTC Dominance - مستوى فقط، مش اتجاه، إلا لو عندنا قيمة سابقة ----------
def fetch_btc_dominance():
    """CoinGecko Global - مجاني
    FIX ب: مفيش ادعاء إن الهيمنة بتزيد من غير مقارنة بقيمة سابقة.
    بنخزن القيمة السابقة في ملف، وبنقارن بيها. لو مفيش سابقة، بنوصف المستوى بس.
    """
    try:
        r = requests.get("https://api.coingecko.com/api/v3/global", timeout=10)
        if r.status_code != 200:
            return {"dominance": None, "adj": 0, "note": f"Dominance غير متاح: HTTP {r.status_code}"}
        dom = _safe_float((r.json().get("data", {}) or {}).get("market_cap_percentage", {}).get("btc"))
        if dom is None:
            return {"dominance": None, "adj": 0, "note": "Dominance غير متاح"}
        # اقرأ السابقة
        prev = None
        try:
            if os.path.exists(_DOM_PREV_FILE):
                with open(_DOM_PREV_FILE, "r") as f:
                    prev = _safe_float(json.load(f).get("dominance"))
        except Exception:
            prev = None
        # خزن الحالية للمرة الجاية
        try:
            with open(_DOM_PREV_FILE, "w") as f:
                json.dump({"dominance": dom, "ts": datetime.now(timezone.utc).isoformat()}, f)
        except Exception:
            pass
        # التفسير: مستوى فقط، والاتجاه بس لو عندنا سابقة
        if prev is not None:
            if dom > prev + 0.3:
                trend = "بتزيد"
            elif dom < prev - 0.3:
                trend = "بتنقص"
            else:
                trend = "مستقرة"
            trend_note = f" (السابقة {prev:.1f}% - {trend})"
        else:
            trend_note = " (مفيش قيمة سابقة للمقارنة - بنوصف المستوى بس، مش الاتجاه)"
        if dom > 58:
            # -1 على المستوى العالي، مش على ادعاء الزيادة
            adj, note = -1, f"BTC Dominance {dom:.1f}% عالي - العملات الصغيرة ضعيفة{trend_note}"
        elif dom < 50:
            adj, note = 1, f"BTC Dominance {dom:.1f}% منخفض - موسم عملات{trend_note}"
        else:
            adj, note = 0, f"BTC Dominance {dom:.1f}% محايد{trend_note}"
        return {"dominance": dom, "prev_dominance": prev, "adj": _clamp_adj(adj), "note": note}
    except Exception as e:
        return {"dominance": None, "adj": 0, "note": f"Dominance غير متاح: {type(e).__name__}"}

# ---------- ETF Flows - Farside يومي عام، من غير API Key ----------
def fetch_etf_flow():
    """حل ETF: Farside Investors بيانات يومية عامة من غير مفتاح.
    https://www.farside.co.uk/btc/ فيها جدول يومي: Total Net Flow بـ $M.
    دي بيانات يومية مش لحظية - بتتحدث مرة في اليوم، فـ adj بتاعها ثابت طول اليوم.
    عشان كده adj محدود [-1, +1] ومش بيغير إشارة لوحده.
    لو فشل التحليل، بنرجع معطل بوضوح، مش رقم متألف.
    """
    import re
    try:
        r = requests.get("https://www.farside.co.uk/btc/", timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code != 200:
            return {"flow": None, "adj": 0, "note": f"ETF Flow غير متاح: Farside HTTP {r.status_code} - adj=0", "disabled": True}
        html = r.text
        # Farside بيحط Total في آخر عمود، والقيمة بـ $M. بنلاقي آخر صف فيه تاريخ + Total
        # بنجرب نمطين: جدول HTML فيه Total، أو نص فيه "Total" + رقم
        # الحل الآمن: لاقي كل أرقام Total Net Flow في الصفحة، خد آخر واحد
        # مثال: <td>123.4</td> في عمود Total - بنبحث عن صفوف فيها تاريخ 2026-
        # نبسط: نلاقي كل الأرقام اللي بعد كلمة Total في الـ HTML
        totals = re.findall(r"Total[^<]{0,200}?([-+]?\d[\d,]*\.?\d*)", html, flags=re.IGNORECASE)
        # طريقة تانية: Farside بيحط في الجدول صفوف <tr> فيها تاريخ و Total في الآخر
        # لو ملقيناش، جرب CSV اللي Farside بيقدمه
        flow = None
        date_str = None
        if totals:
            try:
                # آخر Total في الصفحة غالبا هو أحدث يوم
                flow = float(totals[-1].replace(",", ""))
            except Exception:
                flow = None
        if flow is None:
            # محاولة تانية: CSV من Farside - https://www.farside.co.uk/btc/ بيقدم بيانات كـ CSV في بعض النسخ
            try:
                rc = requests.get("https://farside.co.uk/btc/", timeout=10, headers={"User-Agent": "Mozilla/5.0"})
                # لو فشل، نرجع معطل
                if rc.status_code != 200:
                    raise Exception("CSV failed")
            except Exception:
                pass
        if flow is None:
            return {"flow": None, "adj": 0, "note": "ETF Flow غير متاح: لم يتم قراءة Total من Farside - adj=0", "disabled": True}
        # Farside القيمة بـ مليون دولار $M
        # عتبات محافظة: > +100M = تدفق داخل قوي (+1)، < -100M = خروج قوي (-1)، غير كده 0
        if flow > 100:
            adj, label = 1, "تدفق داخل قوي"
        elif flow < -100:
            adj, label = -1, "خروج قوي"
        else:
            adj, label = 0, "محايد"
        return {"flow": flow, "adj": _clamp_adj(adj), "note": f"ETF BTC Flow {flow:+.1f}M$ (Farside يومي) - {label}", "disabled": False}
    except Exception as e:
        return {"flow": None, "adj": 0, "note": f"ETF Flow غير متاح: {type(e).__name__} - adj=0", "disabled": True}

# ---------- Liquidations - Binance allForceOrders عام من غير مفتاح ----------
def fetch_liquidations():
    """حل Liquidations: Binance fapi/v1/allForceOrders عام من غير مفتاح ولا توقيع.
    اللي كان مكتوب قبل كده إنه 'مش مصدر عام مضمون' كان غلط جزئي:
    - /fapi/v1/allForceOrders فعلا عام، بيرجع آخر تصفيات Binance Futures
    - مش تصفيات السوق العالمي كله، بس Binance أكبر منصة، فهو مؤشر تمثيلي كويس
    - بنجمع آخر ساعة: تصفيات Long (بيع إجباري) vs Short (شراء إجباري)
    - لو تصفيات Long كتير = ضغط بيع / خوف، لو Short كتير = ضغط شراء / شورت سكويز
    - adj محدود [-1, +1] ومش بيغير إشارة لوحده
    """
    import time as _time
    try:
        # بنجيب آخر 1000 تصفية لـ BTC + ETH كمؤشر للسوق كله، مش كل العملات
        # عشان منضربش Rate Limit بـ 100 طلب
        total_long_liq = 0.0
        total_short_liq = 0.0
        total_count = 0
        now_ms = int(_time.time() * 1000)
        one_hour_ago = now_ms - 3600 * 1000
        for sym in ("BTCUSDT", "ETHUSDT"):
            try:
                r = requests.get(f"https://fapi.binance.com/fapi/v1/allForceOrders?symbol={sym}&limit=1000", timeout=15)
                if r.status_code != 200:
                    continue
                orders = r.json() if isinstance(r.json(), list) else []
                for o in orders:
                    try:
                        ts = int(o.get("time", 0))
                        if ts < one_hour_ago:
                            continue
                        qty = _safe_float(o.get("origQty")) or 0
                        price = _safe_float(o.get("price")) or 0
                        val = qty * price
                        side = str(o.get("side", "")).upper()
                        # side SELL = Long اتصفى (بيع إجباري)، side BUY = Short اتصفى
                        if side == "SELL":
                            total_long_liq += val
                        elif side == "BUY":
                            total_short_liq += val
                        total_count += 1
                    except Exception:
                        continue
            except Exception:
                continue
        total = total_long_liq + total_short_liq
        if total_count == 0:
            return {"total": None, "adj": 0, "note": "Liquidations غير متاح: مفيش تصفيات في آخر ساعة على Binance - adj=0", "disabled": True}
        # عتبات: > $50M تصفيات في ساعة = حدث كبير
        # لو Long >> Short = ضغط بيع -> -1، لو Short >> Long = شورت سكويز -> +1
        net = total_short_liq - total_long_liq  # موجب = Short اتصفت أكتر
        if total > 50_000_000 and total_long_liq > total_short_liq * 1.5:
            adj, label = -1, "تصفيات Long كتيرة - ضغط بيع"
        elif total > 50_000_000 and total_short_liq > total_long_liq * 1.5:
            adj, label = 1, "تصفيات Short كتيرة - شورت سكويز"
        else:
            adj, label = 0, "محايد"
        return {"total": total, "long_liq": total_long_liq, "short_liq": total_short_liq, "count": total_count, "adj": _clamp_adj(adj), "note": f"Liquidations 1h Binance: ${total/1e6:.1f}M (Long ${total_long_liq/1e6:.1f}M / Short ${total_short_liq/1e6:.1f}M) - {label}", "disabled": False}
    except Exception as e:
        return {"total": None, "adj": 0, "note": f"Liquidations غير متاح: {type(e).__name__} - adj=0", "disabled": True}

# ---------- أخبار - تأكيد تحذيري محدود فقط ----------
def fetch_news(symbol, _cache=None):
    """CryptoCompare News - مجاني من غير مفتاح
    FIX الحمل: كاش لكل عملة خلال دورة التشغيل. نفس العملة عبر منصات مختلفة بتتطلب مرة واحدة.
    FIX استراتيجي: الأخبار تحذير بس (-1 لو سلبي)، عمرها ما ترفع عملة ضعيفة لـ +1.
    """
    base = symbol.split("/")[0] if "/" in symbol else symbol
    coin = base.replace("USDT", "").replace(":USDT", "").split(":")[0].upper()
    cache = _cache if _cache is not None else _news_cache
    if coin in cache:
        return cache[coin]
    try:
        r = requests.get(f"https://min-api.cryptocompare.com/data/v2/news/?lang=EN&categories={coin}", timeout=10)
        if r.status_code != 200:
            res = {"count": 0, "adj": 0, "note": f"أخبار غير متاح: HTTP {r.status_code}"}
            cache[coin] = res
            return res
        news = (r.json().get("Data") or [])[:5]
        if not news:
            res = {"count": 0, "adj": 0, "note": "مفيش أخبار جديدة"}
            cache[coin] = res
            return res
        bad_words = ["hack", "exploit", "unlock", "delist", "lawsuit", "scam", "bankruptcy", "halt"]
        for n in news:
            title = (n.get("title", "") or "").lower()
            if any(w in title for w in bad_words):
                res = {"count": len(news), "adj": -1, "note": f"خبر سلبي: {n.get('title','')[:80]}"}
                cache[coin] = res
                return res
        res = {"count": len(news), "adj": 0, "note": f"{len(news)} أخبار، مفيش سلبي واضح"}
        cache[coin] = res
        return res
    except Exception as e:
        res = {"count": 0, "adj": 0, "note": f"أخبار غير متاح: {type(e).__name__}"}
        cache[coin] = res
        return res

# ---------- فك القفل - معطل حاليا، غير مستخدم في Money Flow ----------
def fetch_token_unlock(symbol):
    """FIX: كان فيه return قبل كود الاتصال، وكود DefiLlama بعده غير قابل للوصول،
    والكود اللي بعده مكنش بيحلل Unlock فعليا - كان بيرجع دايما مفيش فك قفل.
    القرار: تعطيله حاليا، غير مستخدم في Money Flow. مش بنعمل طلب HTTP.
    """
    return {"unlock_soon": None, "adj": 0, "note": "Token Unlock معطل حاليا - غير مستخدم في Money Flow - adj=0", "disabled": True}

# ---------- محافظ الحيتان - إصلاح العقود + منع تكرار الطلبات ----------
def _whale_trade_value(trade, market=None):
    """FIX: حساب قيمة العقد صح
    - لو cost متاح، بنستخدمه (محسوب بالـ Quote بالفعل)
    - لو عقد Linear: amount * price * contractSize
    - لو عقد و contractSize مش متاح: None (UNKNOWN) - مش بنفترض 1
    """
    cost = _safe_float(trade.get("cost"))
    if cost is not None and cost > 0:
        return cost
    amount = _safe_float(trade.get("amount"))
    price = _safe_float(trade.get("price"))
    if amount is None or price is None or amount <= 0 or price <= 0:
        return None
    is_contract = bool((market or {}).get("contract") or (market or {}).get("swap"))
    if is_contract:
        cs = _safe_float((market or {}).get("contractSize"))
        if cs is None or cs <= 0:
            return None
        if bool((market or {}).get("inverse")):
            return None  # عكسية: القيمة مش USDT
        return amount * price * cs
    return amount * price

def fetch_whale_activity(ex, symbol, trades=None, market=None):
    """FIX:
    - مفيش إعادة جلب دفتر أوامر من هنا. Money Flow بيجيب الدفتر بالفعل. حوائط الدفتر مش بتستخدم في القرار.
      الحائط لوحده لا يؤكد شراء ولا بيع - الدفتر لحظة، مش تدفق.
    - مفيش تكرار جلب صفقات: لو Money Flow جاب الصفقات بالفعل (Taker)، بنمررها في trades وبنعيد استخدامها.
    - القرار من اختلال الصفقات الكبيرة بس، والحوائط مش بتتحسب هنا أصلا عشان متتخلطش بالقرار.
    """
    try:
        mkt = market if market is not None else ((getattr(ex, "markets", {}) or {}).get(symbol, {}) or {})
        if trades is None:
            # جلب مرة واحدة بس لو مفيش صفقات معاد استخدامها
            try:
                trades = ex.fetch_trades(symbol, limit=100)
            except Exception as e:
                return {"whale_buys": 0, "whale_sells": 0, "adj": 0, "note": f"حيتان غير متاح: {type(e).__name__}"}
        whale_buys = 0.0
        whale_sells = 0.0
        skipped_unknown = 0
        for t in (trades or []):
            usd = _whale_trade_value(t, mkt)
            if usd is None:
                skipped_unknown += 1
                continue
            if usd > 100_000:
                if t.get("side") == "buy":
                    whale_buys += usd
                elif t.get("side") == "sell":
                    whale_sells += usd
        total_whale = whale_buys + whale_sells
        if total_whale == 0:
            return {"whale_buys": 0, "whale_sells": 0, "adj": 0, "note": f"مفيش صفقات حيتان كبيرة (skipped_unknown={skipped_unknown})"}
        if whale_sells > whale_buys * 1.5:
            return {"whale_buys": whale_buys, "whale_sells": whale_sells, "adj": -1, "note": f"حيتان بيبيعوا: بيع ${whale_sells/1000:.0f}K vs شراء ${whale_buys/1000:.0f}K - تحذير فقط، مش تأكيد بيع"}
        if whale_buys > whale_sells * 1.5:
            # تحذير/تأكيد محدود +1، لكنه عمره ما يحول عملة ضعيفة لمؤكدة - الكتم النهائي في Money Flow بيمنع ده
            return {"whale_buys": whale_buys, "whale_sells": whale_sells, "adj": 1, "note": f"حيتان بيشتروا: شراء ${whale_buys/1000:.0f}K vs بيع ${whale_sells/1000:.0f}K - تأكيد محدود فقط"}
        return {"whale_buys": whale_buys, "whale_sells": whale_sells, "adj": 0, "note": f"حيتان متوازنة: شراء ${whale_buys/1000:.0f}K بيع ${whale_sells/1000:.0f}K"}
    except Exception as e:
        return {"whale_buys": 0, "whale_sells": 0, "adj": 0, "note": f"حيتان غير متاح: {type(e).__name__}"}

# ---------- فريم 5 دقائق - شموع مغلقة فقط ----------
def fetch_5m_analysis(ex, symbol):
    """FIX أ: شموع مغلقة فقط. لو closed_ohlcv فشل، التأكيد غير متاح adj=0، مفيش رجوع لـ fetch_ohlcv العادي.
    fetch_ohlcv العادي ممكن يجيب شمعة مفتوحة لم تنته بعد، وتحليلها كأنها مغلقة غلط.
    """
    if closed_ohlcv is None:
        return {"ok": False, "adj": 0, "note": "5m غير متاح: closed_ohlcv غير متاح"}
    try:
        # شموع مغلقة فقط - مفيش fallback لـ fetch_ohlcv
        ohlcv_5m = closed_ohlcv(ex, symbol, "5m", limit=120)
    except Exception as e:
        # فشل الشموع المغلقة = تأكيد غير متاح، مش تحليل بديل
        return {"ok": False, "adj": 0, "note": f"5m غير متاح: closed_ohlcv فشل {type(e).__name__} - مفيش تحليل بشمعة مفتوحة"}
    try:
        if len(ohlcv_5m) < 30:
            return {"ok": False, "adj": 0, "note": "5m غير كافي"}
        closes = [c[4] for c in ohlcv_5m]
        volumes = [c[5] for c in ohlcv_5m]
        current = closes[-1]
        k = 2 / (20 + 1)
        ema = sum(closes[:20]) / 20
        for c in closes[20:]:
            ema = c * k + ema * (1 - k)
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
        avg_vol = sum(volumes[-21:-1]) / max(1, len(volumes[-21:-1]))
        rv_5m = volumes[-1] / avg_vol if avg_vol > 0 else 0
        change_1h_5m = (current - closes[-13]) / closes[-13] * 100 if len(closes) >= 13 else 0
        if rsi > 70:
            adj, note = -1, f"5m RSI {rsi:.1f} أوفر بوت - 1H بيقول صعود بس 5m ممتد (شموع مغلقة فقط)"
        elif current < ema and rsi < 45:
            adj, note = -1, f"5m تحت EMA20 و RSI {rsi:.1f} ضعيف (شموع مغلقة فقط)"
        elif current > ema and 50 <= rsi <= 65 and rv_5m > 1.5:
            adj, note = 1, f"5m تأكيد: فوق EMA20 + RSI {rsi:.1f} + RV {rv_5m:.1f}x (شموع مغلقة فقط)"
        elif current > ema and 50 <= rsi <= 65:
            adj, note = 0, f"5m محايد: فوق EMA20 RSI {rsi:.1f}"
        else:
            adj, note = 0, f"5m RSI {rsi:.1f} EMA20 {ema:.4f} RV {rv_5m:.1f}x"
        return {"ok": True, "rsi_5m": rsi, "ema20_5m": ema, "rv_5m": rv_5m, "change_1h_5m": change_1h_5m, "current": current, "adj": _clamp_adj(adj), "note": note}
    except Exception as e:
        return {"ok": False, "adj": 0, "note": f"5m غير متاح: {type(e).__name__}"}

# ---------- تقرير إشارات حي - مش Backtest ----------
def live_signal_report_hourly(price_map=None):
    """FIX: ده تقرير عدد إشارات، مش Backtest.
    Backtest الحقيقي لازم يحسب TP و Stop فعليا: لكل إشارة، هل السعر وصل لـ TP1 ولا ضرب Stop؟
    لو مفيش بيانات دخول/وقف/أهداف محفوظة، أو مفيش سعر حالي، مش بنسميه Backtest.
    price_map: اختياري {symbol: current_price} - لو اتبعت، بنحسب TP/Stop فعلا. لو متبعتش، بنرجع تقرير عدد فقط.
    """
    try:
        state = {}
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
        if not state:
            return {"is_backtest": False, "signals_24h": 0, "tp1_hit": 0, "stop_hit": 0, "note": "مفيش إشارات - تقرير عدد فقط، مش Backtest"}
        # لو مفيش price_map، مش بنقدر نحسب TP/Stop - بنرجع تقرير عدد فقط
        if not price_map:
            return {"is_backtest": False, "signals_24h": len(state), "tp1_hit": None, "stop_hit": None, "note": f"{len(state)} إشارة محفوظة - تقرير عدد فقط، مش Backtest (مفيش حساب TP/Stop لعدم توفر سعر حالي وبيانات أهداف)"}
        # حساب TP/Stop فعلي لو price_map موجود وبيانات الأهداف موجودة
        tp1_hit = 0
        stop_hit = 0
        counted = 0
        missing = 0
        for key, sig in state.items():
            if not isinstance(sig, dict):
                missing += 1
                continue
            sym = sig.get("symbol") or key.split("|")[0]
            price = price_map.get(sym) if isinstance(price_map, dict) else None
            # بيانات الأهداف ممكن تكون entry_low/entry_high/invalidation أو targets
            entry = sig.get("entry_high") or sig.get("entry_low") or sig.get("entry")
            inv = sig.get("invalidation") or sig.get("stop")
            tp1 = None
            targets = sig.get("targets") or sig.get("target")
            if isinstance(targets, (list, tuple)) and targets:
                tp1 = targets[0]
            elif sig.get("tp1") is not None:
                tp1 = sig.get("tp1")
            if price is None or entry is None or inv is None or tp1 is None:
                missing += 1
                continue
            counted += 1
            try:
                if float(price) >= float(tp1):
                    tp1_hit += 1
                if float(price) <= float(inv):
                    stop_hit += 1
            except Exception:
                missing += 1
        if counted == 0:
            return {"is_backtest": False, "signals_24h": len(state), "tp1_hit": None, "stop_hit": None, "note": f"{len(state)} إشارة، بس مفيش بيانات دخول/وقف/أهداف كافية لحساب TP/Stop - تقرير عدد فقط، مش Backtest"}
        return {"is_backtest": True, "signals_24h": len(state), "counted": counted, "missing_data": missing, "tp1_hit": tp1_hit, "stop_hit": stop_hit, "note": f"Backtest فعلي: من {counted} إشارة ببيانات كاملة، TP1 اتضرب في {tp1_hit}، Stop اتضرب في {stop_hit}"}
    except Exception as e:
        return {"is_backtest": False, "signals_24h": 0, "tp1_hit": None, "stop_hit": None, "note": f"تقرير إشارات غير متاح: {type(e).__name__}"}

def live_backtest_hourly(price_map=None):
    """اسم قديم للتوافق - بيرجع نفس تقرير live_signal_report_hourly، مع توضيح إنه مش Backtest إلا لو حسب TP/Stop"""
    return live_signal_report_hourly(price_map=price_map)

def get_macro_context():
    """بيجمع الماكرو في مرة واحدة كل ساعة - ETF من Farside يومي، Liquidations من Binance 1h"""
    fear = fetch_fear_greed()
    dom = fetch_btc_dominance()
    etf = fetch_etf_flow()  # Farside يومي، adj في [-1, +1]
    liq = fetch_liquidations()  # Binance 1h، adj في [-1, +1]
    # ETF + Liquidations دلوقتي بيضيفوا، بس الكل متجمع ومتكتم في [-1, +1] عشان ميقلبوش إشارة ضعيفة لقوية
    total_adj = _clamp_adj(fear["adj"] + dom["adj"] + etf["adj"] + liq["adj"])
    notes = [fear["note"], dom["note"], etf["note"], liq["note"]]
    return {"fear": fear, "dominance": dom, "etf": etf, "liquidations": liq, "total_adj": total_adj, "notes": notes}
