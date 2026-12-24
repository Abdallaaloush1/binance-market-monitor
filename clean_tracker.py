#!/usr/bin/env python3
# clean_tracker.py - متوافق مع signal_tracker.json بتاع main.py: {"entries":[{sym,strat,entry,ts,status}],...}
# ينضف المفتوح المكرر بس (أول دخول يفضل)، المقفول TP/SL/EXPIRED ما يتمسش
import json, argparse, os, shutil, sys, time
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--file',default='signal_tracker.json'); ap.add_argument('--dry-run',action='store_true'); a=ap.parse_args()
    if not os.path.exists(a.file):
        print(f'clean_tracker: {a.file} مش موجود، تخطي'); return
    with open(a.file,encoding='utf-8') as f: data=json.load(f)
    if not isinstance(data,dict) or not isinstance(data.get('entries'),list):
        print('clean_tracker: شكل الملف مش معروف، ما لمستش حاجة'); return
    entries=data['entries']; now=time.time(); seen=set(); kept=[]; removed=[]
    for r in sorted(entries,key=lambda x:x.get('ts',0)):  # الأقدم الأول
        sym=str(r.get('sym','')).upper(); st=str(r.get('status','OPEN')).upper()
        if st=='OPEN' and sym:
            if now-r.get('ts',now) > 48*3600:
                r=dict(r); r['status']='EXPIRED'; kept.append(r); continue
            if sym in seen:
                removed.append(sym); continue
            seen.add(sym)
        kept.append(r)
    # رجع الترتيب الزمني الأصلي
    kept.sort(key=lambda x:x.get('ts',0))
    print(f"clean_tracker: {len(entries)} -> {len(kept)} | اتشال مفتوح مكرر: {len(removed)} {removed}")
    if a.dry_run or not removed: return
    shutil.copy(a.file,a.file+'.bak'); data['entries']=kept
    tmp=a.file+'.tmp'
    with open(tmp,'w',encoding='utf-8') as f: json.dump(data,f,ensure_ascii=False,indent=2)
    os.replace(tmp,a.file)
if __name__=='__main__': main()
