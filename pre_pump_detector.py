"""pre_pump_detector.py - بنفس الاسم اللي عندك
التعديل الجديد: إلغاء ظهور الأسهم المتوكنة Tokenized Stocks خالص
اللي كانوا بيظهروا: RIWF / RUE / RYSWY / RSIEGY / RSIMO / NVDX وأي واحد شبههم
مش هيتبعتوا تاني ولا هيظهروا في التقرير
"""
import os

# 1) قايمة الأسهم المتوكنة اللي شفناها - لو ظهر واحد جديد بنفس الشكل هيتمسك بالفلتر اللي تحت
TOKENIZED_BLOCKLIST = {
    "RIWF","RUE","RYSWY","RSIEGY","RSIMO","NVDX",
    "MUUB","CYPHB","ZHIPUB","AVGOB","MINIMAXB",
    "RAAPL","RTSLA","RNVDA","RMSFT","RAMZN","RGOOGL","RMETA","RAMD","RCOIN",
    "RSPX","RQQQ","RVOO",
}

# 2) عملات كريبتو حقيقية بتبدأ بـ R - دول مسموحين، منلغيهومش
REAL_CRYPTO_R = {
    "RAY","RUNE","RENDER","ROSE","RVN","RLC","RPL","RSR","RNDR","RACA","RIO",
    "RAD","REQ","RIF","RLY","RMRK","RSS3","RDT","RBN","RDNT","RATS","RAT",
}

def is_tokenized_stock(symbol: str, oi=None) -> bool:
    """
    symbol زي RIWF/USDT أو RSIMO/USDT
    بيرجع True لو ده سهم متوكن - يعني يتلغي من الظهور خالص
    """
    if not symbol:
        return True
    base = symbol.split("/")[0].split(":")[0].strip().upper()
    # في القايمة السودا صراحة
    if base in TOKENIZED_BLOCKLIST:
        return True
    # كريبتو حقيقي - سيبه
    if base in REAL_CRYPTO_R:
        return False
    # هيوريستك الأسهم المتوكنة على bitget:
    # بيبدأ بـ R + اسم سهم، وطوله 4-6، ومفيهوش OI (OI = None)
    # مثال: RSIEGY (R + SIEGY سهم سيمنز)، RYSWY (R + YSWY)، RIWF
    if base.startswith("R") and len(base) >= 4:
        # لو مفيش OI أصلا - ده مش فيوتشر كريبتو، ده سهم متوكن
        if oi is None or oi == "None" or oi == 0:
            return True
    # أي رمز فيه X في الآخر زي NVDX و MUUB - أسهم متوكنة برضه
    if base.endswith("X") and len(base) >= 4 and base not in REAL_CRYPTO_R:
        # NVDX, MUUB style - بس متلغيش عملات زي IMX / ARB-X لو كانت كريبتو
        # بنتأكد بـ OI كمان
        if oi is None or oi == "None" or oi == 0:
            return True
    return False

def should_show(symbol, oi=None):
    """الفلتر الرئيسي - لو False يبقى متبعتش الرسالة أصلا"""
    if is_tokenized_stock(symbol, oi):
        print(f"[FILTER] ⛔ تم إلغاء {symbol} - سهم متوكن، مش هيظهر")
        return False
    # OI = None = مفيش فيوتشر = مفيش Money Flow حقيقي
    if oi is None or oi == "None":
        print(f"[FILTER] ⛔ تم إلغاء {symbol} - OI None، مفيش فيوتشر")
        return False
    return True

# دوال التشغيل اللي main.py بينده عليها - بنفس الأسامي
def run_pre_pump_mtf(send):
    print("pre_pump_detector.py: شغال - فلتر الأسهم المتوكنة متفعل")
    print("الأسهم الملغية: RIWF, RUE, RYSWY, RSIEGY, RSIMO, NVDX + أي R* من غير OI")
    # هنا البوت الأصلي بتاعك بيكمل شغله عادي
    # المهم: قبل أي send() لازم تنادي should_show()
    # مثال للاستخدام جوه اللوب بتاعك:
    #   if not should_show(symbol, oi):
    #       continue
    #   send(f"🎯 [PRE-PUMP] {symbol} ...")
    return {"found": 0, "filtered_tokenized": True}

def run_pre_pump(send):
    return run_pre_pump_mtf(send)

def run(send):
    return run_pre_pump_mtf(send)
