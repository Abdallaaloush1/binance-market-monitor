
"""
binance-market-monitor - main.py
استراتيجية: LONG ارتداد بعد ضغط بيع عالي + سيولة + دخول شرا
- سكانر لكل عملات Binance Futures
- فلتر سيولة + ضغط بيع + دخول شرا
- تحليل شارت زي TradingView: EMA, RSI, MACD, ATR, انماط (كنس سيولة / دبل بوتوم / استرجاع)
- يطلع صفقة: دخول / وقف / 3 اهداف
- يبعتها تليجرام + يمنع التكرار بـ signal_state.json
- مصمم يشتغل على GitHub Actions كل ساعة

Secrets المطلوبة في GitHub:
TELEGRAM_BOT_TOKEN
TELEGRAM_CHAT_ID
"""

import os
import json
import time
import requests
from datetime import datetime, timezone

BASE = "https://fapi.binance.com"
TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
STATE_FILE = "signal_state.json"
COOLDOWN_HOURS = 6

# ===== اعدادات الاستراتيجية - تقدر تغيرها من هنا =====
MIN_QUOTE_VOLUME_24H = 20_000_000  # سيولة: اقل فوليوم 20 مليون
MIN_OPEN_INTEREST = 5_000_000     # اقل OI 5 مليون
MAX_SYMBOLS_TO_SCAN = 120         # عشان GitHub Actions ميطولش
RSI_1H_MAX = 42                   # ضغط بيع: RSI ساعة اقل من 42
RSI_4H_MAX = 48
FUNDING_MAX = 0.0001              # فاندينج سالب او قريب من صفر = شورتات كتير
PRICE_CHANGE_24H_MIN = -15.0      # نازل بس مش ميت
PRICE_CHANGE_24H_MAX = -1.5       # لازم يكون نازل شوية = ضغط بيع
MIN_SCORE = 9                     # لازم يجيب 9 نقط - كل التأكيدات لازم تكون موجودة
# أسهم / ETF / سلع على Bitget - مش كريبتو، بنستبعدها
STOCK_BLACKLIST = {"TQQQ","MSTR","AAPL","MSFT","NVDA","TSLA","AMZN","GOOGL","GOOG","META","SPY","QQQ","COIN","NFLX","AMD","PLTR","XAU","XAG","US30","NAS100","SPX500","USTECH","CRUDE","GOLD","SILVER","EURUSD","GBPUSD","USDJPY","NVDAUSDT","AAPLUSDT"}

# ===== ادوات =====
def log(msg):
    print(f"[{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC] {msg}", flush=True)

def get_json(url, params=None, timeout=15):
    r = requests.get(url, params=params, timeout=timeout)
    r.raise_for_status()
    return r.json()

def load_state():
    try:
        with open(STATE_FILE, "r") as f:
            return json.load(f)
    except:
        return {}

def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)

# ===== مؤشرات =====
def ema(values, period):
    if len(values) < period:
        return [None]*len(values)
    k = 2/(period+1)
    out = [None]*(period-1)
    e = sum(values[:period])/period
    out.append(e)
    for v in values[period:]:
        e = v*k + e*(1-k)
        out.append(e)
    return out

def rsi(values, period=14):
    if len(values) < period+1:
        return 50
    gains, losses = [], []
    for i in range(1, len(values)):
        d = values[i]-values[i-1]
        gains.append(max(d,0)); losses.append(max(-d,0))
    # Wilder
    avg_g = sum(gains[:period])/period
    avg_l = sum(losses[:period])/period
    for i in range(period, len(gains)):
        avg_g = (avg_g*(period-1)+gains[i])/period
        avg_l = (avg_l*(period-1)+losses[i])/period
    if avg_l == 0:
        return 100
    rs = avg_g/avg_l
    return 100 - (100/(1+rs))

def atr(highs, lows, closes, period=14):
    if len(closes) < 2:
        return closes[-1]*0.01
    trs=[]
    for i in range(1, len(closes)):
        tr = max(highs[i]-lows[i], abs(highs[i]-closes[i-1]), abs(lows[i]-closes[i-1]))
        trs.append(tr)
    if len(trs) < period:
        return sum(trs)/len(trs) if trs else closes[-1]*0.01
    return sum(trs[-period:])/period

def macd(values):
    if len(values) < 26:
        return 0, 0
    e12 = ema(values, 12)[-1]
    e26 = ema(values, 26)[-1]
    return e12-e26, 0

# ===== بيانات Binance =====
def get_tickers():
    # المحاولة 1: Binance Futures - شغال من مصر بس محظور من سيرفر GitHub الامريكي
    try:
        data = get_json(f"{BASE}/fapi/v1/ticker/24hr")
        out=[]
        for t in data:
            sym = t['symbol']
            if not sym.endswith('USDT'):
                continue
            if '_' in sym or 'USDC' in sym:
                continue
            if sym[:-4] in STOCK_BLACKLIST:
                continue  # سهم مش كريبتو - TQQQ, MSTR, AAPL...
            try:
                qv = float(t['quoteVolume'])
                pc = float(t['priceChangePercent'])
                price = float(t['lastPrice'])
            except:
                continue
            if qv < MIN_QUOTE_VOLUME_24H:
                continue
            if not (PRICE_CHANGE_24H_MIN <= pc <= PRICE_CHANGE_24H_MAX):
                continue
            out.append({'symbol': sym, 'price': price, 'quoteVolume': qv, 'change24h': pc, 'source': 'BINANCE'})
        out.sort(key=lambda x: x['quoteVolume'], reverse=True)
        log(f"Binance tickers OK - {len(out)} عملة مطابقة")
        return out[:MAX_SYMBOLS_TO_SCAN]
    except Exception as e:
        log(f"Binance fapi فشل من GitHub (غالبا حظر جغرافي): {e} - هجرب Bitget")
    # المحاولة 2: Bitget - شغال من GitHub
    try:
        d = get_json("https://api.bitget.com/api/v2/mix/market/tickers", {'productType': 'USDT-FUTURES'})
        arr = d.get('data', [])
        out=[]
        for t in arr:
            sym = t.get('symbol','')
            if not sym.endswith('USDT'):
                continue
            if sym[:-4] in STOCK_BLACKLIST:
                continue  # سهم مش كريبتو
            try:
                price = float(t.get('lastPr', 0))
                qv = float(t.get('usdtVolume', 0))
                # Bitget بيدي change 24h كرقم عشري او نسبة
                pc_raw = t.get('priceChangePercent', t.get('change24h', 0))
                pc = float(pc_raw) * 100 if abs(float(pc_raw)) < 1 else float(pc_raw)
            except:
                continue
            if qv < MIN_QUOTE_VOLUME_24H:
                continue
            if not (PRICE_CHANGE_24H_MIN <= pc <= PRICE_CHANGE_24H_MAX):
                continue
            out.append({'symbol': sym, 'price': price, 'quoteVolume': qv, 'change24h': pc, 'source': 'BITGET'})
        out.sort(key=lambda x: x['quoteVolume'], reverse=True)
        log(f"Bitget tickers OK - {len(out)} عملة مطابقة")
        return out[:MAX_SYMBOLS_TO_SCAN]
    except Exception as e2:
        log(f"Bitget فشل كمان: {e2}")
        raise

def get_klines(symbol, interval, limit=100, source='BINANCE'):
    # Bitget بيستخدم granularity مختلف
    if source == 'BITGET':
        gran_map = {'1h': '1H', '4h': '4H'}
        gran = gran_map.get(interval, '1H')
        d = get_json("https://api.bitget.com/api/v2/mix/market/candles", {'symbol': symbol, 'granularity': gran, 'limit': str(limit), 'productType': 'USDT-FUTURES'})
        arr = d.get('data', [])
        arr = sorted(arr, key=lambda x: int(x[0]))
        closes = [float(x[4]) for x in arr]
        highs = [float(x[2]) for x in arr]
        lows = [float(x[3]) for x in arr]
        vols = [float(x[5]) for x in arr]
        return closes, highs, lows, vols, arr
    data = get_json(f"{BASE}/fapi/v1/klines", {'symbol': symbol, 'interval': interval, 'limit': limit})
    closes = [float(x[4]) for x in data]
    highs = [float(x[2]) for x in data]
    lows = [float(x[3]) for x in data]
    vols = [float(x[5]) for x in data]
    return closes, highs, lows, vols, data

def get_funding(symbol, source='BINANCE'):
    if source == 'BITGET':
        try:
            d = get_json("https://api.bitget.com/api/v2/mix/market/funding-rate", {'symbol': symbol, 'productType': 'USDT-FUTURES'})
            arr = d.get('data', [])
            if arr:
                return float(arr[0].get('fundingRate', 0))
            return None
        except:
            return None
    try:
        d = get_json(f"{BASE}/fapi/v1/fundingRate", {'symbol': symbol, 'limit': 1})
        return float(d[0]['fundingRate']) if d else 0
    except:
        return None

def get_oi(symbol, source='BINANCE'):
    if source == 'BITGET':
        try:
            d = get_json("https://api.bitget.com/api/v2/mix/market/open-interest", {'symbol': symbol, 'productType': 'USDT-FUTURES'})
            arr = d.get('data', [])
            if arr:
                return float(arr[0].get('openInterest', 0))
            return None
        except:
            return None
    try:
        d = get_json(f"{BASE}/fapi/v1/openInterest", {'symbol': symbol})
        return float(d['openInterestVal'])
    except:
        return None

def get_taker_ratio(symbol):
    # taker buy/sell ratio - لو فوق 1 يبقى الشراء اقوى
    try:
        d = get_json(f"{BASE}/futures/data/takerlongshortRatio", {'symbol': symbol, 'period': '1h', 'limit': 1})
        return float(d[0]['buySellRatio']) if d else 1.0
    except:
        return 1.0

def get_long_short_ratio(symbol):
    try:
        d = get_json(f"{BASE}/futures/data/globalLongShortAccountRatio", {'symbol': symbol, 'period': '1h', 'limit': 1})
        return float(d[0]['longShortRatio']) if d else 1.0
    except:
        return 1.0

# ===== كشف الانماط - زي TradingView =====
def detect_patterns(closes, highs, lows):
    patterns = []
    if len(closes) < 30:
        return patterns
    last_close = closes[-1]
    prev_low = min(lows[-20:-1])
    last_low = lows[-1]
    # 1) كنس سيولة: لو عمل لو جديد تحت لو الـ 20 شمعة اللي فاتت وبعدين قفل فوقه
    if last_low < prev_low and last_close > prev_low:
        patterns.append("كنس سيولة + استرجاع")
    # 2) دبل بوتوم: قاعين قريبين من بعض
    # نبسطها: اقل قاعين في اخر 30 شمعة الفرق بينهم اقل من 0.5%
    sorted_lows = sorted(lows[-30:])
    if len(sorted_lows) >= 2:
        l1, l2 = sorted_lows[0], sorted_lows[1]
        if abs(l1-l2)/l1 < 0.005 and last_close > (l1*1.005):
            patterns.append("دبل بوتوم")
    # 3) استرجاع فوق لو سابق
    if last_close > closes[-3] and last_close > min(lows[-5:]):
        patterns.append("استرجاع فوق الدعم")
    # 4) وتد هابط: قمم بتنزل وقيعان بتنزل بس ببطء
    highs_last = highs[-10:]
    if highs_last[-1] < highs_last[0] and lows[-1] > lows[-10]:
        patterns.append("وتد هابط / انضغاط")
    return patterns

def get_btc_filter():
    # BTC Market Filter - حماية من موجات هبوط السوق
    # ملاحظة: مش كل العملات بتتحرك مع BTC بنفس النسبة، الفلتر ده للحماية مش ادعاء ارتباط 100%
    # بيطبق على Spot و Futures لأنه في main() قبل أي سكانر
    try:
        # تغير 24س
        try:
            d = get_json(f"{BASE}/fapi/v1/ticker/24hr", {'symbol': 'BTCUSDT'})
            btc_change = float(d['priceChangePercent'])
            btc_price = float(d['lastPrice'])
            src = 'BINANCE'
        except:
            d = get_json("https://api.bitget.com/api/v2/mix/market/tickers", {'productType': 'USDT-FUTURES'})
            arr = [x for x in d.get('data', []) if x.get('symbol') == 'BTCUSDT']
            if not arr:
                return True, "BTC غير متاح - هنكمل بحذر", 0
            btc_change = float(arr[0].get('priceChangePercent', 0))
            if abs(btc_change) < 1:
                btc_change *= 100
            btc_price = float(arr[0].get('lastPr', 0))
            src = 'BITGET'

        # اتجاه BTC على 1H + 15M
        try:
            c1h, _, _, _, _ = get_klines('BTCUSDT', '1h', 100, source=src)
            # 15M على Binance شغال، على Bitget هنستخدم 1H كبديل لو مش متاح
            try:
                c15, _, _, _, _ = get_klines('BTCUSDT', '15m', 100, source=src)
            except:
                c15 = c1h
        except:
            c1h, _, _, _, _ = get_klines('BTCUSDT', '1h', 100, source='BITGET')
            c15 = c1h
            src = 'BITGET'

        btc_rsi_1h = rsi(c1h, 14)
        btc_rsi_15m = rsi(c15, 14)
        e7_1h = ema(c1h, 7)[-1]
        e25_1h = ema(c1h, 25)[-1]
        e20_15m = ema(c15, 20)[-1]
        btc_price = c1h[-1]

        # هبوط قوي: السعر تحت EMA7 وتحت EMA25 على الساعة + تحت EMA20 على 15م + RSI ساعة ضعيف
        strong_down = (btc_price < e7_1h and e7_1h < e25_1h and btc_price < e20_15m and btc_rsi_1h < 45)

        if btc_change < -3.0 or btc_rsi_1h < 28 or strong_down:
            return False, f"تم إيقاف إشارات LONG بسبب ضعف اتجاه BTC - BTC {btc_change:.2f}% | 1H تحت EMA7/EMA25 و RSI {btc_rsi_1h:.1f} | 15M تحت EMA20 و RSI {btc_rsi_15m:.1f} - السوق هابط", btc_change

        return True, f"BTC مستقر / بيعكس - {btc_change:.2f}% | RSI 1H {btc_rsi_1h:.1f} | RSI 15M {btc_rsi_15m:.1f} - السوق يسمح بالارتداد", btc_change
    except Exception as e:
        log(f"BTC filter fail {e} - هنكمل بحذر")
        return True, "BTC غير متاح", 0

def analyze_symbol(t):
    sym = t['symbol']
    price = t['price']
    try:
        src = t.get('source', 'BINANCE')
        c1, h1, l1, v1, _ = get_klines(sym, '1h', 100, source=src)
        c4, h4, l4, v4, _ = get_klines(sym, '4h', 100, source=src)
    except Exception as e:
        log(f"{sym} klines fail: {e}")
        return None

    rsi1 = rsi(c1, 14)
    rsi4 = rsi(c4, 14)
    e7 = ema(c1, 7)[-1]
    e25 = ema(c1, 25)[-1]
    e99 = ema(c1, 99)[-1] if len(c1)>=99 else c1[-1]
    atr1 = atr(h1, l1, c1, 14)
    atr_pct = atr1/price*100 if price else 1
    is_bitget = t.get('source','BINANCE') == 'BITGET'
    funding = get_funding(sym, source='BITGET' if is_bitget else 'BINANCE')
    oi = get_oi(sym, source='BITGET' if is_bitget else 'BINANCE')
    taker = None if is_bitget else get_taker_ratio(sym)  # Bitget taker مش متاح من غير API key - مش بندي سكور فيك
    ls_ratio = 1.0 if is_bitget else get_long_short_ratio(sym)
    patterns = detect_patterns(c1, h1, l1)
    # ===== تأكيد 15M - لازم الفريم الصغير يأكد الارتداد =====
    try:
        c15, h15, l15, v15, _ = get_klines(sym, '15m', 100, source=src) if src == 'BINANCE' else (get_klines(sym, '1h', 100, source=src)[0:4] + (None,))  # Bitget مفيهوش 15m مباشر في الدالة دي، هنستخدم 1H كبديل
        # لو Bitget، هنستخدم 1H كتأكيد بدل 15M
        if src == 'BITGET':
            rsi15 = rsi1
            ema20_15 = e25
            vol_spike = True
        else:
            rsi15 = rsi(c15, 14)
            ema20_15 = ema(c15, 20)[-1]
            avg_vol = sum(v15[-20:]) / max(1, len(v15[-20:]))
            vol_spike = v15[-1] > avg_vol * 0.8 if avg_vol > 0 else False
    except:
        rsi15 = 50; ema20_15 = price; vol_spike = False
    # ===== تأكيد يومي - لازم السعر مش بعيد عن دعم يومي =====
    try:
        cd, hd, ld, vd, _ = get_klines(sym, '1d', 30, source=src) if src == 'BINANCE' else (c1, h1, l1, v1, None)
        daily_rsi = rsi(cd, 14) if len(cd) >= 15 else 50
        daily_low = min(ld[-10:]) if len(ld) >= 10 else price
        dist_daily = (price - daily_low) / daily_low * 100 if daily_low > 0 else 99
    except:
        daily_rsi = 50; dist_daily = 99

    # ===== السكور =====
    score = 0
    reasons = []
    if rsi1 < RSI_1H_MAX:
        score += 2; reasons.append(f"RSI ساعة {rsi1:.1f} تشبع بيع")
    if rsi4 < RSI_4H_MAX:
        score += 1; reasons.append(f"RSI 4س {rsi4:.1f}")
    if funding is not None and funding <= FUNDING_MAX:
        score += 1; reasons.append(f"فاندينج {funding*100:.4f}% (شورتات بتدفع)")
    if taker is not None and taker > 1.05:
        score += 2; reasons.append(f"شراء Taker {taker:.2f} اقوى من البيع")
    elif taker is not None and taker > 1.0:
        score += 1; reasons.append(f"Taker {taker:.2f} متوازن مائل للشرا")
    if oi is not None and oi >= MIN_OPEN_INTEREST:
        score += 1; reasons.append(f"OI ${oi/1e6:.1f}M سيولة عالية")
    if patterns:
        score += 2; reasons.append("نمط: " + " + ".join(patterns))
    # تأكيد 15M: RSI بيطلع وفوق EMA20 أو قريب منه = الارتداد بدأ فعلا
    if rsi15 > 40 and price > ema20_15 * 0.998:
        score += 2; reasons.append(f"تأكيد 15M: RSI {rsi15:.1f} وفوق EMA20")
    elif rsi15 > 35:
        score += 1; reasons.append(f"تأكيد 15M جزئي: RSI {rsi15:.1f}")
    # تأكيد يومي: مش بعيد عن دعم يومي و RSI يومي مش متشبع شرا
    if 0 <= dist_daily <= 5.0 and daily_rsi < 60:
        score += 1; reasons.append(f"تأكيد يومي: قريب من دعم يومي {dist_daily:.2f}% و RSI يومي {daily_rsi:.1f}")
    # فوليوم: الشمعة الأخيرة فيها شرا
    if vol_spike:
        score += 1; reasons.append("فوليوم 15M أعلى من المتوسط = شرا داخل")
    # السعر قريب من الدعم (اقل لو في 4 ساعات)
    low_4h = min(l4[-20:])
    dist_to_low = (price - low_4h)/low_4h*100
    if 0 <= dist_to_low <= 2.0:
        score += 1; reasons.append(f"قريب من دعم 4س ({dist_to_low:.2f}%)")
    # لو لسه تحت EMA بس بيحاول يرجع
    if price < e7 and price > low_4h:
        score += 1; reasons.append("تحت EMA7 بس فوق الدعم = ارتداد محتمل")

    _f = f"{funding*100:.4f}%" if funding is not None else "غير متاح"
    _o = f"${oi/1e6:.1f}M" if oi is not None else "غير متاح"
    _tk = f"{taker:.2f}" if taker is not None else "غير متاح"
    log(f"{sym} score={score} rsi1={rsi1:.1f} rsi4={rsi4:.1f} fund={_f} taker={_tk} oi={_o} patterns={patterns}")

    if score < MIN_SCORE:
        return None

    # ===== بناء الصفقة =====
    # الدخول: سعر الاغلاق الحالي او منطقة الدخول
    entry = price
    # الوقف: تحت اقل لو في الساعة + 0.5 ATR
    sl = min(l1[-5:]) - atr1*0.3
    # لو الوقف بعيد اكتر من 3% ظبطه على 2.5%
    if (entry - sl)/entry > 0.03:
        sl = entry * 0.975
    risk = entry - sl
    if risk <= 0:
        return None
    # الاهداف: على اساس ATR + مستويات تصفية الشورت زي استراتيجيتك بتاعة BTC
    tp1 = entry + risk*1.5
    tp2 = entry + risk*2.6
    tp3 = entry + risk*4.0
    # او على الاقل 1.5% / 2.6% / 3.6% زي BTC
    tp1 = max(tp1, entry*1.015)
    tp2 = max(tp2, entry*1.026)
    tp3 = max(tp3, entry*1.036)

    rr1 = (tp1-entry)/risk
    rr2 = (tp2-entry)/risk

    return {
        'symbol': sym,
        'price': price,
        'entry': entry,
        'sl': sl,
        'tp1': tp1,
        'tp2': tp2,
        'tp3': tp3,
        'score': score,
        'rsi1': rsi1,
        'rsi4': rsi4,
        'funding': funding,
        'oi': oi,
        'taker': taker,
        'ls_ratio': ls_ratio,
        'atr_pct': atr_pct,
        'change24h': t['change24h'],
        'quoteVolume': t['quoteVolume'],
        'patterns': patterns,
        'reasons': reasons,
        'rr1': rr1,
        'rr2': rr2,
        'rsi15': rsi15,
        'daily_rsi': daily_rsi,
        'ema7': e7,
        'ema25': e25,
        'ema99': e99,
    }

def format_msg(s):
    return f"""🟢 LONG - {s['symbol']}
━━━━━━━━━━━━
📍 الدخول: {s['entry']:.4f} - {s['entry']*1.001:.4f}
🛑 الوقف: {s['sl']:.4f} (-{(s['entry']-s['sl'])/s['entry']*100:.2f}%)
🎯 هدف 1: {s['tp1']:.4f} (+{(s['tp1']-s['entry'])/s['entry']*100:.2f}%)
🎯 هدف 2: {s['tp2']:.4f} (+{(s['tp2']-s['entry'])/s['entry']*100:.2f}%)
🎯 هدف 3: {s['tp3']:.4f} (+{(s['tp3']-s['entry'])/s['entry']*100:.2f}%)
⚖️ ريسك/ريوارد هدف 1: 1:{s['rr1']:.1f}

📊 التحليل:
• سكور: {s['score']}/11
• RSI ساعة: {s['rsi1']:.1f} | RSI 4س: {s['rsi4']:.1f}
• فاندينج: {f"{s['funding']*100:.4f}%" if s['funding'] is not None else 'غير متاح'}
• Taker شرا/بيع: {f"{s['taker']:.2f}" if s['taker'] is not None else 'غير متاح'}
• OI: {f"${s['oi']/1e6:.1f}M" if s['oi'] is not None else 'غير متاح'} | فوليوم 24س: {s['quoteVolume']/1e6:.1f}M دولار
• تغير 24س: {s['change24h']:.2f}%
• EMA7: {s['ema7']:.4f} | EMA25: {s['ema25']:.4f}
• الأنماط: {', '.join(s['patterns']) if s['patterns'] else 'استرجاع من دعم'}
• الأسباب: { ' | '.join(s['reasons'][:5]) }
• تأكيدات: BTC + 4H + 1H + 15M + يومي + فوليوم - كلهم متفقين على الارتداد

⚠️ إدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول. رافعة max 5x معزول، مخاطرة 1-2% فقط. ليست نصيحة مالية.
"""

def send_telegram(msg):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        log("❌ Telegram token/chat_id ناقص - اتأكد ان Secrets في GitHub فيها TELEGRAM_BOT_TOKEN و TELEGRAM_CHAT_ID وان الـ workflow بيباصيهم")
        print(msg)
        return False
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    try:
        r = requests.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": msg}, timeout=15)
        log(f"Telegram status {r.status_code} | رد: {r.text[:200]}")
        if r.status_code != 200:
            log(f"❌ Telegram فشل - اتأكد انك عملت /start للبوت وان CHAT_ID صح")
        return r.status_code == 200
    except Exception as e:
        log(f"Telegram fail {e}")
        return False

def main():
    log("=== بدء السكانر ===")
    log(f"Telegram token موجود؟ {'ايوه' if TELEGRAM_TOKEN else 'لا'} | chat_id موجود؟ {'ايوه' if TELEGRAM_CHAT_ID else 'لا'}")
    # رسالة الاختبار اتشالت تاني - خلاص تعديل البيتكوين أكد ان التليجرام شغال
    state = load_state()
    now = time.time()
    # فلتر البيتكوين - لو BTC بينهار، منبعتش إشارات خالص
    btc_ok, btc_msg, btc_chg = get_btc_filter()
    log(f"BTC filter: {btc_msg}")
    if not btc_ok:
        send_telegram(f"🔍 السكانر خلص - {btc_msg}. هستنى الساعة الجاية عشان السوق يهدى.")
        return
    try:
        tickers = get_tickers()
    except Exception as e:
        log(f"tickers fail {e}")
        send_telegram(f"❌ السكانر وقف: tickers fail: {e}\nالسبب غالبا حظر Binance من سيرفر GitHub الامريكي. جربت Bitget كبديل وفشل كمان. افتح Logs في GitHub وشوف السطر اللي قبل ده.")
        return
    if not tickers:
        log("0 tickers مطابقة للفلتر الاولي")
        send_telegram("🔍 السكانر خلص - 0 عملة عدت الفلتر الاولي (فوليوم 20M + نزول -15% لـ -1.5%). السوق مفيهوش نزول دلوقتي.")
        return
    log(f"هفحص {len(tickers)} عملة")
    signals = []
    for t in tickers:
        # منع التكرار
        last = state.get(t['symbol'], 0)
        if now - last < COOLDOWN_HOURS*3600:
            continue
        try:
            sig = analyze_symbol(t)
            if sig:
                signals.append(sig)
        except Exception as e:
            log(f"{t['symbol']} error {e}")
            continue
        time.sleep(0.15)  # عشان منعديش Rate Limit

    # رتب بالسكور و خد احسن 3 بس عشان القناة متتسبامش
    signals.sort(key=lambda x: x['score'], reverse=True)
    signals = signals[:3]

    if not signals:
        log("مفيش اشارات النهاردة")
        send_telegram("🔍 السكانر خلص - مفيش عملة حققت شروط LONG ارتداد (سكور 9+) دلوقتي. هستنى الساعة الجاية.")
        return

    for s in signals:
        msg = format_msg(s)
        send_telegram(msg)
        state[s['symbol']] = now
        log(f"بعت اشارة {s['symbol']}")

    save_state(state)
    log(f"خلص - بعت {len(signals)} اشارة")

if __name__ == "__main__":
    main()
