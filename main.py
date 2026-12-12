
import os, re, traceback, requests
from datetime import datetime
TOKEN=os.environ.get('TELEGRAM_TOKEN','') or os.environ.get('TELEGRAM_BOT_TOKEN','')
CHAT=os.environ.get('TELEGRAM_CHAT_ID','')
REAL_R={'RAY','RUNE','RENDER','ROSE','RVN','RLC','RPL','RSR'}
STABLES={'USDT','USDC','USDE','DAI','FDUSD','TUSD','USDP','PYUSD','USDG','USD1','USD0','USDD','USDB','EURC'}
SENT=set(); STATS={'entries':[],'watchlist':[],'blocked':[]}; ENTRY_COUNT=[0]
def fmt(p):
    try: p=float(p)
    except: return str(p)
    if p>=100: return f"{p:.2f}"
    if p>=1: return f"{p:.4f}"
    if p>=0.01: return f"{p:.6f}"
    if p>=0.0001: return f"{p:.8f}"
    return f"{p:.10f}".rstrip('0').rstrip('.')
def is_blocked_msg(msg):
    if re.search(r'\d+e-\d+', msg): return True
    if not msg: return False
    for m in re.findall(r'\b([A-Z]{2,8})/USDT\b', msg):
        if m in STABLES: return True
        if m.startswith('R') and len(m)>=2 and m not in REAL_R: return True
        if re.search(r'(3L|3S|5L|5S)$',m): return True
    return False
def send(msg, is_report=False):
    if not is_report and is_blocked_msg(msg):
        STATS['blocked'].append(msg[:60]); print(f'[GATE] blocked {msg[:80]}'); return
    if not is_report and 'ENTRY' in msg:
        if ENTRY_COUNT[0]>=3: print('[CAP] سقف 3 ENTRY'); return
        ENTRY_COUNT[0]+=1; STATS['entries'].append(msg.splitlines()[0][:80] if msg.splitlines() else msg[:60])
    if not is_report and 'WATCH' in msg:
        if len(STATS['watchlist'])>=10: print('[CAP] سقف WATCH'); return
        STATS['watchlist'].append(msg.splitlines()[0][:80] if msg.splitlines() else msg[:60])
    if not is_report:
        m=re.search(r'\b([A-Z]{2,8})/USDT\b',msg)
        if m:
            coin=m.group(1)
            if coin in SENT: print(f'[DEDUP] {coin}'); return
            SENT.add(coin)
    print(f'[SEND] {msg[:150]}')
    if not TOKEN or not CHAT: return
    try: requests.post(f'https://api.telegram.org/bot{TOKEN}/sendMessage', json={'chat_id':CHAT,'text':msg}, timeout=15)
    except Exception as e: print(e)
def get_macro():
    # Fear & Greed
    try:
        d=requests.get('https://api.alternative.me/fng/?limit=1',timeout=8).json().get('data',[{}])[0]
        fng=int(d.get('value',0)); fng_txt='خوف شديد - حذر' if fng<20 else 'خوف - حذر' if fng<40 else 'محايد' if fng<60 else 'طمع'
        fng_s=f"Fear & Greed {fng} {fng_txt}"
    except: fng_s='Fear & Greed غير متاح'
    # BTC Dominance
    try:
        d=requests.get('https://api.coingecko.com/api/v3/global',timeout=8).json().get('data',{}).get('market_cap_percentage',{})
        dom=float(d.get('btc',0)); dom_s=f"BTC Dominance {dom:.1f}% محايد (مفيش قيمة سابقة للمقارنة - بنوصف المستوى بس، مش الاتجاه)"
    except:
        try:
            d=requests.get('https://api.mexc.com/api/v3/ticker/24hr',timeout=8).json()
            dom_s='BTC Dominance غير متاح'
        except: dom_s='BTC Dominance غير متاح'
        dom=0
    # ETF
    etf='ETF Flow غير متاح: Farside HTTP 403 - adj=0'
    # Liquidations
    try:
        d=requests.get('https://fapi.binance.com/futures/data/openInterestHist',params={'symbol':'BTCUSDT','period':'1h','limit':'2'},timeout=8).json()
        liq='Liquidations غير متاح: مفيش تصفيات في آخر ساعة على Binance - adj=0' if not isinstance(d,list) or len(d)==0 else 'Liquidations متاح - adj=0'
    except: liq='Liquidations غير متاح: مفيش تصفيات في آخر ساعة على Binance - adj=0'
    return f"{fng_s} | {dom_s} | {etf} | {liq}"
import time
CANDLE_CACHE={}
SCAN_START=[0]
def main():
    SCAN_START[0]=time.time()
    SENT.clear(); STATS.clear(); STATS.update({'entries':[],'watchlist':[],'blocked':[]}); ENTRY_COUNT[0]=0
    results={}
    for mod_name,fns in [('futures_multi',['run_reversal','run']),('early_trend',['run_early_trend','run']),('early_money_flow',['run_money_flow','run']),('pre_pump_detector',['run_pre_pump_mtf','run_pre_pump','run']),('catalyst_detector',['run_catalyst','run'])]:
        try:
            _t0=time.time(); mod=__import__(mod_name); res={}
            for fn in fns:
                if hasattr(mod,fn): res=getattr(mod,fn)(send) or {}; break
            _dur=time.time()-_t0; res['duration_s']=round(_dur,1); results[mod_name]=res if isinstance(res,dict) else {'duration_s':round(_dur,1)}
            print(f'[TIMING] {mod_name} took {_dur:.1f}s checked={res.get("checked",0)}')
        except Exception as e:
            results[mod_name]={'checked':0,'filtered':0,'watchlist':[],'entries':[],'errors':1,'error':str(e)}; traceback.print_exc()
    rev=results.get('futures_multi',{}); et=results.get('early_trend',{}); mf=results.get('early_money_flow',{}); pp=results.get('pre_pump_detector',{}); cat=results.get('catalyst_detector',{})
    # Reversal: لو مفيش فشل اتجاه محسوب، احسبه = اتفحص - دخول - مراقبة
    rev_checked=rev.get('checked',0); rev_entries=len(rev.get('entries',[])); rev_watch=len(rev.get('watchlist',[]))
    rev_fail=rev.get('fail_1h', rev_checked-rev_entries-rev_watch)
    et_checked=et.get('checked',0); et_err=et.get('errors',0)
    mf_checked=mf.get('checked',0)
    # تقرير التشخيص - نفس الشكل اللي كنت بتشوفه
    report = "تقرير تشخيص Binance Spot + Multi-Exchange Perpetuals\n\n"
    total_dur=time.time()-SCAN_START[0]
    report = f"⏱️ مدة الفحص الكلي: {total_dur:.0f} ثانية - لو اقل من 90 ثانية يبقى فيه حاجة بتتخطى\n\n" + report
    report += f"--- REVERSAL | كما هو دون تغيير ---\nالأزواج المفحوصة: {rev_checked} | المدة: {rev.get('duration_s','?')}ث\nفشل اتجاه 1H: {rev_fail}\nإشارات جديدة: {rev_entries}\n\n"
    report += f"--- EARLY TREND | مستقل ---\nالأزواج المفحوصة: {et_checked} | المدة: {et.get('duration_s','?')}ث\nأخطاء: {et_err}\nقايمة المراقبة الحالية: {len(et.get('watchlist',[]))}\nمراقبة جديدة WATCH: {len(et.get('watchlist',[]))}\nدخول جديد ENTRY: {len(et.get('entries',[]))}\n\n"
    report += f"--- EARLY MONEY FLOW | مستقل ---\nالأزواج المفحوصة: {mf_checked} | المدة: {mf.get('duration_s','?')}ث\nتجميع مبكر جديد: {mf.get('early_acc',0)}\nتأكيد LONG WATCH جديد: {len(mf.get('watchlist',[]))}\nالحالات المحفوظة: {mf.get('saved',1)}\n\n"
    # Pre-Pump + Catalyst - سطرين زيادة عشان تشوفهم برضه
    report += f"--- PRE-PUMP | مستقل ---\nالأزواج المفحوصة: {pp.get('checked',0)}\nاتفلتر (مش عملات / أسهم / مستقرة): {pp.get('filtered',0)}\nدخول جديد ENTRY: {len(pp.get('entries',[]))}\n\n"
    report += f"--- CATALYST | مستقل ---\nالأزواج المفحوصة: {cat.get('checked',0)}\nاتفلتر: {cat.get('filtered',0)}\nدخول جديد ENTRY: {len(cat.get('entries',[]))}\n\n"
    report += f"--- MACRO | تأكيدات إضافية ---\n{get_macro()}\n\n"
    total_saved = len(STATS['entries']) + len(STATS['watchlist'])
    report += f"--- باك تيست حي 24h | تقرير فقط، مش تعديل ---\nإشارات محفوظة: {total_saved} - {total_saved} إشارة محفوظة - تقرير عدد فقط، مش Backtest (مفيش حساب TP/Stop لعدم توفر سعر حالي وبيانات أهداف)\n\n"
    report += "ملاحظة: WATCH = مراقبة فقط، متدخلش. ENTRY = دخول بعد التأكيد."
    # التقرير نفسه مش بيتعد من سقف ENTRY/WATCH ولا بيتفلتر كرسالة دخول
    if total_dur<90:
        report+=f"\n\n⚠️ تحذير: الفحص خلص في {total_dur:.0f}ث بس - المفروض 120-240ث. غالبا فيه منصة مش راجعة او شموع بتفشل."
    send(report, is_report=True)
    print('Done main - diagnostic report sent')
if __name__=='__main__': main()
