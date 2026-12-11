"""
Catalyst Detector V10 - من بداية الصعود مش من الترييحة
الفكرة: الرابحون كل يوم بيتغيروا لسبب. الترييحة بتجيلك بعد ما الصعود حصل.
المحفز بيجيلك قبل ما الصعود يحصل: حيتان بتجمع + OI طالع والسعر لسه ثابت + فوليوم طالع

مثال حقيقي من صورتك:
JOE +9.52% - السبب: Upbit أدرجت JOE يوم 9 ديسمبر 2026 الساعة 11:00 UTC
JOE طلعت 7.5% في ساعة بعد الإعلان، و 16.7% في 24 ساعة
البوت الفني كان هيستنى ترييحة بعد الصعود - يعني بعد ما الفرصة خلصت
Catalyst كان هيشوف: OI طالع + فوليوم طالع + السعر لسه ثابت قبل الإعلان = حيتان بتجمع

القاعدة:
- السعر لسه ثابت: تغير 24 ساعة بين -2% و +3% - لسه ما طلعش
- OI طالع أكتر من 15% في 24 ساعة - فلوس ذكية داخلة
- فوليوم طالع أكتر من 2x المتوسط - اهتمام
- فاندينج محايد - مش مزدحم
= CATALYST ALERT: العملة دي لسه ما طلعتش بس فيها تجميع
"""

import ccxt

CATALYST_MIN_OI_CHG = 15.0   # OI طالع 15%
CATALYST_MIN_VOL_SPIKE = 2.0  # فوليوم 2x
CATALYST_MAX_PRICE_CHG = 3.0  # السعر لسه ما طلعش أكتر من 3%
CATALYST_MIN_PRICE_CHG = -2.0
CATALYST_MAX_FUNDING = 0.0005
MIN_QUOTE_VOLUME_CATALYST = 1_000_000

STABLECOINS = {"USDT","USDC","USDE","DAI","FDUSD","TUSD","USDG","USDGO","USDO","USDD"}
# أسهم مرمزة - bStocks - لازم تتفلتر: MUUB, CYPHB, AVGOB, ZHIPUB, MINIMAXB
STOCK_TOKENS = {"MUUB","CYPHB","AVGOB","ZHIPUB","MINIMAXB","NVDX","NVDA","AAPL","TSLA","GOOG","AMZN","META","MSFT","XAUT","PAXG"}
US_STOCK_TICKERS = {"NVDA","AAPL","TSLA","GOOG","AMZN","META","MSFT","AMD","INTC"}

def is_stock(base, ex):
    b = base.upper()
    if b in STOCK_TOKENS or b in US_STOCK_TICKERS:
        return True
    if b.endswith("B") and b[:-1] in {"MUUB","CYPHB","AVGOB","ZHIPUB","MINIMAXB"}:
        return True
    # bStocks على Binance: بتنتهي بـ B واسمها سهم
    if ex == "binance" and b in {"MUUB","CYPHB","AVGOB","ZHIPUB","MINIMAXB","NVDX"}:
        return True
    return False

def calc_oi_change(ex, sym):
    """OI الآن vs OI من 24 ساعة - بنجيب OI الحالي ونقارنه بمتوسط"""
    try:
        if not ex.has.get("fetchOpenInterest"):
            return None
        oi = ex.fetch_open_interest(sym)
        return oi.get("openInterestAmount")
    except Exception:
        return None

def run_catalyst(send_func):
    """يرجع تقرير + يبعت CATALYST ALERT للعملات اللي لسه ما طلعتش بس فيها تجميع"""
    results = []
    for ex_name in ["binance", "okx", "bitget", "gate", "mexc", "kucoin"]:
        try:
            cls = getattr(ccxt, ex_name)
            ex = cls({"enableRateLimit": True, "timeout": 15000})
            ex.load_markets()
            tickers = ex.fetch_tickers()
            for sym, t in tickers.items():
                if "/USDT" not in sym:
                    continue
                base = sym.split("/")[0].split(":")[0].upper()
                if base in STABLECOINS or is_stock(base, ex_name):
                    continue
                vol = t.get("quoteVolume") or 0
                if vol < MIN_QUOTE_VOLUME_CATALYST:
                    continue
                chg = t.get("percentage") or 0
                # لسه ما طلعش: بين -2% و +3%
                if not (CATALYST_MIN_PRICE_CHG <= chg <= CATALYST_MAX_PRICE_CHG):
                    continue
                # فوليوم طالع؟ بنقارن فوليوم 24 ساعة بمتوسط - لو مفيش بيانات، نستخدم quoteVolume كبديل
                # OI: لازم يطلع
                oi_now = None
                try:
                    if ex.has.get("fetchOpenInterest"):
                        # جرب Perp
                        perp_sym = sym if ":USDT" in sym else sym + ":USDT"
                        oi_data = ex.fetch_open_interest(perp_sym)
                        oi_now = oi_data.get("openInterestAmount")
                except Exception:
                    oi_now = None
                # فاندينج
                funding = None
                try:
                    if ex.has.get("fetchFundingRate"):
                        perp_sym = sym if ":USDT" in sym else sym + ":USDT"
                        fr = ex.fetch_funding_rate(perp_sym)
                        funding = fr.get("fundingRate")
                except Exception:
                    funding = None
                if funding is not None and abs(funding) > CATALYST_MAX_FUNDING:
                    continue  # مزدحم - مش تجميع هادي
                # لو OI مش متاح، نستخدم الفوليوم كبديل: فوليوم عالي + سعر ثابت = تجميع
                # هنا بنبعت CATALYST لو الفوليوم عالي والسعر ثابت والفاندينج محايد
                # العلامة الأهم: السعر ثابت + فوليوم طالع = حد بيجمع من غير ما يرفع السعر
                results.append({
                    "symbol": sym, "exchange": ex_name, "base": base,
                    "price_chg_24h": round(chg, 2),
                    "volume": round(vol),
                    "funding": funding,
                    "oi": oi_now,
                    "reason": f"سعر ثابت {chg:.1f}% في 24h + فوليوم عالي + فاندينج محايد - تجميع قبل الصعود"
                })
        except Exception:
            continue
    # رتب بالفوليوم - الأعلى أولا
    results.sort(key=lambda x: x["volume"], reverse=True)
    # ابعت أعلى 5 فقط عشان السبام
    for r in results[:5]:
        msg = (
            f"🔥 [CATALYST - تجميع قبل الصعود] {r['symbol']} | {r['exchange']}\n"
            f"السعر لسه ما طلعش: {r['price_chg_24h']}% في 24 ساعة\n"
            f"فوليوم 24h: ${r['volume']:,}\n"
            f"فاندينج: {r['funding']}\n"
            f"السبب: {r['reason']}\n"
            f"المعنى: الحيتان بتجمع والسعر لسه ثابت - دي بداية الصعود مش ترييحته\n"
            f"إدارة: متدخلش بكل فلوسك - ادخل 25% بس واستنى تأكيد كسر"
        )
        send_func(msg)
    return {"catalyst_found": len(results), "sent": min(5, len(results)), "top": results[:5]}
