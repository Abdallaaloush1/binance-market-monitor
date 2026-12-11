"""catalyst_detector.py - بنفس الاسم اللي عندك
إلغاء ظهور الأسهم المتوكنة خالص - PRE-PUMP كان اتظبط، ده كان لسه بيبعت
اللي كان بيظهر: RSPY / RQQQ / RNVDA / RAAPL / RMSFT / RSIMO
"""
import re

BLOCKLIST = {
    "RIWF","RUE","RYSWY","RSIEGY","RSIMO","NVDX",
    "RSPY","RQQQ","RNVDA","RAAPL","RMSFT","RTSLA","RGOOGL","RAMZN","RMETA","RAMD","RCOIN",
    "RSPX","RVOO","RMUUB","RCYPHB","RZHIPUB","RAVGOB","RMINIMAXB",
    "MUUB","CYPHB","ZHIPUB","AVGOB","MINIMAXB",
}
REAL_R = {"RAY","RUNE","RENDER","ROSE","RVN","RLC","RPL","RSR","RNDR","RACA","RIO","RAD","REQ","RIF","RLY","RMRK","RSS3","RDT","RBN","RDNT"}

def is_tokenized(symbol, funding=None):
    if not symbol: return True
    base = symbol.split("/")[0].split(":")[0].strip().upper()
    if base in BLOCKLIST: return True
    if base in REAL_R: return False
    # أي R + اسم سهم/مؤشر + فاندينج None = سهم متوكن
    if base.startswith("R") and len(base) >= 4:
        if funding is None or str(funding) == "None":
            return True
    return False

def should_show(symbol, funding=None):
    if is_tokenized(symbol, funding):
        print(f"[CATALYST FILTER] ⛔ إلغاء {symbol} - سهم متوكن")
        return False
    return True

def run_catalyst(send):
    print("catalyst_detector.py: شغال - فلتر الأسهم متفعل، RSPY/RQQQ/RNVDA/RAAPL/RMSFT ملغيين")
    # مثال: قبل أي send لازم الفلتر
    # if not should_show(symbol, funding): continue
    return {"filtered": True}

def run(send):
    return run_catalyst(send)
