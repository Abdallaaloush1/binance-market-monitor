"""
Early Trend V9 Gainers - بيشوف الرابحون
- في Bear Mode: WATCH مسموح للرابحون، ENTRY ممنوع
- Top 20 Gainers بيدخلوا الـ Universe حتى لو فوليومهم 1M
- فلتر الأسهم (bStocks) لسه شغال - MUUB و CYPHB و AVGOB هيتفلتروا
- الكسر الوهمي وصيد الوقوف والفاندينج المزدحم لسه مرفوضين
Early Trend V8 Manipulation-Proof - تحليل صح 100% من ناحية البوت
- لازم قفلتين فوق الكسر مش شمعة واحدة (كسر وهمي مرفوض)
- ديل تحت الدعم وقفلة فوقه = صيد وقوف - مرفوض
- فاندينج مزدحم فوق 0.05% = مرفوض
- OI Divergence = مرفوض
- لازم 15m + دعم متجرب مرتين + مفيش مقاومة قريبة
- مفيش دخول في Bear Mode
Early Trend V7 Ultra-Strict - صفقات أمان أقوى
- WATCH >=7, ENTRY >=9
- مفيش دخول في Bear Mode
- لازم 15m فوق EMA50 + RSI فوق 50
- لازم دعم متجرب مرتين على 4 ساعات
- مفيش مقاومة على بعد 3-5% فوق الدخول
- مفيش ENTRY لو السعر تحت EMA99 على 4 ساعات
نظام مستقل تماما عن Reversal
لا يعدل ولا يخفف فلاتر Reversal
مرحلتين: WATCH (مراقبة) -> ENTRY (دخول بعد التأكيد)
الجودة ثابتة: WATCH >= 6 / ENTRY >= 8
"""

import os
import json
import time
from datetime import datetime, timezone, timedelta

import ccxt

WATCHLIST_FILE = ".early_trend_watchlist.json"
ENTERED_FILE = ".early_trend_entered.json"
WATCH_EXPIRY_HOURS = 4
WATCH_MIN_SCORE = 7  # V7 Ultra-Strict: من 6 لـ 7
ENTRY_MIN_SCORE = 9  # V7 Ultra-Strict: من 8 لـ 9 - مفيش 8/10 تاني

# فلاتر صارمة - لا تخفيف
MIN_QUOTE_VOLUME = 5_000_000  # خفض من 10M لـ 5M عشان AVA-type: SPACE 21M و ICNT 59M يدخلوا، و AVA 3.6M هيتغطى من Money Flow (500k)
UNIVERSE_SIZE = 150
MAX_SYMBOLS = 80
MAX_PUMP_24H = 50.0
MAX_FUNDING = 0.001
MIN_VOLUME_SPIKE = 2.0
MAX_WATCH_PER_RUN = 5
MAX_ENTRY_PER_RUN = 5

STABLECOINS = {"USDT","USDC","USDE","DAI","FDUSD","TUSD","USDG","USDGO","USDO","USDD","USDP","GUSD","FRAX","LUSD","SUSDE","USDS","PYUSD","EURI","XUSD","USD1","USDJ","USDK"}
R_CRYPTO_WHITELIST = {"RENDER","RUNE","ROSE","RAY","RLC","RNDR","RSR","RVN","RPL","REQ","RIF","RAD","RARE","RBN","RARI","RDNT","RATS","RNS","RBX","RBC","RNT","RING","RIDE","RND","RACA","RFOX","RMRK","RWA","RHEA"}
# OKX / Gate أسهم مرمزة بتبدأ بـ X: XNVDA=Nvidia, XAAPL=Apple, XTSLA=Tesla - مش كريبتو
X_CRYPTO_WHITELIST = {"XRP","XLM","XMR","XTZ","XCH","XEC","XRD","XDC","XPR","XAI","XNO","XEM","XCN","XEN","XAVA","XBT","XVS","XVG","XEM","XFT","XPLA","XPRT","XNY","XEP","XCAD","XDEFI","XDB","XKI","XMD","XNL","XRD","XRT"}
STOCK_TOKENS = {"XAUT", "XAUP", "PAXG", "XAU", "RGLD","RWMT","RCSCO","RQQQ","RASML","RXLF","RNVDA","RAAPL","RMSFT","RTSLA","RGOOG","RAMZN","RMETA","RCOIN","RHOOD","RPLTR","RAMD","RINTC","RABNB","RJPM","RV","RSPX","RNDX","RDJI","RTSM","RARM","RUAL","RDAL","RBA","RCAT","RHD","RMA","RVISA","RMAST","RPYPL","RGOOGL","RBRK","RCRM","RADBE","RORCL","RUNH","RGDX","RAVGO","RIWM","RTTWO","RCRWD","RTGT",
# أسهم مرمزة من غير بادئة R/X - دي اللي بتعدي زي NVDX
"NVDX","NVDA","NVDAX","AAPLX","AAPL","TSLAX","TSLA","GOOGLX","GOOGL","GOOG","AMZNX","AMZN","METAX","META","MSFTX","MSFT","NFLX","NFLXX","AMD","AMDX","INTC","COIN","HOOD","PLTR","SPX","SPX500","NDX","NDX100","DJI","DJI30","QQQ","SPY","DIA","IWM","AAPL","NVDA","TSLA","AMZN","GOOG","META","MSFT","AMD","INTC","AVGO","CRM","ADBE","ORCL","UNH","GDX","COST","MCD","DIS","V","MA","JPM","BAC","WMT","HD","CAT","BA","UAL","DAL","ARM","TSM","ASML","CRWD","TGT","PLTR","HOOD","COIN","MSTR","RIOT","MARA","CLSK",
# أسهم مرمزة بصيغة X + سهم على Gate/OKX/Bitget - NVDX مثال
"XNVDX","XNVDA","XNVD","XAAPL","XTSLA","XGOOG","XAMZN","XMETA","XMSFT","XAMD","XINTC","XCOIN","XHOOD","XPLTR","XSPX","XNDX",
# عملات وهمية مش كريبتو - ذهب وفضة وسلع
"XAU","XAG","XPT","XPD","USOIL","UKOIL","GOLD","SILVER","OIL","NGAS","WHEAT","CORN"}

# تيكرز أسهم أمريكية معروفة - لو العملة اسمها كده يبقى سهم مش كريبتو
US_STOCK_TICKERS = {"NVDA","AAPL","TSLA","GOOG","GOOGL","AMZN","META","MSFT","AMD","INTC","AVGO","NFLX","CRM","ADBE","ORCL","UNH","COST","MCD","DIS","V","MA","JPM","BAC","WMT","HD","CAT","BA","UAL","DAL","ARM","TSM","ASML","CRWD","TGT","PLTR","HOOD","COIN","MSTR","SPY","QQQ","DIA","IWM","SPX","NDX","DJI"}

def is_stock_token(base, exchange):
    base = base.upper()
    ex = exchange.lower()
    if base in STOCK_TOKENS:
        return True
    # NVDX / AAPLX / TSLAX : سهم + X في الآخر على Bitget/Gate - دي أسهم مرمزة مش كريبتو
    # الكريبتو الحقيقي اللي بينتهي بـ X زي IMX و ARB و OP مش في القايمة دي فمش هيتأثر
    if base in {"NVDX","AAPLX","TSLAX","GOOGLX","AMZNX","METAX","MSFTX","NFLXX","AMDX","COINX","HOODX","PLTRX","SPXX","NDXX"}:
        return True
    # لو الاسم نفسه تيكر سهم أمريكي بالظبط - NVDA, AAPL, TSLA - يبقى سهم
    if base in US_STOCK_TICKERS:
        return True
    # Bitget: R + سهم -> RUNH, RGDX, RAVGO
    if ex == "bitget" and base.startswith("R") and base not in R_CRYPTO_WHITELIST:
        return True
    # OKX + Gate: X + سهم -> XNVDA, XAAPL, XTSLA
    # كريبتو حقيقي بيبدأ بـ X زي XRP و XLM و XMR متساب في القايمة البيضا
    if ex in ("okx", "gate", "bitget") and base.startswith("X") and base not in X_CRYPTO_WHITELIST:
        # XNVDA طوله 5، XTSLA طوله 5، XAAPL طوله 5 - كلهم أسهم
        # لو كان X + 2-4 حروف و مش في القايمة البيضا يبقى سهم
        return True
    return False

def fmt_price(p):
    try:
        p = float(p)
    except:
        return "0"
    if p == 0:
        return "0.0000"
    if p >= 1000:
        return f"{p:.2f}"
    if p >= 100:
        return f"{p:.2f}"
    if p >= 1:
        return f"{p:.4f}"
    if p >= 0.01:
        return f"{p:.6f}"
    if p >= 0.0001:
        return f"{p:.8f}"
    return f"{p:.10f}"

def is_valid_symbol(sym, exchange=""):
    base = sym.split("/")[0].split(":")[0].strip().upper()
    if base in STABLECOINS:
        return False
    # أي عملة بتبدأ بـ USD تبقى مستقرة: USDGO, USDG, USD1, USDD, USDO, USDX - كلهم دولار
    if base.startswith("USD"):
        return False
    # عملات مستقرة تانية بتتنكر: USDGO, USDO, EURC, EURT
    if base in {"USDGO","USDO","USDX","USDB","USDM","USDR","EURC","EURT","EURS"}:
        return False
    if is_stock_token(base, exchange):
        return False
    if base.endswith(("UP","DOWN","3L","3S","BULL","BEAR")) and len(base) > 4:
        return False
    return True


# ---------- حسابات فنية بدون مكتبات خارجية ----------

def calc_ema(closes, period):
    if len(closes) < period:
        return None
    k = 2 / (period + 1)
    ema = sum(closes[:period]) / period
    for c in closes[period:]:
        ema = c * k + ema * (1 - k)
    return ema


def calc_rsi(closes, period=14):
    if len(closes) < period + 1:
        return None
    gains, losses = [], []
    for i in range(1, period + 1):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0))
        losses.append(max(-diff, 0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    for i in range(period + 1, len(closes)):
        diff = closes[i] - closes[i - 1]
        avg_gain = (avg_gain * (period - 1) + max(diff, 0)) / period
        avg_loss = (avg_loss * (period - 1) + max(-diff, 0)) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def get_btc_regime(ex):
    """نحدد السوق Bear ولا لا من BTC على 1H. لو BTC تحت EMA50 وتحت EMA200 -> Bear Mode"""
    try:
        ohlcv = ex.fetch_ohlcv("BTC/USDT:USDT", "1h", limit=210)
    except Exception:
        try:
            ohlcv = ex.fetch_ohlcv("BTC/USDT", "1h", limit=210)
        except Exception:
            return False, "unknown"
    closes = [c[4] for c in ohlcv]
    if len(closes) < 200:
        return False, "unknown"
    ema50 = calc_ema(closes, 50)
    ema200 = calc_ema(closes, 200)
    last = closes[-1]
    # هبوط 24 ساعة
    chg24 = (last - closes[-24]) / closes[-24] * 100 if len(closes) >= 24 else 0
    if last < ema50 and last < ema200:
        return True, f"BTC تحت EMA50/EMA200 - هبوط 24h {chg24:.1f}%"
    if chg24 < -3:
        return True, f"BTC هبوط قوي 24h {chg24:.1f}%"
    return False, f"BTC فوق المتوسطات - هبوط 24h {chg24:.1f}%"


def is_4h_downtrend(ex, sym):
    """فلتر الفريم الكبير - DOGE كان تحت EMA99 على 4 ساعات والبوت مدخلش باله
    يرجع True لو الاتجاه هابط على 4 ساعات -> نرفض الـ ENTRY"""
    try:
        ohlcv4 = ex.fetch_ohlcv(sym, "4h", limit=120)
        closes4 = [c[4] for c in ohlcv4]
        if len(closes4) < 99:
            return False
        ema99_4 = calc_ema(closes4, 99)
        ema25_4 = calc_ema(closes4, 25)
        ema7_4 = calc_ema(closes4, 7)
        last = closes4[-1]
        rsi4 = calc_rsi(closes4, 14)
        # هابط لو: السعر تحت EMA99 + المتوسطات مترتبة هبوط EMA7 < EMA25 < EMA99
        if last < ema99_4 and ema7_4 < ema25_4 < ema99_4:
            return True
        # أو RSI على 4 ساعات تحت 45 والسعر تحت EMA99
        if rsi4 is not None and rsi4 < 45 and last < ema99_4:
            return True
        return False
    except Exception:
        return False


def is_ultra_strict_pass(ex, sym, entry_price, support_level):
    """V7 Ultra-Strict: 3 شروط لازم كلهم يتحققوا قبل أي ENTRY
    1. توافق 15 دقيقة: السعر فوق EMA50 على 15 دقيقة + RSI فوق 50
    2. دعم حقيقي: الدعم اتجرب مرتين على 4 ساعات
    3. مفيش مقاومة قريبة: مفيش قمة 4 ساعات على بعد 3-5% فوق الدخول
    لو واحد فيهم فشل -> ارفض الصفقة"""
    try:
        # --- 15m ---
        ohlcv15 = ex.fetch_ohlcv(sym, "15m", limit=100)
        closes15 = [c[4] for c in ohlcv15]
        if len(closes15) < 50:
            return False, "15m بيانات ناقصة"
        ema50_15 = calc_ema(closes15, 50)
        rsi15 = calc_rsi(closes15, 14)
        last15 = closes15[-1]
        if last15 < ema50_15:
            return False, f"15m تحت EMA50 ({last15:.4f} < {ema50_15:.4f})"
        if rsi15 is not None and rsi15 < 50:
            return False, f"RSI 15m {rsi15:.1f} تحت 50"

        # --- 4h: دعم متجرب مرتين + مفيش مقاومة قريبة ---
        ohlcv4 = ex.fetch_ohlcv(sym, "4h", limit=100)
        if len(ohlcv4) < 50:
            return False, "4h بيانات ناقصة"
        # دعم متجرب: عد القيعان اللي قريبة من الدعم (في حدود 1.5%)
        touches = 0
        for c in ohlcv4[-60:]:
            low = c[3]
            if abs(low - support_level) / support_level < 0.015:
                touches += 1
        if touches < 2:
            return False, f"الدعم اتجرب {touches} مرة بس - لازم مرتين على 4 ساعات"

        # مقاومة قريبة: أي قمة 4 ساعات على بعد 3-5% فوق الدخول؟
        for c in ohlcv4[-30:]:
            high = c[2]
            dist = (high - entry_price) / entry_price * 100
            if 1.5 < dist < 5.0:
                return False, f"مقاومة قريبة عند {high:.4f} (+{dist:.1f}%) - الهدف هيصطدم فيها"

        return True, "Ultra-Strict OK: 15m + دعم متجرب + مفيش مقاومة"
    except Exception as e:
        return False, f"Ultra-Strict خطأ: {e}"


def is_fake_breakout(ohlcv, breakout_level):
    """كسر وهمي: لو الكسر كان بديل بس وقفلت الشمعة تحت الكسر، يبقى كسر كذب"""
    if len(ohlcv) < 3:
        return True
    # آخر شمعتين لازم يقفلوا فوق الكسر - مش واحدة بس
    c1 = ohlcv[-1][4]
    c2 = ohlcv[-2][4]
    h1 = ohlcv[-1][2]
    # لو الهاي عدى الكسر بس القفلة تحت الكسر -> كسر وهمي بديل
    if h1 > breakout_level and c1 < breakout_level:
        return True
    # لو شمعة واحدة بس قفلت فوق الكسر والتانية تحت -> لسه متأكدش
    if not (c1 > breakout_level and c2 > breakout_level):
        return True
    return False


def is_stop_hunt(ohlcv, support_level):
    """صيد وقوف: ديل طويل تحت الدعم وقفلة فوق الدعم = المنصة نزلت تلم الوقوف ورجعت"""
    if len(ohlcv) < 2:
        return False
    _, o, h, l, c, v = ohlcv[-1]
    # ديل نزل 1.5% تحت الدعم وقفل فوق الدعم
    if l < support_level * 0.985 and c > support_level:
        # وديل طويل: الديل أكبر من الجسم مرتين
        body = abs(c - o)
        lower_wick = min(o, c) - l
        if body > 0 and lower_wick > body * 2:
            return True
    return False


def is_oi_divergence(price_chg, oi_chg):
    """سعر طالع و OI نازل = الناس بتقفل شورت مش بتشتري - صعود كذب"""
    if price_chg is None or oi_chg is None:
        return False
    # سعر +2% و OI -2% -> Divergence
    if price_chg > 1.5 and oi_chg < -1.5:
        return True
    return False


def is_funding_extreme(funding):
    """فاندينج عالي = الكل داخل Long والمنصة هتخليهم يدفعوا - قمة قريبة"""
    if funding is None:
        return False
    # فاندينج فوق 0.05% في 8 ساعات = مزدحم جدا
    if abs(funding) > 0.0005:
        return True
    return False


def is_rejection_candle(ohlcv):
    """شمعة رفض: هامر او ابتلاع صاعد او قفلة فوق الدعم بعد ذيل سفلي"""
    if len(ohlcv) < 2:
        return False
    _, o, h, l, c, v = ohlcv[-1]
    _, prev_o, prev_h, prev_l, prev_c, prev_v = ohlcv[-2]
    body = abs(c - o)
    lower_wick = min(o, c) - l
    upper_wick = h - max(o, c)
    # هامر
    if body > 0 and lower_wick > body * 2 and upper_wick < body * 0.5:
        return True
    # ابتلاع صاعد
    if prev_c < prev_o and c > o and c > prev_o and o < prev_c:
        return True
    # قفلة صاعدة قوية بعد ذيل
    if c > o and lower_wick > body * 1.5:
        return True
    return False


# ---------- Watchlist ----------

def load_watchlist():
    try:
        with open(WATCHLIST_FILE, "r") as f:
            data = json.load(f)
        # امسح المنتهي
        now = datetime.now(timezone.utc)
        fresh = []
        for w in data:
            exp = datetime.fromisoformat(w["expires_at"])
            if now < exp:
                fresh.append(w)
        return fresh
    except Exception:
        return []


def save_watchlist(watchlist):
    with open(WATCHLIST_FILE, "w") as f:
        json.dump(watchlist, f, indent=2)


def load_entered():
    """العملات اللي اتبعت لها ENTRY ولسه فعالة - عشان منبعتش WATCH تاني لنفس العملة"""
    try:
        with open(ENTERED_FILE, "r") as f:
            data = json.load(f)
        now = datetime.now(timezone.utc)
        fresh = []
        for e in data:
            exp = datetime.fromisoformat(e["expires_at"])
            if now < exp:
                fresh.append(e)
        return fresh
    except Exception:
        return []


def save_entered(entered):
    with open(ENTERED_FILE, "w") as f:
        json.dump(entered, f, indent=2)


def format_watch_msg(item, score_detail):
    return (
        f"👀 [EARLY TREND - WATCH] {item['symbol']} | {item['exchange']}\n"
        f"التقييم: {item['score']}/10 | مراقبة فقط - متدخلش\n"
        f"كسر: {fmt_price(item['breakout_price'])} | السعر الحالي: {fmt_price(item['current_price'])}\n"
        f"مستني ترييحة لـ: {fmt_price(item['entry_zone_low'])} - {fmt_price(item['entry_zone_high'])}\n"
        f"الإلغاء: قفلة ساعة تحت {fmt_price(item['invalidation'])}\n"
        f"التفاصيل: {score_detail}\n"
        f"الصلاحية: 4 ساعات"
    )


def format_entry_msg(item, score_detail):
    return (
        f"🟢 [EARLY TREND - ENTRY] {item['symbol']} | {item['exchange']}\n"
        f"التقييم: {item['score']}/10 | استراتيجية: Early Trend\n"
        f"دخول: {fmt_price(item['entry_price'])}\n"
        f"وقف: قفلة ساعة تحت {fmt_price(item['stop'])}\n"
        f"هدف 1: {fmt_price(item['tp1'])} | هدف 2: {fmt_price(item['tp2'])} | هدف 3: {fmt_price(item['tp3'])}\n"
        f"التفاصيل: {score_detail}\n"
        f"إدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول"
    )


def analyze_watch(symbol, exchange, ohlcv_1h, ticker, funding, oi_change):
    """
    مرحلة WATCH - هل العملة كسرت وبدأت ترند؟
    ترجع dict او None
    """
    if len(ohlcv_1h) < 60:
        return None
    if not is_valid_symbol(symbol, exchange):
        return None
    closes = [c[4] for c in ohlcv_1h]
    volumes = [c[5] for c in ohlcv_1h]
    current = closes[-1]
    # الكسر: قفلة اعلى من كل قفلات الـ 24 ساعة اللي قبلها (من غير الشمعة الحالية)
    # مش اعلى من الهاي بتاع الشمعة نفسها، لان الهاي دايما فوق القفلة
    prev_closes_24h = closes[-25:-1] if len(closes) >= 25 else closes[:-1]
    high_24h = max(prev_closes_24h) if prev_closes_24h else current
    low_24h = min([c[3] for c in ohlcv_1h[-24:]])

    # استبعاد: طارت كتير اوي -> متأخرين
    change_24h = (current - closes[-24]) / closes[-24] * 100 if closes[-24] != 0 else 0
    if change_24h > MAX_PUMP_24H:
        return None
    if funding is not None and funding > MAX_FUNDING:
        return None

    ema50 = calc_ema(closes, 50)
    ema200 = calc_ema(closes, 200) if len(closes) >= 200 else calc_ema(closes, 50)
    rsi_1h = calc_rsi(closes, 14)
    # 4H تقريبي من 1H: كل 4 شموع
    closes_4h = closes[::4]
    rsi_4h = calc_rsi(closes_4h, 14) if len(closes_4h) > 15 else 55

    avg_vol = sum(volumes[-20:-1]) / max(1, len(volumes[-20:-1]))
    last_vol = volumes[-1]
    vol_spike = last_vol / avg_vol if avg_vol > 0 else 0

    score = 0
    details = []

    # 1. كسر قمة 24 ساعة +2
    if current >= high_24h * 0.999:
        score += 2
        details.append("كسر قمة 24H +2")
    # 2. فوق EMA50 +1
    if ema50 and current > ema50:
        score += 1
        details.append("فوق EMA50 +1")
    # 3. فوق EMA200 +1
    if ema200 and current > ema200:
        score += 1
        details.append("فوق EMA200 +1")
    # 4. فوليوم ضعف المتوسط +2
    if vol_spike >= MIN_VOLUME_SPIKE:
        score += 2
        details.append(f"فوليوم x{vol_spike:.1f} +2")
    # 5. RSI ساعة 50-75 +1 (لو فوق 75 يبقى متأخر ومشطوط، استبعد)
    if rsi_1h and 50 <= rsi_1h <= 75:
        score += 1
        details.append(f"RSI 1H {rsi_1h:.1f} +1")
    # 6. RSI اربع ساعات 45-70 +1
    if rsi_4h and 45 <= rsi_4h <= 70:
        score += 1
        details.append(f"RSI 4H {rsi_4h:.1f} +1")
    # 7. OI طالع +1
    if oi_change and oi_change > 5:
        score += 1
        details.append(f"OI +{oi_change:.1f}% +1")
    # 8. فاندينج موجب خفيف +1
    if funding is not None and 0 <= funding <= MAX_FUNDING:
        score += 1
        details.append(f"Funding {funding:.5f} +1")

    if score < WATCH_MIN_SCORE:
        return None

    # منطقة الدخول المتوقعة: الترييحة لـ الكسر او EMA25
    ema25 = calc_ema(closes, 25)
    support = low_24h  # الكسر الاصلي
    # لو EMA25 اقرب، استخدمه كدعم
    if ema25 and ema25 > support:
        support = ema25
    entry_low = support * 0.99
    entry_high = support * 1.02
    invalidation = support * 0.97

    now = datetime.now(timezone.utc)
    return {
        "symbol": symbol,
        "exchange": exchange,
        "score": score,
        "breakout_price": float(current),
        "current_price": float(current),
        "high": float(current),
        "entry_zone_low": float(entry_low),
        "entry_zone_high": float(entry_high),
        "invalidation": float(invalidation),
        "support": float(support),
        "created_at": now.isoformat(),
        "expires_at": (now + timedelta(hours=WATCH_EXPIRY_HOURS)).isoformat(),
        "details": ", ".join(details),
    }


def analyze_entry(watch, ohlcv_1h, ticker, funding):
    """
    مرحلة ENTRY - هل الترييحة حصلت والتأكيد اكتمل؟
    ترجع dict دخول او None
    """
    if len(ohlcv_1h) < 30:
        return None
    closes = [c[4] for c in ohlcv_1h]
    volumes = [c[5] for c in ohlcv_1h]
    current = closes[-1]
    high = watch["high"]
    support = watch["support"]

    # لو كسر الإلغاء -> الغي المراقبة
    if current < watch["invalidation"]:
        return {"cancel": True}

    # FIX LIT: منطقة WATCH نفسها 1-3% تحت الكسر (2.5193-2.5702 من 2.5967 = 1.02% لـ 2.98%)
    # ENTRY القديم كان بيطلب ترييحة >=3% على قفلة ساعة، يعني لازم قفلة <= 2.5188
    # يعني حتى لو السعر لمس قاع المنطقة 2.5193 وارتد، كان بيرجع None ويفضل 'لسه بدري'
    # وده اللي حصل في LIT: الترييحة حصلت فعلا، بس على قفلة ساعة مقفولة مكانتش >=3%
    # الحل: لو السعر الحالي جوه منطقة WATCH نفسها، نعتبرها ترييحة صالحة +2
    # ولو الترييحة 1.5-3% نقبلها +1، مش نرفضها
    pullback_pct = (high - current) / high * 100 if high > 0 else 0
    # منطقة WATCH المحفوظة في watch
    _zone_low = watch.get("entry_zone_low", 0)
    _zone_high = watch.get("entry_zone_high", 0)
    _in_zone = _zone_low and _zone_high and _zone_low <= current <= _zone_high
    if pullback_pct < 1.5 and not _in_zone:
        return None

    score = 0
    details = []

    # 1. ترييحة 5-12% +2، أو جوه منطقة WATCH +2، أو ترييحة 1.5-5% +1
    if 5 <= pullback_pct <= 12:
        score += 2
        details.append(f"ترييحة {pullback_pct:.1f}% +2")
    elif _in_zone:
        score += 2
        details.append(f"ترييحة جوه منطقة WATCH {current:.4f} في [{_zone_low:.4f}-{_zone_high:.4f}] +2")
    elif 1.5 <= pullback_pct < 5:
        score += 1
        details.append(f"ترييحة صغيرة {pullback_pct:.1f}% +1")

    # 2. قريب من الدعم +2 (الترييحة مش لازم تلمس الدعم بالمللي)
    dist_support = abs(current - support) / support * 100 if support else 100
    if dist_support <= 3:
        score += 2
        details.append(f"عند الدعم {fmt_price(support)} +2")
    elif dist_support <= 6:
        score += 1
        details.append(f"قريب من الدعم {dist_support:.1f}% +1")

    # 3. شمعة رفض +2
    if is_rejection_candle(ohlcv_1h):
        score += 2
        details.append("شمعة رفض +2")

    # 4. RSI برد 45-65 +1
    rsi_1h = calc_rsi(closes, 14)
    if rsi_1h and 45 <= rsi_1h <= 65:
        score += 1
        details.append(f"RSI برد {rsi_1h:.1f} +1")
    elif rsi_1h and 45 <= rsi_1h < 50:
        score += 0  # لسه مقبول بس مش +

    # 5. فوليوم الترييحة قليل +1
    avg_vol = sum(volumes[-20:-1]) / max(1, len(volumes[-20:-1]))
    if volumes[-1] < avg_vol * 1.2:
        score += 1
        details.append("فوليوم هادي في الترييحة +1")

    # 6. لسه فوق EMA50 +1
    ema50 = calc_ema(closes, 50)
    if ema50 and current > ema50:
        score += 1
        details.append("فوق EMA50 +1")

    # 7. فاندينج مش سخن +1
    if funding is not None and funding <= MAX_FUNDING:
        score += 1
        details.append("فاندينج مقبول +1")

    if score < ENTRY_MIN_SCORE:
        return None

    # اهداف Early Trend: على اساس المخاطرة
    stop = watch["invalidation"]
    risk = current - stop
    tp1 = current + risk * 1.5
    tp2 = current + risk * 3
    tp3 = current + risk * 5

    return {
        "symbol": watch["symbol"],
        "exchange": watch["exchange"],
        "score": score,
        "entry_price": float(current),
        "stop": float(stop),
        "tp1": float(tp1),
        "tp2": float(tp2),
        "tp3": float(tp3),
        "details": ", ".join(details),
    }


def get_exchange_instance(name):
    name = name.lower()
    cls = getattr(ccxt, name, None)
    if not cls:
        return None
    # Binance: GitHub في أمريكا -> api.binance.com 451. الحل الصح: متستخدمش CCXT لـ Binance خالص.
    # بنرجع wrapper بيستخدم data-api.binance.vision بـ requests مباشر (من غير 451)
    # الـ wrapper بيعمل نفس واجهة CCXT اللي run_early_trend بيستخدمها: load_markets / fetch_tickers / fetch_ohlcv
    if name == "binance":
        return BinanceVisionExchange()
    ex = cls({"enableRateLimit": True, "timeout": 15000})
    return ex


def run_early_trend(send_func):
    """
    send_func(msg) -> يبعت للتليجرام
    ترجع تقرير تشخيص
    """
    exchanges = ["binance", "binanceus", "okx", "bitget", "gate", "mexc", "kucoin"]  # Binance via vision (direct HTTP, no CCXT). Bybit محظورة من أمريكا زي Binance - شلناها. MEXC و KuCoin بيشتغلوا من GitHub وفيهم ICNT/SPACE
    # --- Bear Market Mode: لو BTC في هبوط، ارفع الفلاتر عشان الصفقات متضربش وقف ---
    bear_mode = False
    bear_reason = ""
    try:
        _tmp = get_exchange_instance("okx")
        if _tmp:
            bear_mode, bear_reason = get_btc_regime(_tmp)
    except Exception:
        bear_mode = False
    # في Bear Mode: WATCH من 6 -> 7، ENTRY من 8 -> 9. الصفقات الضعيفة متتبعتش
    _watch_min = 7 if bear_mode else WATCH_MIN_SCORE
    _entry_min = 9 if bear_mode else ENTRY_MIN_SCORE
    watchlist = load_watchlist()
    entered = load_entered()
    entered_bases = {e["base"].upper() for e in entered}
    existing = {(w["symbol"], w["exchange"]) for w in watchlist}

    new_watches = []
    new_entries = []
    checked = 0
    failed = 0
    seen_bases = set()  # منع تكرار نفس العملة من 3 منصات - SOL مرة واحدة بس
    # طبّق حدود Bear Mode على التشغيلة دي
    import builtins as _b
    _orig_watch = WATCH_MIN_SCORE
    _orig_entry = ENTRY_MIN_SCORE
    globals()["WATCH_MIN_SCORE"] = _watch_min
    globals()["ENTRY_MIN_SCORE"] = _entry_min

    for ex_name in exchanges:
        try:
            ex = get_exchange_instance(ex_name)
            if not ex:
                continue
            ex.load_markets()
            tickers = ex.fetch_tickers()
            candidates = []
            for sym, t in tickers.items():
                if "/USDT" not in sym:
                    continue
                if not is_valid_symbol(sym, ex_name):
                    continue
                base = sym.split("/")[0].split(":")[0].upper()
                if is_stock_token(base, ex_name):
                    continue
                vol = t.get("quoteVolume") or 0
                # V9 Gainers: لو العملة صاعدة أكتر من 7%، اقبل فوليوم 1M مش 5M - عشان العملات الصغيرة في الرابحون
                _chg = t.get("percentage") or 0
                _min_vol = 1_000_000 if (_chg and _chg > 7.0) else MIN_QUOTE_VOLUME
                if vol < _min_vol:
                    continue
                candidates.append((sym, vol))
            candidates.sort(key=lambda x: x[1], reverse=True)
            # V9 Gainers: خد أعلى 150 بالفوليوم + أعلى 30 بالصعود في 24 ساعة حتى لو فوليومها أقل
            # عشان JOE و AI و MMT و COMP اللي في قايمة الرابحون ميتفوتوش
            gainers = []
            for sym2, t2 in tickers.items():
                if "/USDT" not in sym2:
                    continue
                if not is_valid_symbol(sym2, ex_name):
                    continue
                chg = t2.get("percentage") or 0
                if chg and chg > 7.0:  # صاعد أكتر من 7% في 24 ساعة = في الرابحون
                    gainers.append((sym2, t2.get("quoteVolume") or 0, chg))
            gainers.sort(key=lambda x: x[2], reverse=True)
            # ضيف Top 20 Gainers للقايمة حتى لو مش في Top Volume
            seen_syms = {c[0] for c in candidates}
            for g_sym, g_vol, g_chg in gainers[:20]:
                if g_sym not in seen_syms:
                    candidates.append((g_sym, g_vol))
                    seen_syms.add(g_sym)
            candidates = candidates[:UNIVERSE_SIZE + 20]

            for sym, vol in candidates[:MAX_SYMBOLS]:
                _base = sym.split('/')[0].split(':')[0].upper()
                if _base in seen_bases:
                    continue  # SOL اتبعتت من منصة قبل كده، متكررهاش
                seen_bases.add(_base)
                checked += 1
                try:
                    # حاول تجيب فيوتشر، لو مش موجود جيب سبوت
                    fetch_sym = sym
                    if ":USDT" not in sym:
                        # جرب perpetual
                        try:
                            fetch_sym = sym + ":USDT"
                            ohlcv = ex.fetch_ohlcv(fetch_sym, "1h", limit=100)
                        except Exception:
                            ohlcv = ex.fetch_ohlcv(sym, "1h", limit=100)
                            fetch_sym = sym
                    else:
                        ohlcv = ex.fetch_ohlcv(fetch_sym, "1h", limit=100)

                    ticker = tickers.get(sym, {})
                    funding = None
                    try:
                        # funding لو متاح
                        if ex.has.get("fetchFundingRate"):
                            fr = ex.fetch_funding_rate(fetch_sym)
                            funding = fr.get("fundingRate")
                    except Exception:
                        funding = None

                    oi_change = None  # ممكن تضيفه لاحقا من fetch_open_interest

                    key = (sym, ex_name)
                    # لو في المراقبة -> جرب دخول
                    watch_item = next((w for w in watchlist if (w["symbol"], w["exchange"]) == key), None)
                    if watch_item:
                        # V9 Gainers: في Bear Mode مفيش ENTRY، بس اسمح بـ WATCH عشان تشوف العملات الرابحة
                        # قبل كده كنا بنلغي المراقبة خالص، فكنت بتشوف WATCH بس من تشغيلات قديمة
                        if bear_mode:
                            # متدخلش، بس حدّث المراقبة وسيبها - متلغيهاش
                            closes = [c[4] for c in ohlcv]
                            if closes and closes[-1] > watch_item["high"]:
                                watch_item["high"] = float(closes[-1])
                            continue
                        # V6 - فلتر 4 ساعات: لو DOGE تحت EMA99 على 4 ساعات، متدخلش حتى لو على الساعة شكلها حلو
                        # ده اللي كان بيخلي البوت يبعت ENTRY 8/10 و الشارت على 4 ساعات هابط
                        if is_4h_downtrend(ex, fetch_sym):
                            # الغي المراقبة بدل ما نستناها تضرب وقف
                            watchlist = [w for w in watchlist if (w["symbol"], w["exchange"]) != key]
                            continue
                        entry = analyze_entry(watch_item, ohlcv, ticker, funding)
                        if entry and entry.get("cancel"):
                            # الغي المراقبة
                            watchlist = [w for w in watchlist if (w["symbol"], w["exchange"]) != key]
                            continue
                        if entry:
                            # V8 Manipulation: المنصات بتصيد الوقوف وبتعمل كسر وهمي - لازم نتأكد إن الكسر حقيقي
                            # 1. كسر وهمي: لازم قفلتين فوق الكسر مش شمعة واحدة
                            _break = watch_item.get("breakout_price") or watch_item.get("breakout") or _entry_px
                            if is_fake_breakout(ohlcv, float(_break)):
                                watchlist = [w for w in watchlist if (w["symbol"], w["exchange"]) != key]
                                continue
                            # 2. صيد وقوف: ديل تحت الدعم وقفلة فوقه = المنصة لمت الوقوف
                            if is_stop_hunt(ohlcv, float(_support)):
                                watchlist = [w for w in watchlist if (w["symbol"], w["exchange"]) != key]
                                continue
                            # 3. فاندينج مزدحم: الكل داخل Long - قمة قريبة
                            if is_funding_extreme(funding):
                                watchlist = [w for w in watchlist if (w["symbol"], w["exchange"]) != key]
                                continue
                            # V7 Ultra-Strict: لازم 15m + دعم متجرب مرتين + مفيش مقاومة قريبة
                            _entry_px = entry.get("entry_price") or entry.get("current_price") or 0
                            _support = entry.get("support") or entry.get("support_level") or watch_item.get("support") or _entry_px
                            _ok, _reason = is_ultra_strict_pass(ex, fetch_sym, float(_entry_px), float(_support))
                            if not _ok:
                                # ارفض الدخول والغي المراقبة - الصفقة مش آمنة كفاية
                                watchlist = [w for w in watchlist if (w["symbol"], w["exchange"]) != key]
                                continue
                            if len(new_entries) < MAX_ENTRY_PER_RUN:
                                new_entries.append(entry)
                                watchlist = [w for w in watchlist if (w["symbol"], w["exchange"]) != key]
                                # سجل إن العملة دي اتبعت لها ENTRY - عشان الساعة الجاية منبعتش WATCH تاني لنفس العملة
                                _base = sym.split("/")[0].split(":")[0].upper()
                                entered.append({"base": _base, "symbol": sym, "exchange": ex_name, "entry_price": entry.get("entry_price") or entry.get("current_price"), "expires_at": (datetime.now(timezone.utc) + timedelta(hours=4)).isoformat()})
                                entered_bases.add(_base)
                                send_func(format_entry_msg(entry, entry["details"]))
                            else:
                                watchlist = [w for w in watchlist if (w["symbol"], w["exchange"]) != key]
                        # حدث اعلى سعر في المراقبة
                        else:
                            closes = [c[4] for c in ohlcv]
                            if closes and closes[-1] > watch_item["high"]:
                                watch_item["high"] = float(closes[-1])
                        continue

                    # لو العملة دي اتبعت لها ENTRY من أقل من 4 ساعات -> متبعتش WATCH تاني ليها
                    # ده اللي كان بيخلي TRX يتبعت ENTRY الساعة 11 وبعدها WATCH الساعة 12:12 لنفس الصفقة
                    _base2 = sym.split("/")[0].split(":")[0].upper()
                    if _base2 in entered_bases:
                        continue
                    # لو مش في المراقبة -> جرب Watch جديد
                    w = analyze_watch(sym, ex_name, ohlcv, ticker, funding, oi_change)
                    if w:
                        if key not in existing:
                            # أقصى 5 WATCH في التشغيلة الواحدة عشان السبام
                            if len(new_watches) < MAX_WATCH_PER_RUN:
                                watchlist.append(w)
                                new_watches.append(w)
                                send_func(format_watch_msg(w, w["details"]))
                            # لو عدى الحد، متضيفوش خالص عشان Watchlist متكبرش على الفاضي
                except Exception:
                    failed += 1
                    continue
        except Exception:
            failed += 1
            continue

    save_watchlist(watchlist)
    save_entered(entered)
    globals()["WATCH_MIN_SCORE"] = _orig_watch
    globals()["ENTRY_MIN_SCORE"] = _orig_entry
    return {
        "checked": checked,
        "failed": failed,
        "watchlist_total": len(watchlist),
        "new_watches": len(new_watches),
        "new_entries": len(new_entries),
        "bear_mode": bear_mode,
        "bear_reason": bear_reason,
    }
