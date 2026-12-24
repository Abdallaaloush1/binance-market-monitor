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

        # Remove bogus SL records where stop >= entry on a LONG signal
        if status == 'SL' and (stop_val <= 0 or stop_val >= entry_val):
            removed_entries['broken_sl'] += 1
            continue

        # Expire stale OPEN entries beyond max_age_hours
        if status == 'OPEN' and ts > 0 and (now - ts) > max_age_sec:
            removed_entries['expired'] += 1
            continue

        valid_entries.append(rec)

    if keep_latest_per_sym:
        latest_by_key = {}
        for rec in valid_entries:
            sym = str(rec.get('sym', '')).strip().upper()
            strat = str(rec.get('strat', '')).strip()
            key = sym
            prev = latest_by_key.get(key)
            if not prev:
                latest_by_key[key] = rec
            else:
                prev_ts = int(prev.get('ts') or 0)
                cur_ts = int(rec.get('ts') or 0)
                prev_closed = prev.get('status', 'OPEN') != 'OPEN'
                cur_closed = rec.get('status', 'OPEN') != 'OPEN'
                if (cur_ts > prev_ts) or (cur_ts == prev_ts and cur_closed and not prev_closed):
                    latest_by_key[key] = rec
                elif prev_ts == cur_ts and prev.get('strat') != strat:
                    latest_by_key[f"{sym}:{strat}"] = rec

        removed_entries['duplicate_sym'] = len(valid_entries) - len(latest_by_key)
        cleaned_entries = sorted(latest_by_key.values(), key=lambda x: int(x.get('ts') or 0))[-80:]
    else:
        cleaned_entries = sorted(valid_entries, key=lambda x: int(x.get('ts') or 0))[-80:]

    seen_w = set()
    cleaned_watches = []
    for w in raw_watches:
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
    cleaned_watches = cleaned_watches[-80:]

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

    cleaned_payload = {
        'entries': cleaned_entries,
        'watches': cleaned_watches,
        'vetoes': cleaned_vetoes,
    }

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
