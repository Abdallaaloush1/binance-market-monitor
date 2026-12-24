import argparse
import json
import os
import shutil
import time


def backup_file(path):
    if not os.path.exists(path):
        return None
    ts = time.strftime('%Y%m%d_%H%M%S')
    bak = f"{path}.bak_{ts}"
    shutil.copy2(path, bak)
    return bak


def atomic_write_json(path, payload):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def clean_tracker(path, max_age_hours=48, keep_latest_per_sym=True, dry_run=False):
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    if not isinstance(data, dict):
        raise ValueError('Invalid tracker JSON root; expected object.')

    now = int(time.time())
    max_age_sec = int(max_age_hours * 3600)

    raw_entries = data.get('entries', [])
    raw_watches = data.get('watches', [])
    raw_vetoes = data.get('vetoes', [])

    removed_entries = {'invalid': 0, 'broken_sl': 0, 'expired': 0, 'duplicate_sym': 0}
    valid_entries = []

    for rec in raw_entries:
        if not isinstance(rec, dict):
            removed_entries['invalid'] += 1
            continue

        sym = str(rec.get('sym', '')).strip().upper()
        entry_px = rec.get('entry')
        stop_px = rec.get('stop')
        status = str(rec.get('status', 'OPEN')).upper()
        ts = int(rec.get('ts') or 0)

        try:
            entry_val = float(entry_px) if entry_px is not None else 0.0
        except (TypeError, ValueError):
            entry_val = 0.0

        try:
            stop_val = float(stop_px) if stop_px is not None else 0.0
        except (TypeError, ValueError):
            stop_val = 0.0

        if not sym or entry_val <= 0:
            removed_entries['invalid'] += 1
            continue

        # Bogus SL: reopen like main v11.2, never delete history
        if status == 'SL':
            try: exit_val = float(rec.get('exit_price') or 0)
            except (TypeError, ValueError): exit_val = 0.0
            if not (0 < stop_val < entry_val) or (exit_val and exit_val > stop_val):
                rec['status'] = 'OPEN'; rec.pop('closed_ts', None); rec.pop('exit_price', None)
                status = 'OPEN'; removed_entries['broken_sl'] += 1
        # Stale OPEN -> EXPIRED (same as bot), not deleted
        if status == 'OPEN' and ts > 0 and (now - ts) > max_age_sec:
            rec['status'] = 'EXPIRED'; rec['closed_ts'] = now
            removed_entries['expired'] += 1

        valid_entries.append(rec)

    if keep_latest_per_sym:
        # Clean ONLY overlapping OPEN records: keep earliest OPEN per sym.
        # Closed TP/SL/EXPIRED history is never collapsed (win-rate basis).
        seen_open = set(); kept = []
        for rec in sorted(valid_entries, key=lambda x: int(x.get('ts') or 0)):
            sym = str(rec.get('sym', '')).strip().upper()
            if str(rec.get('status', 'OPEN')).upper() == 'OPEN':
                if sym in seen_open:
                    removed_entries['duplicate_sym'] += 1; continue
                seen_open.add(sym)
            kept.append(rec)
        cleaned_entries = kept[-80:]
    else:
        cleaned_entries = sorted(valid_entries, key=lambda x: int(x.get('ts') or 0))[-80:]

    seen_w = set()
    cleaned_watches = []
    for w in reversed(raw_watches):
        if not isinstance(w, dict):
            continue
        sym = str(w.get('sym', '')).strip().upper()
        strat = str(w.get('strat', '')).strip()
        ts = int(w.get('ts') or 0)
        if not sym or (ts > 0 and (now - ts) > 6 * 3600):
            continue
        key = (sym, strat)
        if key not in seen_w:
            seen_w.add(key)
            cleaned_watches.append(w)
    cleaned_watches = list(reversed(cleaned_watches))[-80:]

    seen_v = set()
    cleaned_vetoes = []
    for v in raw_vetoes:
        if not isinstance(v, dict):
            continue
        sym = str(v.get('sym', '')).strip().upper()
        rsn = str(v.get('reason', '')).split(' اتلمست ')[0][:40]
        ts = int(v.get('ts') or 0)
        if not sym or (ts > 0 and (now - ts) > 24 * 3600):
            continue
        key = (sym, rsn)
        if key not in seen_v:
            seen_v.add(key)
            cleaned_vetoes.append(v)

    cleaned_payload = dict(data)  # preserve any other keys
    cleaned_payload.update({'entries': cleaned_entries, 'watches': cleaned_watches, 'vetoes': cleaned_vetoes})

    backup_path = None
    if not dry_run:
        backup_path = backup_file(path)
        atomic_write_json(path, cleaned_payload)

    return {
        'backup': backup_path,
        'entries_before': len(raw_entries),
        'entries_after': len(cleaned_entries),
        'removed_entries': removed_entries,
        'watches_before': len(raw_watches),
        'watches_after': len(cleaned_watches),
        'vetoes_before': len(raw_vetoes),
        'vetoes_after': len(cleaned_vetoes),
    }


def main():
    parser = argparse.ArgumentParser(description='Clean signal_tracker.json safely with backup.')
    parser.add_argument('--file', default='signal_tracker.json', help='Path to signal_tracker.json')
    parser.add_argument('--max-age-hours', type=float, default=48.0, help='Max age in hours for OPEN entries')
    parser.add_argument('--keep-all-per-sym', action='store_true', help='Do not collapse duplicate symbols')
    parser.add_argument('--dry-run', action='store_true', help='Preview counts without writing files')
    args = parser.parse_args()

    if not os.path.exists(args.file):
        print(f'[SKIP] {args.file} not found.')
        return

    summary = clean_tracker(
        path=args.file,
        max_age_hours=args.max_age_hours,
        keep_latest_per_sym=not args.keep_all_per_sym,
        dry_run=args.dry_run,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
