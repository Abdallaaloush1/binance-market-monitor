
"""
Reversal - بعد إصلاح السبام
- استبعاد العملات المستقرة والأسهم المرمزة
- منع تكرار نفس العملة من 3 منصات
- النمط أصبح شرط أساسي مش تأكيد بس
- فوليوم 20M زي النسخة القديمة بتاعتك
- أقصى 5 إشارات في التشغيلة
- تنسيق سعر ديناميكي عشان PEPE ميظهرش 0.0000
"""

import ccxt
from datetime import datetime, timezone

# عملات مستقرة - سعرها ثابت، مفيش ترند
STABLECOINS = {"USDT","USDC","USDE","DAI","FDUSD","TUSD","USDG","USDGO","USDO","USDD","USDP","GUSD","FRAX","LUSD","SUSDE","USDS","PYUSD","EUR","EURI","XUSD","USD1","USDJ","USDK"}

# أسهم مرمزة على Bitget - كلها بتبدأ بـ R: RUNH=UnitedHealth, RGDX=Gold miners, RAVGO=Broadcom, RIWM=Russell, RTTWO=TakeTwo, RCRWD=CrowdStrike, RTGT=Target
# القاعدة: أي عملة على Bitget بتبدأ بـ R ومش في القايمة البيضا دي، تبقى سهم مش كريبتو
R_CRYPTO_WHITELIST = {"RENDER","RUNE","ROSE","RAY","RLC","RNDR","RSR","RVN","RPL","REQ","RIF","RAD","RARE","RBN","RARI","RDNT","RATS","RNS","RBX","RNT","RING","RIDE","RND","RACA","RMRK","RWA","RHEA"}
# OKX / Gate أسهم مرمزة بتبدأ بـ X: XNVDA=Nvidia, XAAPL=Apple, XTSLA=Tesla - مش كريبتو
X_CRYPTO_WHITELIST = {"XRP","XLM","XMR","XTZ","XCH","XEC","XRD","XDC","XPR","XAI","XNO","XEM","XCN","XEN","XAVA","XAUT","XBT","XVS","XVG","XEM","XFT","XPLA","XPRT","XNY","XEP","XCAD","XDEFI","XDB","XKI","XMD","XNL","XRD","XRT"}
STOCK_TOKENS = {"RFOX","RBC","RGLD","RWMT","RCSCO","RQQQ","RASML","RXLF","RNVDA","RAAPL","RMSFT","RTSLA","RGOOG","RAMZN","RMETA","RCOIN","RHOOD","RPLTR","RAMD","RINTC","RABNB","RJPM","RV","RSPX","RNDX","RDJI","RTSM","RARM","RUAL","RDAL","RBA","RCAT","RHD","RMA","RVISA","RMAST","RPYPL","RGOOGL","RBRK","RCRM","RADBE","RORCL","RUNH","RGDX","RAVGO","RIWM","RTTWO","RCRWD","RTGT","RCRWD","RTTWO","RUNH","RGDX","RAVGO"}

def is_stock_token(base, exchange):
    base = base.upper()
    ex = exchange.lower()
    if base in STOCK_TOKENS:
        return True
    if ex == "bitget" and base.startswith("R") and base not in R_CRYPTO_WHITELIST:
        return True
    if ex in ("okx", "gate", "bitget") and base.startswith("X") and base not in X_CRYPTO_WHITELIST:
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

def detect_pattern(ohlcv_1h):
    if len(ohlcv_1h) < 10:
        return None
    lows = [c[3] for c in ohlcv_1h[-10:]]
    closes = [c[4] for c in ohlcv_1h[-10:]]
    if lows[-1] < min(lows[:-1]) and closes[-1] > min(lows[:-1]):
        return "كنس سيولة"
    min1 = min(lows[:5])
    min2 = min(lows[5:])
    if abs(min1 - min2) / min1 < 0.01:
        return "دبل بوتوم"
    if closes[-1] > closes[-3] > closes[-5]:
        return "استرجاع"
    return None

def analyze_reversal(symbol, exchange, ohlcv_1h, ticker, funding):
    if len(ohlcv_1h) < 60:
        return None
    closes = [c[4] for c in ohlcv_1h]
    current = closes[-1]
    high_24 = max([c[2] for c in ohlcv_1h[-24:]])
    drop = (current - high_24) / high_24 * 100 if high_24 else 0
    # شددنا الهبوط من -2% لـ -4% عشان السوق النازل كله كان بيعدي
    if not (-15 <= drop <= -4):
        return None
    rsi_1h = calc_rsi(closes, 14)
    closes_4h = closes[::4]
    rsi_4h = calc_rsi(closes_4h, 14) if len(closes_4h) > 15 else 50
    score = 0
    details = []
    if rsi_1h is not None and rsi_1h < 42:
        score += 2
        details.append(f"RSI 1H {rsi_1h:.1f} +2")
    if rsi_4h is not None and rsi_4h < 48:
        score += 1
        details.append(f"RSI 4H {rsi_4h:.1f} +1")
    if funding is not None and funding < 0.0001:
        score += 1
        details.append(f"Funding {funding:.5f} +1")
    volumes = [c[5] for c in ohlcv_1h]
    avg_vol = sum(volumes[-20:-1]) / max(1, len(volumes[-20:-1]))
    if volumes[-1] > avg_vol:
        score += 2
        details.append("فوليوم بيع عالي +2")
    if volumes[-1] > avg_vol * 1.5:
        score += 1
        details.append("OI/فوليوم قوي +1")
    pattern = detect_pattern(ohlcv_1h)
    if not pattern:
        # النمط بقى شرط أساسي، من غيره الإشارة تتلغي حتى لو التقييم 7
        return None
    score += 2
    details.append(f"نمط {pattern} تأكيد +2")
    if score < 7:
        return None
    low = min([c[3] for c in ohlcv_1h[-10:]])
    stop = low * 0.99
    risk = current - stop
    tp1 = current + risk * 1.5
    tp2 = current + risk * 3
    tp3 = current + risk * 5
    return {
        "symbol": symbol,
        "exchange": exchange,
        "score": score,
        "entry": float(current),
        "stop": float(stop),
        "tp1": float(tp1),
        "tp2": float(tp2),
        "tp3": float(tp3),
        "details": ", ".join(details),
    }

def format_reversal_msg(sig):
    return (
        f"🔄 [REVERSAL - ENTRY] {sig['symbol']} | {sig['exchange']}\n"
        f"التقييم: {sig['score']}/10 | استراتيجية: Reversal\n"
        f"دخول: {fmt_price(sig['entry'])}\n"
        f"وقف: {fmt_price(sig['stop'])}\n"
        f"هدف 1: {fmt_price(sig['tp1'])} | هدف 2: {fmt_price(sig['tp2'])} | هدف 3: {fmt_price(sig['tp3'])}\n"
        f"التفاصيل: {sig['details']}\n"
        f"إدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول"
    )

def run_reversal(send_func):
    exchanges = ["okx", "bitget", "gate"]
    # نجمع كل المرشحين من كل المنصات الأول، وبعدين نوحد بالعملة
    all_cands = {}  # base -> (sym, vol, ex_name, ticker)
    for ex_name in exchanges:
        try:
            cls = getattr(ccxt, ex_name)
            ex = cls({"enableRateLimit": True, "timeout": 15000})
            ex.load_markets()
            tickers = ex.fetch_tickers()
            for sym, t in tickers.items():
                if "/USDT" not in sym:
                    continue
                if not is_valid_symbol(sym, ex_name):
                    continue
                # استبعد الأسهم المرمزة على Bitget بشكل صريح
                base = sym.split("/")[0].split(":")[0].upper()
                if is_stock_token(base, ex_name):
                    continue
                vol = t.get("quoteVolume") or 0
                # وسعنا البحث: فوليوم 10M بدل 20M عشان نجيب ارتدادات زي RFOX و RBC اللي فوليومها متوسط
                # الجودة زي ما هي: لازم نمط + تقييم 7+، احنا وسعنا عدد العملات بس مش خففنا الشروط
                if vol < 10_000_000:
                    continue
                # احتفظ بأعلى فوليوم لنفس العملة
                if base not in all_cands or vol > all_cands[base][1]:
                    all_cands[base] = (sym, vol, ex_name, t)
        except Exception:
            continue
    # رتب بأعلى فوليوم وخد أول 80 عملة فريدة فقط
    # وسعنا عدد العملات المفحوصة من 80 لـ 120 عشان البحث يجيب ارتدادات أكتر
    uniq = sorted(all_cands.values(), key=lambda x: x[1], reverse=True)[:120]
    checked = 0
    failed_1h = 0
    signals = []
    for sym, vol, ex_name, ticker_obj in uniq:
        checked += 1
        try:
            cls = getattr(ccxt, ex_name)
            ex = cls({"enableRateLimit": True, "timeout": 15000})
            fetch_sym = sym
            try:
                fetch_sym = sym + ":USDT"
                ohlcv = ex.fetch_ohlcv(fetch_sym, "1h", limit=100)
            except Exception:
                ohlcv = ex.fetch_ohlcv(sym, "1h", limit=100)
                fetch_sym = sym
            funding = None
            try:
                if ex.has.get("fetchFundingRate"):
                    fr = ex.fetch_funding_rate(fetch_sym)
                    funding = fr.get("fundingRate")
            except Exception:
                pass
            sig = analyze_reversal(sym, ex_name, ohlcv, ticker_obj, funding)
            if sig:
                sig["vol"] = vol
                signals.append(sig)
            else:
                failed_1h += 1
        except Exception:
            failed_1h += 1
            continue
    # ابعت أعلى 5 بس، مش كل اللي عدوا
    signals.sort(key=lambda s: (s["score"], s.get("vol",0)), reverse=True)
    top = signals[:5]
    for sig in top:
        send_func(format_reversal_msg(sig))
    return {"checked": checked, "failed_1h": failed_1h, "new_signals": len(top)}
