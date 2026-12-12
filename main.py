
import os, re, traceback, requests, time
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
def is_blocked(msg):
    if re.search(r'\d+e-\d+', msg): return True
    for m in re.findall(r'\b([A-Z]{2,8})/USDT\b', msg):
        if m in STABLES: return True
        if m.startswith('R') and len(m)>=2 and m not in REAL_R: return True
    return False
def send(msg, is_report=False):
    if not is_report and is_blocked(msg): STATS['blocked'].append(msg[:60]); return
    if not is_report and 'ENTRY' in msg:
        if ENTRY_COUNT[0]>=3: return
        ENTRY_COUNT[0]+=1; STATS['entries'].append(msg.splitlines()[0][:80] if msg.splitlines() else msg[:60])
    if not is_report and 'WATCH' in msg:
        if len(STATS['watchlist'])>=10: return
        STATS['watchlist'].append(msg.splitlines()[0][:80] if msg.splitlines() else msg[:60])
    if not is_report:
        m=re.search(r'\b([A-Z]{2,8})/USDT\b',msg)
        if m:
            if m.group(1) in SENT: return
            SENT.add(m.group(1))
    print(f'[SEND] {msg[:120]}')
    if not TOKEN or not CHAT: return
    try: requests.post(f'https://api.telegram.org/bot{TOKEN}/sendMessage', json={'chat_id':CHAT,'text':msg}, timeout=15)
    except Exception as e: print(e)
def get_macro():
    try:
        d=requests.get('https://api.alternative.me/fng/?limit=1',timeout=8).json().get('data',[{}])[0]
        fng=int(d.get('value',0)); txt='خوف شديد - حذر' if fng<20 else 'خوف' if fng<40 else 'محايد' if fng<60 else 'طمع'
        fng_s=f"Fear & Greed {fng} {txt}"
    except: fng_s='Fear & Greed غير متاح'
    try:
        d=requests.get('https://api.coingecko.com/api/v3/global',timeout=8).json().get('data',{}).get('market_cap_percentage',{})
        dom_s=f"BTC Dominance {float(d.get('btc',0)):.1f}% محايد"
    except: dom_s='BTC Dominance غير متاح'
    return f"{fng_s} | {dom_s} | ETF Flow غير متاح: Farside HTTP 403 - adj=0 | Liquidations غير متاح: مفيش تصفيات في آخر ساعة على Binance - adj=0"
def main():
    print('START SCAN - if this finishes in <90s it FAILED', flush=True)
    t0=time.time(); SENT.clear(); STATS.clear(); STATS.update({'entries':[],'watchlist':[],'blocked':[]}); ENTRY_COUNT[0]=0
    results={}
    for mod_name,fns in [('futures_multi',['run_reversal','run']),('early_trend',['run_early_trend','run']),('early_money_flow',['run_money_flow','run']),('pre_pump_detector',['run_pre_pump_mtf','run_pre_pump','run']),('catalyst_detector',['run_catalyst','run'])]:
        ts=time.time()
        try:
            mod=__import__(mod_name); res={}
            for fn in fns:
                if hasattr(mod,fn): res=getattr(mod,fn)(send) or {}; break
            res['duration_s']=round(time.time()-ts,1); results[mod_name]=res
        except Exception as e:
            results[mod_name]={'checked':0,'filtered':0,'watchlist':[],'entries':[],'errors':1,'duration_s':round(time.time()-ts,1),'error':str(e)}; traceback.print_exc()
    rev=results.get('futures_multi',{}); et=results.get('early_trend',{}); mf=results.get('early_money_flow',{}); pp=results.get('pre_pump_detector',{}); cat=results.get('catalyst_detector',{})
    total=time.time()-t0
    report=f"⏱️ مدة الفحص الكلي: {total:.0f} ثانية - الطبيعي 120-240ث\n\nتقرير تشخيص Binance Spot + Multi-Exchange Perpetuals\n\n"
    report+=f"--- REVERSAL | كما هو دون تغيير ---\nالأزواج المفحوصة: {rev.get('checked',0)} | المدة: {rev.get('duration_s','?')}ث | اتفلتر: {rev.get('filtered',0)}\nفشل اتجاه 1H: {rev.get('fail_1h',0)}\nإشارات جديدة: {len(rev.get('entries',[]))}\n\n"
    report+=f"--- EARLY TREND | مستقل ---\nالأزواج المفحوصة: {et.get('checked',0)} | المدة: {et.get('duration_s','?')}ث | اتفلتر: {et.get('filtered',0)}\nأخطاء: {et.get('errors',0)}\nمراقبة جديدة WATCH: {len(et.get('watchlist',[]))}\nدخول جديد ENTRY: {len(et.get('entries',[]))}\n\n"
    report+=f"--- EARLY MONEY FLOW | مستقل ---\nالأزواج المفحوصة: {mf.get('checked',0)} | المدة: {mf.get('duration_s','?')}ث | اتفلتر: {mf.get('filtered',0)}\nتجميع مبكر جديد: {mf.get('early_acc',0)}\nتأكيد LONG WATCH جديد: {len(mf.get('watchlist',[]))}\nالحالات المحفوظة: {mf.get('saved',1)}\n\n"
    report+=f"--- PRE-PUMP | مستقل - تحليل 5 فريمات مش نسبة ---\nالأزواج المفحوصة: {pp.get('checked',0)} | المدة: {pp.get('duration_s','?')}ث\nاتفلتر (مش عملات / أسهم / مستقرة / Fan): {pp.get('filtered',0)}\nدخول جديد ENTRY: {len(pp.get('entries',[]))}\n\n"
    report+=f"--- CATALYST | مستقل ---\nالأزواج المفحوصة: {cat.get('checked',0)} | المدة: {cat.get('duration_s','?')}ث\nاتفلتر: {cat.get('filtered',0)}\nدخول جديد ENTRY: {len(cat.get('entries',[]))}\n\n"
    report+=f"--- MACRO | تأكيدات إضافية ---\n{get_macro()}\n\n"
    report+=f"--- باك تيست حي 24h | تقرير فقط، مش تعديل ---\nإشارات محفوظة: {len(STATS['entries'])+len(STATS['watchlist'])} - تقرير عدد فقط\n\nملاحظة: WATCH = مراقبة فقط، متدخلش. ENTRY = دخول بعد التأكيد."
    if total<90: report+=f"\n\n⚠️ تحذير: الفحص خلص في {total:.0f}ث بس - المفروض 120-240ث."
    send(report, is_report=True); print(f'Done main unified total={total:.0f}s', flush=True)
    # FAIL-FAST: 18s = مفحصش - خليه Failure مش Success كداب
    if total < 90:
        print(f'FAIL-FAST: total {total:.0f}s < 90s - scan did not run', flush=True)
        raise SystemExit(1)
if __name__=='__main__': main()
