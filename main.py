import os, re, traceback, requests, time
import json as _json, os as _os

TOKEN = os.environ.get('TELEGRAM_TOKEN', '') or os.environ.get('TELEGRAM_BOT_TOKEN', '')
CHAT = os.environ.get('TELEGRAM_CHAT_ID', '')
CHANNEL = os.environ.get('TELEGRAM_CHANNEL_ID', '')
CHATS = [c for c in dict.fromkeys([CHAT, CHANNEL]) if c]

REAL_R = {'RAY','RUNE','RENDER','ROSE','RVN','RLC','RPL','RSR','REI','RON','RNDR','REQ','REEF','RAD','RARE','RBN','RBTC','RIO','RIF','RLM','RPK','RST','RMRK','RACA','RAIN','RATS','REGEN','REVO','RUSH'}
STABLES = {'USDT','USDC','USDE','DAI','FDUSD','TUSD','USDP','PYUSD','USDG','USDF','USD1','USD0','USDD','USDB','EURC'}
FAN = {'PORTO','CITY','JUV','BAR','ATM','ACM','PSG','LAZIO','SANTOS','ALPINE','GAL','CHZ'}
FIAT = {'BRL','TRY','EUR','GBP','JPY','AUD','CAD','CHF','INR','IDR','NGN','ARS','MXN','ZAR','PLN','UAH','RUB','KRW','VND','PHP','THB','MYR','SGD','HKD','TWD','PKR','BDT','KES','GHS','COP','PEN','CLP','EGP','AED','SAR','QAR','KWD'}
STOCKS = {'IBM','SPCX','OPENAI','ANTHROPIC','NVDA','GOOGL','GOOG','AAPL','MSFT','AMZN','META','TSLA','AMD','QQQ','SPY','SNDK','MSTR','COIN','HOOD'}

SENT = set()
VETO_SEEN = set()
STATS = {'entries': [], 'watchlist': [], 'blocked': [], 'vetoed': [], 'last_reason': ''}
ENTRY_COUNT = [0]
ENTRY_RECORDS = []
VETOED_SYMS = set()

def _deliver_telegram(msg, to_channel=False):
    # الافتراضي خاص بس (تقرير/تتبع). القناة للدخول والهدف والوقف
    _targets = CHATS if to_channel else ([CHAT] if CHAT else [])
    if not TOKEN or not _targets:
        print('[TG-SKIP] missing TOKEN/CHAT', flush=True)
        return False
    _any_ok = False
    for _chat in _targets:
        if _deliver_one(msg, _chat): _any_ok = True
    return _any_ok

def _deliver_one(msg, _chat):
    for _try in range(3):
        try:
            r = requests.post(
                f'https://api.telegram.org/bot{TOKEN}/sendMessage',
                json={'chat_id': _chat, 'text': msg[:4000]},
                timeout=12,
            )
            if r.status_code == 200:
                return True
            print(f'[TG-ERR] {r.status_code} {r.text[:160]} try={_try+1}', flush=True)
            if r.status_code == 429:
                try: _wait = int(r.json().get('parameters', {}).get('retry_after', 3))
                except Exception: _wait = 3
                time.sleep(min(_wait, 20) + 1); continue
            if r.status_code >= 500:
                time.sleep(2); continue
            return False
        except Exception as e:
            print(f'[TG-EXC] {e} try={_try+1}', flush=True)
            time.sleep(2)
    return False

def _extract_entry_sym(msg):
    m = re.search(r'\b([A-Z0-9]{1,10})/USDT\b', msg or '')
    return m.group(1) if m else 'UNKNOWN'

def _extract_entry_strat(msg):
    first = (msg or '').splitlines()[0] if msg else ''
    m = re.search(r'\[(.*?)\]', first)
    return m.group(1).strip() if m else 'ENTRY'

def _extract_entry_score(msg):
    m = re.search(r'التقييم:\s*([0-9]+(?:\.[0-9]+)?)\s*/\s*10', msg or '')
    try:
        return float(m.group(1)) if m else 0.0
    except Exception:
        return 0.0

STATE = {}
try:
    if _os.path.exists('sent_state.json'):
        STATE = _json.load(open('sent_state.json'))
except Exception:
    STATE = {}

def _atomic_json_dump(path, payload):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        _json.dump(payload, f, ensure_ascii=False, indent=2)
    _os.replace(tmp, path)

def save_state():
    try:
        _atomic_json_dump('sent_state.json', STATE)
    except Exception as e:
        print('[STATE]', e, flush=True)

def fmt(p):
    try:
        p = float(p)
    except Exception:
        return str(p)
    if p >= 100: return f"{p:.2f}"
    if p >= 1: return f"{p:.4f}"
    if p >= 0.01: return f"{p:.6f}"
    if p >= 0.0001: return f"{p:.8f}"
    return f"{p:.10f}".rstrip('0').rstrip('.')

TOKENIZED_R = {'RSPY','RQQQ','RNVDA','RAAPL','RMSFT','RSIMO','RGOOGL','RGOOG','RAMZN','RMETA','RTSLA','RAMD','RCOIN','RHOOD','RMSTR','RNB','RPLTR','RNFLX','RABNB','RSNDK','RBE','RTSM','RAVGO'}

def is_bad(b):
    b = b.upper().strip()
    if (b.startswith('BTC') or b.startswith('ETH')) and b not in {'BTC', 'ETH'}: return True
    if b in STABLES or b.startswith('USD') or b.startswith('EUR'): return True
    if b in FIAT: return True
    if '(' in b or 'XAU' in b or 'XAG' in b or b in {'GOLD','SILVER','OIL','WTI','BRENT','FOXSY'}: return True
    if b.endswith('ON') and len(b) >= 4 and b not in {'ICON','AEON','TRON','NEON','MOON','SOON'}: return True
    if b in FAN: return True
    if b in REAL_R: return False
    if b in TOKENIZED_R: return True
    if b.startswith('R') and len(b) >= 2: return True
    if re.search(r'(3L|3S|5L|5S|2L|2S|4L|4S)$', b): return True
    if b.endswith('UP') or b.endswith('DOWN'): return True
    if 'BULL' in b or 'BEAR' in b: return True
    if b in STOCKS: return True
    for s in STOCKS:
        if b == s + 'X' or b == s + 'ON' or b == 'X' + s: return True
    return False

def rsi(c, p=14):
    g = []; l = []
    for i in range(1, p + 1):
        d = c[-i] - c[-i - 1]
        g.append(max(d, 0))
        l.append(max(-d, 0))
    ag = sum(g) / p; al = sum(l) / p
    return 100.0 if al == 0 else round(100 - (100 / (1 + ag / al)), 1)

def ema(c, p):
    e = c[0]; k = 2 / (p + 1)
    for x in c[1:]:
        e = x * k + e * (1 - k)
    return e

PROOF = {'BTC': None, 'ETH': None, 'ok': False, 'note': 'لسه متحسبش', 'sources': {}}
BTC_RSI15 = [None]
KLINE_SRC = {}

def _median(xs):
    xs = sorted(xs); n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2

def _spot_price(source, base):
    if source == 'okx':
        d = requests.get('https://www.okx.com/api/v5/market/ticker', params={'instId': base + '-USDT'}, timeout=8).json()
        return float(d['data'][0]['last'])
    if source == 'bitget':
        d = requests.get('https://api.bitget.com/api/v2/spot/market/tickers', params={'symbol': base + 'USDT'}, timeout=8).json()
        return float(d['data'][0]['lastPr'])
    if source == 'kucoin':
        d = requests.get('https://api.kucoin.com/api/v1/market/orderbook/level1', params={'symbol': base + '-USDT'}, timeout=8).json()
        return float(d['data']['price'])
    if source == 'bingx':
        d = requests.get('https://open-api.bingx.com/openApi/spot/v2/ticker/price', params={'symbol': base + '-USDT'}, timeout=8).json()
        x = d.get('data'); x = x[0] if isinstance(x, list) else x
        return float(x['price'])
    if source == 'mexc':
        d = requests.get('https://api.mexc.com/api/v3/ticker/price', params={'symbol': base + 'USDT'}, timeout=8).json()
        return float(d['price'])
    raise ValueError(source)

def fetch_proof_prices():
    notes = []; all_ok = True
    for base in ('BTC', 'ETH'):
        got = {}; failed = []
        for src in ('okx', 'bitget', 'kucoin', 'bingx', 'mexc'):
            try:
                p = _spot_price(src, base)
                if p > 0: got[src] = p
            except Exception as e:
                failed.append(src)
                print(f'[PROOF] {src} {base} فشل: {e}', flush=True)
        if len(got) < 3:
            PROOF[base] = None; all_ok = False
            notes.append(f'{base}: {len(got)} مصادر بس - مفيش إجماع')
            continue
        med = _median(list(got.values()))
        good = {k: v for k, v in got.items() if abs(v - med) / med <= 0.01}
        bad = [k for k in got if k not in good]
        PROOF[base] = _median(list(good.values())) if good else med
        PROOF['sources'][base] = got
        _diag = ', '.join(f"{k}:{fmt(v)}" for k, v in got.items())
        print(f"[PROOF-DETAIL] {base} sources=({_diag}) med={fmt(med)} good={list(good.keys())} bad={bad} failed={failed}", flush=True)
        if len(good) < 3: all_ok = False
        notes.append(f"{base} إجماع {len(good)}/{len(got)}" + (f" اتشال: {','.join(bad)}" if bad else '') + (f" مفشل: {','.join(failed)}" if failed else ''))
    PROOF['ok'] = all_ok; PROOF['note'] = ' | '.join(notes)
    print(f"[PROOF] BTC={PROOF['BTC']} ETH={PROOF['ETH']} ok={all_ok} {PROOF['note']}", flush=True)
    return PROOF

def get_tickers():
    uni = {}
    def add(b, pr, vo):
        b = b.upper()
        if b not in uni:
            uni[b] = {'price': pr, 'vol': vo, 'chg': 0.0}
    try:
        d = requests.get('https://api.mexc.com/api/v3/ticker/24hr', timeout=10).json()
        if isinstance(d, list):
            for t in d:
                s = t.get('symbol', '')
                if s.endswith('USDT'):
                    base = s[:-4]
                    add(base, float(t.get('lastPrice') or 0), float(t.get('quoteVolume') or 0))
                    # v11.2 FIX: MEXC priceChangePercent is already a percentage (e.g. 3.5 not 0.035)
                    raw_chg = float(t.get('priceChangePercent') or 0)
                    uni[base]['chg'] = raw_chg * 100.0  # MEXC fraction: 0.004=0.4%, 1.5=150%
    except Exception as e:
        print(f'ticker mexc {e}')
    try:
        d = requests.get('https://api.bitget.com/api/v2/spot/market/tickers', timeout=10).json().get('data', [])
        for t in d:
            s = t.get('symbol', '')
            if s.endswith('USDT'):
                base = s[:-4]
                if base not in uni:
                    add(base, float(t.get('lastPr') or 0), float(t.get('quoteVolume') or 0))
                    try:
                        uni[base]['chg'] = float(t.get('change24h') or 0) * 100.0
                    except Exception:
                        pass
    except Exception as e:
        print(f'ticker bitget {e}')
    _btcv = uni.get('BTC', {}).get('vol', 0); _ethv = uni.get('ETH', {}).get('vol', 0)
    if _btcv > 0:
        for _k, _v in uni.items():
            if _k not in ('BTC', 'ETH') and _v['vol'] > _btcv:
                print(f"[VOL-SUSPECT] {_k} فوليوم {_v['vol']:.0f} اكبر من BTC {_btcv:.0f} على نفس المنصة - تنزيل في الترتيب", flush=True)
                _v['vol'] = _ethv * 0.9 if _ethv else _btcv * 0.5
    print(f'TICKERS unique={len(uni)}', flush=True)
    print('TOP15-FILTERED: ' + ','.join([f'{k}:{v["vol"]:.0f}' for k, v in sorted(uni.items(), key=lambda x: -x[1]['vol']) if not is_bad(k)][:15]), flush=True)
    return uni

_KLINE_CACHE = {}
_OKX_BAR = {'5m': '5m', '15m': '15m', '60m': '1H', '4h': '4H', '1d': '1D'}
_KC_TYPE = {'5m': '5min', '15m': '15min', '60m': '1hour', '4h': '4hour', '1d': '1day'}
_BG_GRAN = {'5m': '5min', '15m': '15min', '60m': '1h', '4h': '4h', '1d': '1day'}

def _kl_okx(sym, interval, fetch):
    base = sym[:-4] if sym.endswith('USDT') else sym
    d = requests.get('https://www.okx.com/api/v5/market/candles', params={'instId': base + '-USDT', 'bar': _OKX_BAR[interval], 'limit': min(fetch + 1, 300)}, timeout=8).json()
    rows = [x for x in (d.get('data') or []) if len(x) >= 9 and str(x[8]) == '1']
    rows.reverse()
    return [[float(x[1]), float(x[2]), float(x[3]), float(x[4]), float(x[5])] for x in rows]

def _kl_kucoin(sym, interval, fetch):
    base = sym[:-4] if sym.endswith('USDT') else sym
    d = requests.get('https://api.kucoin.com/api/v1/market/candles', params={'symbol': base + '-USDT', 'type': _KC_TYPE[interval]}, timeout=8).json()
    rows = (d.get('data') or [])[1:]
    rows = list(reversed(rows))[-fetch:]
    return [[float(x[1]), float(x[3]), float(x[4]), float(x[2]), float(x[5])] for x in rows]

def _kl_bitget(sym, interval, fetch):
    d = requests.get('https://api.bitget.com/api/v2/spot/market/candles', params={'symbol': sym, 'granularity': _BG_GRAN[interval], 'limit': min(fetch + 1, 1000)}, timeout=8).json()
    rows = (d.get('data') or [])[:-1]
    return [[float(x[1]), float(x[2]), float(x[3]), float(x[4]), float(x[5])] for x in rows]

def _kl_mexc(sym, interval, fetch):
    d = requests.get('https://api.mexc.com/api/v3/klines', params={'symbol': sym, 'interval': interval, 'limit': fetch + 1}, timeout=8).json()
    if not isinstance(d, list): return []
    return [[float(x[1]), float(x[2]), float(x[3]), float(x[4]), float(x[5])] for x in d[:-1]]

def get_klines(sym, interval, limit=40, mexc_first=False):
    key = (sym, interval)
    if key in _KLINE_CACHE:
        cs = _KLINE_CACHE[key]
        if cs and (len(cs) >= limit or limit <= 150): return cs[-limit:]
    fetch = max(limit, 150)
    _srcs = (('mexc', _kl_mexc), ('okx', _kl_okx), ('kucoin', _kl_kucoin), ('bitget', _kl_bitget)) if mexc_first else (('okx', _kl_okx), ('kucoin', _kl_kucoin), ('bitget', _kl_bitget), ('mexc', _kl_mexc))
    for name, fn in _srcs:
        try:
            cs = fn(sym, interval, fetch)
            if cs and len(cs) >= 20 and all(c[3] > 0 for c in cs[-5:]):
                KLINE_SRC[name] = KLINE_SRC.get(name, 0) + 1
                _KLINE_CACHE[key] = cs; return cs[-limit:]
        except Exception as e:
            print(f'[KLINES] {name} {sym} {interval} فشل: {e}', flush=True)
    _KLINE_CACHE[key] = []; return []

def ranked(uni, min_vol, limit, start=0):
    good = [(k, v) for k, v in sorted(uni.items(), key=lambda x: -x[1]['vol']) if not is_bad(k)]
    elig = [(k, v) for k, v in good if v['vol'] >= min_vol]
    skipped = (len(uni) - len(good)) + (len(good) - len(elig))
    return elig[start:start + limit], skipped

def btc_note():
    try:
        d = requests.get('https://api.mexc.com/api/v3/ticker/24hr', params={'symbol': 'BTCUSDT'}, timeout=8).json()
        raw = float(d.get('priceChangePercent') or 0)
        chg = raw * 100.0
        return f"BTC {chg:.2f}% (معلومة بس)"
    except Exception:
        return 'BTC غير متاح'

def is_blocked(msg):
    if re.search(r'\d+e-\d+', msg): return True
    for m in re.findall(r'\b([A-Z]{1,10})/USDT\b', msg):
        if m in STABLES or m in FIAT: return True
        if m.endswith('ON') and len(m) >= 4 and m not in {'ICON', 'AEON', 'TRON', 'NEON', 'MOON', 'SOON'}: return True
        if m.startswith('R') and len(m) >= 2 and m not in REAL_R: return True
    return False

BTC_OK = [True]
BTC_STATE = ['غير معروف']
UNI_CHG = {}

def final_chart_filter(base, msg):
    try:
        head = msg.splitlines()[0] if msg else ''
        is_rev = 'REVERSAL' in head
        c15 = get_klines(base + 'USDT', '15m', 60)
        c1 = get_klines(base + 'USDT', '60m', 80)
        c4 = get_klines(base + 'USDT', '4h', 60)
        if len(c1) < 30 or len(c4) < 30 or len(c15) < 30: return None
        price = c1[-1][3]
        cl1 = [c[3] for c in c1]; cl4 = [c[3] for c in c4]; cl15 = [c[3] for c in c15]
        r1 = rsi(cl1); r15 = rsi(cl15)
        hi24 = max(c[1] for c in c1[-24:-3])
        broke = max(c[3] for c in c1[-3:]) > hi24
        touches = sum(1 for c in c1[-24:-3] if c[1] >= hi24 * 0.998)
        if not broke and touches >= 2 and price < hi24 and (hi24 / price - 1) * 100 < 0.8:
            return f'مقاومة قديمة {fmt(hi24)} اتلمست {touches} مرات فوق السعر {(hi24/price-1)*100:.1f}% ولسه متكسرتش بقفلة ساعة'
        if r1 > 73 and not is_rev:
            return f'RSI ساعة {r1} قرب التشبع الشرائي - الشارت بيقول ترييحة جاية'
        e25_15 = ema(cl15, 25)
        if r15 > 76 and price > e25_15 * 1.02 and not is_rev:
            return f'RSI ربع ساعة {r15} والسعر ممتد فوق EMA25 - موجة صعود متأخرة'
        hi15_6 = max(c[1] for c in c15[-6:])
        if hi15_6 > 0 and (hi15_6 - price) / hi15_6 * 100 >= 1.2 and r15 >= 65 and not is_rev:
            return f'رفض من قمة 15د {fmt(hi15_6)} والسعر تراجع {(hi15_6-price)/hi15_6*100:.1f}% مع RSI {r15}'
        down1 = price < ema(cl1, 25) and ema(cl1, 7) < ema(cl1, 25)
        down4 = price < ema(cl4, 25) and ema(cl4, 7) < ema(cl4, 25)
        ll = min(c[2] for c in c1[-6:]) < min(c[2] for c in c1[-12:-6])
        if down1 and down4 and ll and not is_rev:
            return 'اتجاه هابط ساعة و4 ساعات وقيعان اقل - الشارت بيقول هبوط'
        o, h, l, cl = c1[-1][0], c1[-1][1], c1[-1][2], c1[-1][3]
        if h > l and (h - max(o, cl)) / (h - l) > 0.6 and cl < l + (h - l) * 0.5 and not is_rev:
            return 'شمعة رفض ساعة بذيل علوي طويل - البيع رفض السعر ده'
        return None
    except Exception as e:
        print(f'[FINAL-FILTER ERR] {base}: {e}', flush=True)
        return None

TRACKER_FILE = 'signal_tracker.json'
TRACKER = {'entries': [], 'watches': [], 'vetoes': []}

def load_tracker():
    global TRACKER
    try:
        if _os.path.exists(TRACKER_FILE):
            data = _json.load(open(TRACKER_FILE, 'r', encoding='utf-8'))
            if isinstance(data, dict):
                now = time.time()
                TRACKER = {
                    'entries': data.get('entries', []),
                    'watches': data.get('watches', []),
                    'vetoes': [x for x in data.get('vetoes', []) if (now - x.get('ts', 0)) <= 24 * 3600],
                    'shadow': data.get('shadow', []),
                }
    except Exception as e:
        print('[TRACKER-LOAD]', e, flush=True)

def save_tracker():
    try:
        _atomic_json_dump(TRACKER_FILE, TRACKER)
    except Exception as e:
        print('[TRACKER-SAVE]', e, flush=True)

def _dedup_vetoes_24h(now):
    # v11.2 FIX: count unique (sym, short_reason) in the last 24h
    seen = set()
    uniq = []
    for x in TRACKER.get('vetoes', []):
        if (now - x.get('ts', now)) > 24 * 3600:
            continue
        sym = str(x.get('sym', '')).strip().upper()
        rsn = str(x.get('reason', '')).split(' اتلمست ')[0][:40]
        key = (sym, rsn)
        if sym and key not in seen:
            seen.add(key)
            uniq.append(x)
    return uniq

def _parse_entry_fields(msg):
    m_sym = re.search(r'\b([A-Z0-9]{1,10})/USDT\b', msg)
    m_head = re.search(r'\[(.*?)\]', msg.splitlines()[0] if msg else '')
    m_ent = re.search(r'دخول:\s*([0-9.]+)', msg)
    m_sl = re.search(r'تحت\s*([0-9.]+)', msg)
    m_t1 = re.search(r'هدف 1:\s*([0-9.]+)', msg)
    m_t2 = re.search(r'هدف 2:\s*([0-9.]+)', msg)
    m_t3 = re.search(r'هدف 3:\s*([0-9.]+)', msg)
    if not (m_sym and m_ent): return None
    def _f(m):
        try: return float(m.group(1)) if m else None
        except Exception: return None
    return {
        'sym': m_sym.group(1),
        'strat': (m_head.group(1).strip() if m_head else 'ENTRY'),
        'entry': _f(m_ent),
        'stop': _f(m_sl),
        't1': _f(m_t1),
        't2': _f(m_t2),
        't3': _f(m_t3),
        'ts': int(time.time()),
        'status': 'OPEN'
    }

def _has_active_conflict(sym, now_ts=None):
    sym_u = str(sym or '').strip().upper()
    if not sym_u:
        return False
    now_ts = int(now_ts or time.time())
    for x in TRACKER.get('entries', []):
        if str(x.get('sym', '')).strip().upper() != sym_u:
            continue
        st = str(x.get('status', 'OPEN')).upper()
        ts = int(x.get('ts') or 0)
        if st in ('OPEN', 'TP1', 'TP2'):  # شغالة أو ضربت هدف ولسه شغالة = ممنوعة، مفيش صفقات مكررة على نفس العملة
            return True
        if st == 'SL':
            _closed = int(x.get('closed_ts') or 0)
            if _closed and now_ts - _closed < 24 * 3600:  # تهدئة 24 ساعة بعد الوقف، مفيش دخول انتقامي
                return True
            _e = float(x.get('entry') or 0)
            _s = float(x.get('stop') or 0)
            _px = float(x.get('exit_price') or 0)
            if not (0 < _s < _e) or (_px and _px > _s):
                return True
    return False

def record_tracked_signal(kind, msg):
    if kind == 'ENTRY':
        rec = _parse_entry_fields(msg)
        if rec and rec['entry']:
            rec['sym'] = str(rec['sym']).strip().upper()
            if not _has_active_conflict(rec['sym']):
                TRACKER['entries'].append(rec)
                # ما نمسحش سجل لسه شغال (OPEN/TP1/TP2) مهما كبر العدد؛ نقص المقفول القديم بس
                _act = [x for x in TRACKER['entries'] if str(x.get('status', 'OPEN')).upper() in ('OPEN', 'TP1', 'TP2')]
                _closed = [x for x in TRACKER['entries'] if x not in _act]
                TRACKER['entries'] = sorted(_act + _closed[-1000:], key=lambda x: x.get('ts', 0))
                save_tracker()
    elif kind == 'WATCH':
        m_sym = re.search(r'\b([A-Z0-9]{1,10})/USDT\b', msg)
        m_head = re.search(r'\[(.*?)\]', msg.splitlines()[0] if msg else '')
        if m_sym:
            sym = m_sym.group(1); strat = (m_head.group(1).strip() if m_head else 'WATCH')
            if not any(x.get('sym') == sym and x.get('strat') == strat and (time.time() - x.get('ts', 0)) < 6 * 3600 for x in TRACKER['watches']):
                TRACKER['watches'].append({'sym': sym, 'strat': strat, 'ts': int(time.time())})
                TRACKER['watches'] = TRACKER['watches'][-80:]
                save_tracker()


def _fmt_ts(ts):
    try:
        return time.strftime('%Y-%m-%d %I:%M %p', time.gmtime(int(ts) + 2 * 3600)) + ' (مصر)'
    except Exception:
        return 'مش معروف'

def _fmt_duration(start_ts, end_ts):
    try:
        sec = max(0, int(end_ts) - int(start_ts))
    except Exception:
        return 'مش معروف'
    d, sec = divmod(sec, 86400); h, sec = divmod(sec, 3600); m = sec // 60
    parts = []
    if d: parts.append(f'{d} يوم')
    if h: parts.append(f'{h} ساعة')
    if m or not parts: parts.append(f'{m} دقيقة')
    return ' و'.join(parts)

def update_and_summarize_tracker(uni):
    now = int(time.time()); changed = False
    # تنضيف مرة واحدة: سجلات S وRBN القديمة (قبل 25-12-2026) تتشال من التتبع، الجديد بعد كده عادي
    update_shadow(uni)
    _before = len(TRACKER['entries'])
    TRACKER['entries'] = [r for r in TRACKER['entries'] if not (str(r.get('sym', '')).upper() in ('S', 'RBN') and int(r.get('ts') or 0) < 1798203600)]
    if len(TRACKER['entries']) != _before:
        changed = True
        print(f"[PURGE] removed {_before - len(TRACKER['entries'])} old S/RBN records", flush=True)
    open_cnt = 0; tp1_cnt = 0; sl_cnt = 0; exp_cnt = 0; done_cnt = 0
    events = []
    for rec in TRACKER['entries']:
        if int(rec.get('closed_ts') or 0) and int(rec.get('closed_ts') or 0) < int(rec.get('ts') or 0):
            rec['status'] = 'OPEN'; rec.pop('closed_ts', None); rec.pop('exit_price', None); rec.pop('final_tp', None); changed = True
            print(f"[CLOSED-BEFORE-ENTRY-REOPEN] {rec.get('sym')}", flush=True)
        if rec.get('status') == 'SL':
            _e = float(rec.get('entry') or 0); _s = float(rec.get('stop') or 0); _x = float(rec.get('exit_price') or 0)
            if not (0 < _s < _e) or (_x and _x > _s):
                rec['status'] = 'OPEN'; rec.pop('closed_ts', None); rec.pop('exit_price', None); changed = True
                print(f"[SL-INVALID-REOPEN] {rec.get('sym')} entry={_e} stop={_s} exit={_x}", flush=True)
        if rec.get('status') == 'TP3':
            rec['status'] = 'DONE'; rec['final_tp'] = 3; rec['done_reason'] = 'جابت أهدافها كاملة'
            changed = True
        st = rec.get('status', 'OPEN')
        if st in ('OPEN', 'TP1', 'TP2'):
            sym = rec.get('sym'); info = uni.get(sym)
            px = float(info.get('price') or 0) if info else 0.0
            entry_px = float(rec.get('entry') or 0)
            # حسم زمني: نمشي شموع 15د بالترتيب، أول حدث يحصل هو اللي يحسم،
            # وسعر الخروج = سعر الوقف/الهدف نفسه مش سعر لحظة الفحص
            _since = int(rec.get('last_check_ts') or rec.get('ts') or now)
            _n15 = min(672, max(5, (now - _since) // 900 + 2))
            _cs15 = get_klines(str(sym) + 'USDT', '15m', int(_n15), mexc_first=True) if sym else []
            if not px and _cs15: px = _cs15[-1][3]
            rec['last_check_ts'] = now; changed = True
            if entry_px > 0 and (px > 0 or _cs15):
                tps = {1: rec.get('t1'), 2: rec.get('t2'), 3: rec.get('t3')}
                sl = rec.get('stop')
                _entry_ts = int(rec.get('ts') or now)
                _seq = list(_cs15) if _cs15 else [[px, px, px, px, 0]]
                for _i, _c in enumerate(_seq):
                    if rec.get('status') not in ('OPEN', 'TP1', 'TP2'): break
                    _hi, _lo, _op = _c[1], _c[2], _c[0]
                    _cts = now - (len(_seq) - _i) * 900
                    if _cts < _entry_ts: continue  # شمعة قبل الدخول: ممنوع تحسم الصفقة
                    for _guard in range(4):
                        _st = rec.get('status')
                        if _st not in ('OPEN', 'TP1', 'TP2'): break
                        _lvl = 0 if _st == 'OPEN' else int(_st[2:])
                        _next_tp = tps.get(_lvl + 1)
                        _tp_hit = bool(_next_tp and _hi >= _next_tp)
                        if _st == 'OPEN':
                            _adv = sl if (sl and 0 < sl < entry_px and _lo <= sl and (_cts + 900 - _entry_ts) >= 55 * 60) else None
                        else:
                            _adv = entry_px if _lo <= entry_px else None
                        if not _tp_hit and not _adv: break
                        if _tp_hit and _adv:
                            if abs(_op - _adv) <= abs(_op - _next_tp): _tp_hit = False
                            else: _adv = None
                        if _tp_hit:
                            _nl = _lvl + 1
                            rec['status'] = 'DONE' if _nl == 3 else f'TP{_nl}'
                            if _nl == 3:
                                rec['final_tp'] = 3; rec['done_reason'] = 'جابت أهدافها كاملة'
                            rec['closed_ts'] = _cts + 900; rec['exit_price'] = _next_tp
                            rec['close_reason'] = f'TP{_nl} level={_next_tp} hi15={_hi}'
                            changed = True
                            events.append((f'TP{_nl}', sym, rec.get('strat', 'ENTRY'), entry_px, _next_tp, (_next_tp - entry_px) / entry_px * 100.0, dict(rec)))
                        elif _st == 'OPEN':
                            rec['status'] = 'SL'; rec['closed_ts'] = _cts + 900; rec['exit_price'] = sl
                            rec['close_reason'] = f'SL level={sl} lo15={_lo}'
                            changed = True
                            events.append(('SL', sym, rec.get('strat', 'ENTRY'), entry_px, sl, (sl - entry_px) / entry_px * 100.0, dict(rec)))
                        else:
                            rec['status'] = 'DONE'; rec['final_tp'] = _lvl
                            rec['done_reason'] = ('جابت هدف وارتدت للدخول' if _lvl == 1 else 'جابت هدفين وارتدت للدخول')
                            rec['closed_ts'] = _cts + 900; rec['exit_price'] = entry_px; changed = True
                            events.append((f'DONE{_lvl}', sym, rec.get('strat', 'ENTRY'), entry_px, entry_px, 0.0, dict(rec)))
                # السعر الحي: الشمعة الجارية لسه ما قفلتش فمش في الشموع، لو عدى الهدف دلوقتي يتحسب
                for _guard in range(3):
                    _st = rec.get('status')
                    if _st not in ('OPEN', 'TP1', 'TP2') or px <= 0: break
                    _lvl = 0 if _st == 'OPEN' else int(_st[2:])
                    _next_tp = tps.get(_lvl + 1)
                    if not (_next_tp and px >= _next_tp): break
                    _nl = _lvl + 1
                    rec['status'] = 'DONE' if _nl == 3 else f'TP{_nl}'
                    if _nl == 3:
                        rec['final_tp'] = 3; rec['done_reason'] = 'جابت أهدافها كاملة'
                    rec['closed_ts'] = now; rec['exit_price'] = _next_tp
                    rec['close_reason'] = f'TP{_nl} live px={px} level={_next_tp}'
                    changed = True
                    events.append((f'TP{_nl}', sym, rec.get('strat', 'ENTRY'), entry_px, _next_tp, (_next_tp - entry_px) / entry_px * 100.0, dict(rec)))
            # مفيش قفل بالوقت: الصفقة تفضل مفتوحة لحد ما تضرب هدف او وقف مهما طالت
        st = rec.get('status', 'OPEN')
        if st == 'OPEN': open_cnt += 1
        elif st.startswith('TP'): tp1_cnt += 1
        elif st == 'DONE': tp1_cnt += 1; done_cnt += 1
        elif st == 'SL': sl_cnt += 1
        elif st == 'EXPIRED': exp_cnt += 1
    if changed:
        save_tracker()
    for ev_st, sym, strat, entry_px, px, pnl_pct, _rec in events:
        _t1 = _rec.get('t1'); _t2 = _rec.get('t2'); _t3 = _rec.get('t3'); _sl = _rec.get('stop')
        _hit = int(ev_st[2:]) if ev_st.startswith('TP') else (int(ev_st[4:]) if ev_st.startswith('DONE') else 0)
        _targets = '\n'.join([f"{'✅' if i <= _hit else '⬜'} هدف {i}: {fmt(v)}" for i, v in ((1, _t1), (2, _t2), (3, _t3)) if v])
        _times = (f"وقت الدخول: {_fmt_ts(_rec.get('ts'))}\n"
                  f"وقت الحسم: {_fmt_ts(_rec.get('closed_ts') or now)}\n"
                  f"قعدت شغالة: {_fmt_duration(_rec.get('ts'), _rec.get('closed_ts') or now)}")
        if ev_st.startswith('TP'):
            msg = (
                f"✅ [صفقة نجحت - {ev_st}] {sym}/USDT\n"
                f"الاستراتيجية: {strat}\n"
                f"دخول: {fmt(entry_px)}\n"
                f"وقف: قفلة ساعة تحت {fmt(_sl)}\n"
                f"{_targets}\n"
                f"سعر الوصول: {fmt(px)} | الربح: +{pnl_pct:.2f}%\n"
                f"{_times}\n"
                f"الحالة: ضربت {ev_st} — التزم بإدارة الأرباح ونقل الوقف"
            )
        elif ev_st == 'SL':
            msg = (
                f"🛑 [صفقة ضربت وقف - SL] {sym}/USDT\n"
                f"الاستراتيجية: {strat}\n"
                f"دخول: {fmt(entry_px)}\n"
                f"وقف: قفلة ساعة تحت {fmt(_sl)}\n"
                f"{_targets}\n"
                f"سعر الخروج: {fmt(px)} | الخسارة: {pnl_pct:.2f}%\n"
                f"{_times}\n"
                f"الحالة: خرجت على الوقف — راجع حد الخسارة اليومي"
            )
        elif ev_st.startswith('DONE'):
            _lvl_txt = 'هدف وارتداد للدخول' if ev_st == 'DONE1' else 'هدفين وارتداد للدخول'
            _done_txt = 'جابت هدف' if ev_st == 'DONE1' else 'جابت هدفين'
            msg = (
                f"🏁 [صفقة اتقفلت - {_lvl_txt}] {sym}/USDT\n"
                f"الاستراتيجية: {strat}\n"
                f"دخول: {fmt(entry_px)}\n"
                f"{_targets}\n"
                f"{_times}\n"
                f"الحالة: {_done_txt} والسعر رجع للدخول (الوقف كان اتنقل للدخول)، الصفقة ناجحة ومنتهية وخرجت من المراقبة"
            )
        else:
            msg = (
                f"⌛ [صفقة منتهية - 48h] {sym}/USDT\n"
                f"الاستراتيجية: {strat}\n"
                f"دخول: {fmt(entry_px)}\n"
                f"{_times}\n"
                f"الحالة: انتهت صلاحية التتبع بعد 48 ساعة"
            )
        _deliver_telegram(msg, to_channel=(ev_st.startswith('TP') or ev_st == 'SL' or ev_st.startswith('DONE')))
        time.sleep(0.5)
    recent_w = [x.get('sym') for x in TRACKER['watches'] if (now - x.get('ts', now)) <= 6 * 3600]
    uniq_w = []
    for s in recent_w:
        if s and s not in uniq_w: uniq_w.append(s)
    closed = tp1_cnt + sl_cnt
    win_rate = f"{(tp1_cnt / closed) * 100:.0f}%" if closed > 0 else "—"
    veto_cnt = len(_dedup_vetoes_24h(now))
    return (
        f"ENTRY محفوظة: {len(TRACKER['entries'])} (مفتوح {open_cnt} | أهداف {tp1_cnt} | وقف {sl_cnt} | مقفولة {done_cnt} | منتهي {exp_cnt} | نسبة نجاح {win_rate}) | "
        f"WATCH آخر 6س: {', '.join(uniq_w[:8]) if uniq_w else 'لا يوجد'} | ملغاة 24س (فريدة): {veto_cnt}"
    )

def send_tracking_message(uni):
    now = int(time.time())
    # v11.2: all records shown, same basis as report line; duplicates marked, never hidden
    groups = {'OPEN': [], 'TP': [], 'SL': [], 'DONE': [], 'EXPIRED': [], 'OTHER': []}
    _stats = {}
    sym_count = {}
    open_count = {}
    for rec in TRACKER['entries']:
        sym_count[rec.get('sym', '?')] = sym_count.get(rec.get('sym', '?'), 0) + 1
        if rec.get('status', 'OPEN') == 'OPEN':
            open_count[rec.get('sym', '?')] = open_count.get(rec.get('sym', '?'), 0) + 1
    for rec in TRACKER['entries']:
        sym = rec.get('sym', '?'); st = rec.get('status', 'OPEN')
        entry = float(rec.get('entry') or 0)
        info = uni.get(sym); px = float(info.get('price') or 0) if info else 0.0
        closed = st != 'OPEN'; xp = float(rec.get('exit_price') or 0)
        show = xp if (closed and xp) else px
        pnl = ((show - entry) / entry * 100.0) if entry and show else 0.0
        if st == 'DONE' and entry:
            # ربح موزون حسب الإدارة: 50% هدف1، 25% هدف2، 25% هدف3 أو رجوع للدخول
            _ft = int(rec.get('final_tp') or 3); _w = 0.0
            for _k, _wt in ((1, 0.50), (2, 0.25), (3, 0.25)):
                _tv = float(rec.get(f't{_k}') or 0)
                if _k <= _ft and _tv > entry: _w += _wt * (_tv - entry) / entry * 100.0
            if _w > 0: pnl = _w
        dup = f" ⚠️×{open_count[sym]}" if st == 'OPEN' and open_count.get(sym, 0) > 1 else ""
        _strat = str(rec.get('strat', '')).replace(' - ENTRY', '')
        _strat = {'EARLY TREND': 'ترند بدري', 'MONEY FLOW': 'تدفق', 'PRE-PUMP': 'بري بامب',
                  'CATALYST': 'كاتاليست', 'GAINERS': 'جينرز', 'BASE BREAKOUT': 'قاعدة',
                  'زحف بدري': 'زحف'}.get(_strat, _strat)
        _s = _stats.setdefault(_strat or 'غير معروف', {'n': 0, 'open': 0, 'tp': 0, 'done': 0, 'sl': 0, 'risk': [], 'rew': [], 'age': []})
        _s['n'] += 1
        if st == 'OPEN':
            _s['open'] += 1
            if rec.get('ts'): _s['age'].append((now - int(rec['ts'])) / 86400)
        elif st.startswith('TP'): _s['tp'] += 1
        elif st == 'DONE': _s['done'] += 1
        elif st == 'SL': _s['sl'] += 1
        _sl = float(rec.get('stop') or 0); _t1 = float(rec.get('t1') or 0)
        if entry and 0 < _sl < entry: _s['risk'].append((entry - _sl) / entry * 100)
        if entry and _t1 > entry: _s['rew'].append((_t1 - entry) / entry * 100)
        if st == 'OPEN': groups['OPEN'].append(f"{sym} {_strat} {fmt(entry)}{dup}")
        elif st.startswith('TP'): groups['TP'].append(f"{sym} {st} {pnl:+.1f}%")
        elif st == 'DONE': groups['DONE'].append(f"{sym} TP{rec.get('final_tp', 3)} {pnl:+.1f}%")
        elif st == 'SL': groups['SL'].append(f"{sym} {_strat} ضربت وقف")
        elif st == 'EXPIRED': groups['EXPIRED'].append(f"{sym} {_strat}")
        else: groups['OTHER'].append(f"{sym} {_strat} حالة:{st}")
    veto_cnt = len(_dedup_vetoes_24h(now))
    closed_n = len(groups['TP']) + len(groups['DONE']) + len(groups['SL'])
    win = f"{(len(groups['TP']) + len(groups['DONE'])) / closed_n * 100:.0f}%" if closed_n else '—'
    parts = [f"📋 تتبع الإشارات بالأسماء | {len(TRACKER['entries'])} سجل / {len(sym_count)} عملة | نسبة نجاح {win} (نفس أساس التقرير) | ملغاة 24س (فريدة) {veto_cnt}"]
    parts.append("\n🔬 تشخيص كل استراتيجية (هدف=لمست TP1 على الأقل | محسوم=هدف+وقف):")
    for _name, _s in sorted(_stats.items(), key=lambda kv: -kv[1]['n']):
        _res = _s['tp'] + _s['done'] + _s['sl']
        _wr = f"{(_s['tp'] + _s['done']) / _res * 100:.0f}%" if _res else '—'
        _risk = sum(_s['risk']) / len(_s['risk']) if _s['risk'] else 0
        _rew = sum(_s['rew']) / len(_s['rew']) if _s['rew'] else 0
        _age = sum(_s['age']) / len(_s['age']) if _s['age'] else 0
        parts.append(f"{_name}: دخول {_s['n']} | هدف {_s['tp'] + _s['done']} | وقف {_s['sl']} | مفتوح {_s['open']} | نجاح محسوم {_wr} ({_res}) | وقف متوسط {_risk:.1f}% | هدف1 متوسط +{_rew:.1f}% | عمر المفتوح {_age:.1f} يوم")
    for title, key in [('🟢 مفتوحة', 'OPEN'), ('✅ ضربت هدف ولسه شغالة', 'TP'), ('🏁 مقفولة خلصت', 'DONE'), ('🛑 ضربت وقف', 'SL'), ('⌛ منتهية', 'EXPIRED')] + ([('❓ حالة مش معروفة', 'OTHER')] if groups.get('OTHER') else []):
        _syms = [ln.split(' ')[0] for ln in groups[key]]
        parts.append(f"\n{title} ({len(groups[key])} سجل / {len(set(_syms))} عملة):")
        if not groups[key]:
            parts.append('لا يوجد')
        else:
            _row = ''
            for _item in groups[key]:
                if _row and len(_row) + len(_item) + 3 > 95:
                    parts.append(_row); _row = _item
                else:
                    _row = (_row + ' | ' + _item) if _row else _item
            if _row: parts.append(_row)
    chunk = ''
    for ln in parts:
        if chunk and len(chunk) + len(ln) + 1 > 3500:
            _ok = _deliver_telegram(chunk)
            print('[TRACKING-SENT]', _ok, flush=True)
            if not _ok:
                time.sleep(3); print('[TRACKING-RETRY]', _deliver_telegram(chunk), flush=True)
            time.sleep(0.5); chunk = ln
        else:
            chunk = (chunk + '\n' + ln) if chunk else ln
    if chunk:
        _ok = _deliver_telegram(chunk)
        print('[TRACKING-SENT]', _ok, flush=True)
        if not _ok:
            time.sleep(3); print('[TRACKING-RETRY]', _deliver_telegram(chunk), flush=True)

def _boosters(base):
    # طبقة تقوية تأكيدية بس: انحراف RSI + POC + VWAP + منطقة طلب + قاع مزدوج/مثلث
    # لا بتفتح دخول ولا بتلغي دخول، بتزود ترتيب اللي عدّى شروط استراتيجيته أصلًا
    try:
        cs = get_klines(base + 'USDT', '60m', 96)
        if len(cs) < 60: return ''
        closes = [c[3] for c in cs]; price = closes[-1]
        if price <= 0: return ''
        notes = []
        # انحراف صاعد: قاع سعر أقل أو مساوي وقاع RSI أعلى
        _r1 = min(range(len(cs) - 36, len(cs) - 12), key=lambda i: cs[i][2])
        _r2 = min(range(len(cs) - 12, len(cs)), key=lambda i: cs[i][2])
        if cs[_r2][2] <= cs[_r1][2] * 1.005 and rsi(closes[:_r2 + 1]) > rsi(closes[:_r1 + 1]) + 3:
            notes.append('انحراف RSI صاعد')
        # Volume Profile POC آخر 72 ساعة
        _vp = cs[-72:]; _lo = min(c[2] for c in _vp); _hi = max(c[1] for c in _vp)
        if _hi > _lo:
            _bins = [0.0] * 24
            for c in _vp:
                _tp = (c[1] + c[2] + c[3]) / 3
                _bins[min(23, int((_tp - _lo) / (_hi - _lo) * 24))] += c[4]
            _poc = _lo + (_bins.index(max(_bins)) + 0.5) / 24 * (_hi - _lo)
            if _poc <= price <= _poc * 1.03: notes.append(f'فوق POC {fmt(_poc)}')
        # VWAP آخر 24 ساعة
        _vw = cs[-24:]; _tv = sum(c[4] for c in _vw)
        if _tv > 0:
            _vwap = sum((c[1] + c[2] + c[3]) / 3 * c[4] for c in _vw) / _tv
            if _vwap <= price <= _vwap * 1.015: notes.append(f'استرجاع VWAP {fmt(_vwap)}')
        # منطقة طلب: دعم اتلمس مرتين والسعر راجع عنده
        _sup = min(c[2] for c in cs[-60:-6])
        if _sup > 0 and sum(1 for c in cs[-60:-6] if c[2] <= _sup * 1.01) >= 2 and _sup <= price <= _sup * 1.025:
            notes.append(f'عند منطقة طلب {fmt(_sup)}')
        # قاع مزدوج
        if abs(cs[_r2][2] / cs[_r1][2] - 1) <= 0.01 and _r2 - _r1 >= 8 and price > cs[_r2][2] * 1.005:
            notes.append('قاع مزدوج')
        # مثلث صاعد: قيعان صاعدة وسقف ثابت آخر 24 ساعة
        _h1 = max(c[1] for c in cs[-24:-12]); _h2 = max(c[1] for c in cs[-12:])
        _l1 = min(c[2] for c in cs[-24:-12]); _l2 = min(c[2] for c in cs[-12:])
        if abs(_h2 / _h1 - 1) <= 0.01 and _l2 > _l1 * 1.005:
            notes.append('مثلث صاعد')
        # ADX: قوة الاتجاه (فلترة اتجاه مع EMA الموجودة في الاستراتيجيات)
        _trs = []; _pdm = []; _mdm = []
        for i in range(1, len(cs)):
            _trs.append(max(cs[i][1] - cs[i][2], abs(cs[i][1] - cs[i-1][3]), abs(cs[i][2] - cs[i-1][3])))
            _up = cs[i][1] - cs[i-1][1]; _dn = cs[i-1][2] - cs[i][2]
            _pdm.append(_up if _up > _dn and _up > 0 else 0.0)
            _mdm.append(_dn if _dn > _up and _dn > 0 else 0.0)
        if len(_trs) >= 28:
            _atr = sum(_trs[-14:]); _pdi = 100 * sum(_pdm[-14:]) / _atr if _atr else 0
            _mdi = 100 * sum(_mdm[-14:]) / _atr if _atr else 0
            _adx = 100 * abs(_pdi - _mdi) / (_pdi + _mdi) if (_pdi + _mdi) else 0
            if _adx >= 25 and _pdi > _mdi: notes.append(f'ADX {_adx:.0f} اتجاه صاعد')
        # Bollinger Squeeze: عرض النطاق في أدنى مستوى والسعر فوق المنتصف
        def _bw(_seg):
            _m = sum(c[3] for c in _seg) / len(_seg)
            _sd = (sum((c[3] - _m) ** 2 for c in _seg) / len(_seg)) ** 0.5
            return (4 * _sd / _m if _m else 9), _m
        _bws = [_bw(cs[i-20:i])[0] for i in range(len(cs) - 40, len(cs) + 1)]
        _bw_now, _bb_mid = _bw(cs[-20:])
        if _bws and _bw_now <= sorted(_bws)[len(_bws) // 5] and price > _bb_mid:
            notes.append('ضغط بولينجر والسعر فوق المنتصف')
        # فيبوناتشي 0.618 من موجة 72 ساعة: منطقة ارتداد ذهبية
        _shi = max(c[1] for c in cs[-72:]); _slo = min(c[2] for c in cs[-72:])
        if _shi > _slo * 1.05:
            _fib = _shi - 0.618 * (_shi - _slo)
            if _fib <= price <= _fib * 1.01: notes.append(f'عند فيبو 0.618 {fmt(_fib)}')
        print(f'[BOOST] {base} hits={len(notes)} {notes}', flush=True)
        if not notes: return ''
        return f"\nتقوية +{min(0.6, 0.2 * len(notes)):.1f}: " + ' + '.join(notes)
    except Exception as e:
        print(f'[BOOST] {base} {e}', flush=True); return ''

def send(msg, is_report=False):
    msg = msg.replace('بيع 25% عند هدف 1 وانقل الوقف على الدخول | بيع 50% عند هدف 2 | بيع 25% عند هدف 3',
                      'بيع 50% عند هدف 1 وانقل الوقف على الدخول | بيع 25% عند هدف 2 | بيع 25% عند هدف 3')
    if 'البوت اشتغل' in msg or 'البوت رجع' in msg:
        print('[BLOCKED] رسالة بداية ممنوعة', flush=True)
        return False
    if not is_report and ('ENTRY]' in msg or 'SMC - WATCH' in msg or 'WYCKOFF SPRING - WATCH' in msg) and 'تقوية +' not in msg:
        _b = _boosters(_extract_entry_sym(msg))
        if _b: msg = msg + _b
    if not is_report and is_blocked(msg):
        STATS['blocked'].append(msg[:60])
        print(f'[BLOCKED] {msg[:80]}', flush=True)
        return False
    if not is_report:
        m = re.search(r'\b([A-Z0-9]{1,10})/USDT\b', msg)
        _head = msg.splitlines()[0] if msg else ''
        kind = 'ENTRY' if 'ENTRY' in _head else 'WATCH' if 'WATCH' in _head else 'MSG'
        if kind == 'WATCH':
            _wl = msg.splitlines()[0][:80] if msg else 'WATCH'
            _wk = re.search(r'\[(.*?)\]\s*([A-Z0-9]+/USDT)', _wl)
            _wkey = (_wk.group(1).strip() + '|' + _wk.group(2)) if _wk else _wl
            if any((lambda _m: ((_m.group(1).strip() + '|' + _m.group(2)) if _m else _x) == _wkey)(re.search(r'\[(.*?)\]\s*([A-Z0-9]+/USDT)', _x)) for _x in STATS['watchlist']):
                return True
            if len(STATS['watchlist']) >= 10:
                return False
            STATS['watchlist'].append(_wl)
            record_tracked_signal('WATCH', msg)
            print(f'[WATCH-STORED] {msg[:80]}', flush=True)
            return True
        if kind == 'ENTRY' and m:
            _sym_u = m.group(1).strip().upper()
            if _has_active_conflict(_sym_u):
                STATS['last_reason'] = 'لها سجل مفتوح أو متعارض في التتبع - مش صفقة جديدة'
                print(f"[DEDUP-CONFLICT] {_sym_u}", flush=True)
                return False
            _veto = final_chart_filter(m.group(1), msg)
            if _veto:
                VETOED_SYMS.add(m.group(1))
                ENTRY_RECORDS[:] = [r for r in ENTRY_RECORDS if r.get('sym') != m.group(1)]
                STATS['entries'] = [e for e in STATS['entries'] if (m.group(1) + '/USDT') not in e]
                _strat = _head[:60]
                _vkey = (m.group(1), _strat, _veto.split(' اتلمست ')[0])
                if _vkey not in VETO_SEEN:
                    VETO_SEEN.add(_vkey)
                    STATS['vetoed'].append(f"{m.group(1)}/USDT اتلغت [{_strat}]: {_veto}")
                    TRACKER.setdefault('vetoes', []).append({'sym': m.group(1), 'reason': _veto, 'ts': int(time.time())})
                    TRACKER['vetoes'] = [x for x in TRACKER['vetoes'] if (time.time() - x.get('ts', 0)) <= 24 * 3600]
                    save_tracker()
                STATS['last_reason'] = 'اتلغت بفلتر الشارت الأخير: ' + _veto
                print(f'[VETO] {m.group(1)} {_veto}', flush=True)
                return False
        if m:
            key = m.group(1) + ':' + kind
            if key in SENT:
                STATS['last_reason'] = 'اتبعتت قبل كده في نفس التشغيلة'
                print(f'[DEDUP] {key}', flush=True)
                return False
            _age = time.time() - STATE.get(key, 0)
            if _age < 4 * 3600:
                STATS['last_reason'] = f'اتبعتت من {_age/60:.0f} دقيقة ولسه في حارس 4 ساعات'
                print(f'[DEDUP-4H] {key}', flush=True)
                return False
            SENT.add(key)
    if not is_report and 'BTC/USDT' not in msg:
        msg = msg + f"\nBTC دلوقتي: {BTC_STATE[0]}"
    if not is_report and kind == 'ENTRY':
        if m and m.group(1) in VETOED_SYMS:
            STATS['last_reason'] = 'اتلغت بفلتر الشارت الأخير في نفس التشغيلة'
            return False
        rec = {
            'sym': _extract_entry_sym(msg),
            'strat': _extract_entry_strat(msg),
            'score': _extract_entry_score(msg),
            'head': msg.splitlines()[0][:80] if msg.splitlines() else msg[:60],
            'msg': msg,
            'key': (m.group(1) + ':' + kind) if m else None,
        }
        ENTRY_RECORDS.append(rec)
        print(f"[ENTRY-QUEUED] {rec['sym']} score={rec['score']} strat={rec['strat']}", flush=True)
        return True
    ok = _deliver_telegram(msg)
    if ok and not is_report and m:
        STATE[m.group(1) + ':' + kind] = time.time()
        save_state()
    return ok

def analyze_tf(cs):
    if not cs or len(cs) < 25: return None
    closes = [c[3] for c in cs]; last = cs[-1]; o, h, l, cl, v = last; rng = (h - l) or 1
    return {
        'close': cl,
        'ema20': ema(closes, 20),
        'ema50': ema(closes, 50) if len(closes) >= 50 else ema(closes, len(closes)),
        'rsi': rsi(closes),
        'vol': v,
        'avg_vol': sum(c[4] for c in cs[-11:-1]) / 10,
        'higher_lows': min(c[2] for c in cs[-6:-1]) >= min(c[2] for c in cs[-13:-6]) * 0.998,
        'green': cl > o,
        'reject': cl > o and (min(o, cl) - l) / rng > 0.3
    }

def danger(cs):
    closes = [c[3] for c in cs]; price = closes[-1]; e25 = ema(closes, 25)
    reasons = []
    for c in cs[-6:]:
        o, h, l, cl, v = c
        if cl and (h - l) / cl * 100 > 10: reasons.append(f"نطاق شمعة ساعة {(h-l)/cl*100:.1f}%"); break
    for c in cs[-6:]:
        o, h, l, cl, v = c
        if cl and (h - max(o, cl)) / cl * 100 > 6: reasons.append(f"ذيل رفض {(h-max(o,cl))/cl*100:.1f}%"); break
    if e25 and price > e25 * 1.12: reasons.append(f"ممتد {(price/e25-1)*100:.1f}% فوق EMA25")
    return reasons

# ---- STRATEGIES ----
def run_reversal(uni):
    checked = 0; analyzed = 0; filtered = 0; watch = []; entries = []; fail_1h = 0; no_data = 0; _finger = set()
    cands, filtered = ranked(uni, 250000, 100)
    for base, info in cands:
        checked += 1
        cs = get_klines(base + 'USDT', '60m', 120)
        if len(cs) < 40: no_data += 1; continue
        analyzed += 1
        closes = [c[3] for c in cs]; price = closes[-1]; r = rsi(closes)
        low20 = min(c[2] for c in cs[-22:-1])
        if any(abs(low20 - a) <= low20 * 0.001 and abs(price - b) <= price * 0.01 for a, b in _finger): continue
        _finger.add((low20, price))
        sweep = False; sweep_low = None
        for c in cs[-2:]:
            if c[2] < low20 and c[3] > low20: sweep = True; sweep_low = c[2]; break
        last = cs[-1]; o, h, l, cl, v = last; rng = (h - l) or 1; lower = min(o, cl) - l
        reject = (cl > o and lower / rng > 0.3); daily = r <= 62
        avg_vol = sum(c[4] for c in cs[-11:-1]) / 10; vol_ok = v > avg_vol
        high10 = max(c[1] for c in cs[-10:]); no_res = (high10 - price) / price > 0.04 if price else False
        passed = sum([sweep, reject, daily, vol_ok, no_res])
        if not sweep or not reject: fail_1h += 1
        _lo96 = min(c[2] for c in cs[-96:]); _run96 = (price / _lo96 - 1) * 100 if _lo96 else 99
        _wick48 = any((c[1] - max(c[0], c[3])) / c[3] * 100 > 8 for c in cs[-48:] if c[3])
        _hi24 = max(c[1] for c in cs[-24:]); _lo24 = min(c[2] for c in cs[-24:])
        _rng24 = (_hi24 - _lo24) / price * 100 if price else 99
        _base_after_run = _run96 <= 40 and _rng24 <= 7
        _near_sweep = price <= low20 * 1.06 and (_run96 <= 20 or _base_after_run) and not _wick48
        _not_chasing = info.get('chg', 0) < 12 and price <= ema(closes, 25) * 1.05
        _rev_ok = True
        if passed >= 4 and sweep and reject:
            _cs4 = get_klines(base + 'USDT', '4h', 60)
            if len(_cs4) >= 30:
                _cl4 = [c[3] for c in _cs4]
                if _cl4[-1] < ema(_cl4, 50) and rsi(_cl4) < 42: _rev_ok = False
        if passed >= 4 and sweep and reject and vol_ok and _near_sweep and _not_chasing and _rev_ok and len(entries) < 20:
            trs = []
            for i in range(1, len(cs)):
                trs.append(max(cs[i][1] - cs[i][2], abs(cs[i][1] - cs[i - 1][3]), abs(cs[i][2] - cs[i - 1][3])))
            a = sum(trs[-14:]) / 14 if len(trs) >= 14 else 0
            stop = (sweep_low - 0.5 * a) if sweep_low and a > 0 else price * 0.97; risk = price - stop
            if risk <= 0 or risk / price > 0.04: continue
            t1 = price + risk * 1.5; t2 = price + risk * 3; t3 = price + risk * 5
            _sent = send(f"🔄 [REVERSAL - ENTRY] {base}/USDT | mexc\nالتقييم: {4+passed}/10 | استراتيجية: Reversal\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: سويب تحت {fmt(low20)} + شمعة رفض + RSI {r} + فوليوم رفض اعلى + مفيش مقاومة قريبة\nإدارة (أخوات): بيع 25% عند هدف 1 وانقل الوقف على الدخول | بيع 50% عند هدف 2 | بيع 25% عند هدف 3 | مخاطرة 1-2% بس من رأس المال | لو خسرت صفقتين ورا بعض اقفل اليوم")
            if _sent: entries.append(base + '/USDT')
        elif passed >= 4 and low20 <= price <= low20 * 1.03 and len(watch) < 5:
            _miss = []
            if not sweep: _miss.append('سويب تحت القاع ورجوع فوقه')
            if not reject: _miss.append('شمعة رفض خضرا بذيل سفلي')
            if not vol_ok: _miss.append('فوليوم اعلى من المتوسط')
            if not daily: _miss.append(f'RSI ينزل تحت 62 (دلوقتي {r})')
            if not no_res: _miss.append('مقاومة قريبة اقل من 4%')
            if _run96 > 20 and not _base_after_run: _miss.append(f'طالعة {_run96:.0f}% من قاع 4 ايام ورينج 24 ساعة {_rng24:.0f}% - مفيش قاعدة ترييحة تستاهل')
            if _wick48: _miss.append('ذيل رفض كبير في اخر 48 ساعة')
            if price > low20 * 1.06: _miss.append('السعر بعيد عن القاع اكتر من 6%')
            if not _not_chasing: _miss.append('مطاردة: صعود 24h او امتداد فوق EMA25')
            if not _rev_ok: _miss.append('نزول 4 ساعات لسه شغال تحت EMA50 وRSI ضعيف')
            send(f"🔄 [REVERSAL - WATCH] {base}/USDT | mexc\nالشروط المتحققة: {passed}/5 - مراقبة | السعر: {fmt(price)} - القاع: {fmt(low20)}\nالناقص للدخول: {' + '.join(_miss) if _miss else 'شرط ادارة المخاطرة'}\nالمعنى: ENTRY مش بالتقييم لوحده، لازم السويب والرفض والفوليوم مع بعض - مش دخول دلوقتي") and watch.append(base + '/USDT')
    print(f'REV DONE checked={checked} filtered={filtered} fail={fail_1h} entries={len(entries)}', flush=True)
    return {'checked': checked, 'analyzed': analyzed, 'filtered': filtered, 'watchlist': watch, 'entries': entries, 'fail_1h': fail_1h, 'no_data': no_data, 'errors': 0}

def run_early_trend(uni):
    checked = 0; analyzed = 0; filtered = 0; watch = []; entries = []; best = 0; best_sym = ''; best_reason = ''
    cands, filtered = ranked(uni, 250000, 200)
    for base, info in cands:
        checked += 1
        cs = get_klines(base + 'USDT', '60m', 50)
        if len(cs) < 30: continue
        analyzed += 1
        closes = [c[3] for c in cs]; price = closes[-1]; r = rsi(closes); e50 = ema(closes, 50); e20 = ema(closes, 20); chg = info.get('chg', 0)
        low20 = min(c[2] for c in cs[-22:-2]); high10 = max(c[1] for c in cs[-10:])
        last = cs[-1]; o, h, l, cl, v = last; rng = (h - l) or 1; lower = min(o, cl) - l
        avg_vol = sum(c[4] for c in cs[-11:-1]) / 10
        g_watch = low20 * 0.99 <= price <= high10; g_sup = abs(price - low20) / low20 <= 0.02 if low20 else False
        g_rej = (lower / rng > 0.3 and cl > o); g_rsi = 45 <= r <= 60; g_ema = price > e50; g_vol = v < avg_vol
        passed = sum([g_watch, g_sup, g_rej, g_rsi, g_ema, g_vol])
        if passed > best: best = passed; best_sym = base
        if passed >= 5 and len(entries) >= 2 and base == best_sym:
            best_reason = "متبعتتش ENTRY عشان وصلنا حد 2 دخول في الاستراتيجية دي"
        _et_ok = True
        if passed >= 5 and not g_sup:
            _et_ok = False
            if base == best_sym: best_reason = f'متبعتتش ENTRY عشان السعر بعيد {(price/low20-1)*100:.1f}% فوق الدعم {fmt(low20)} - دي مش ترييحة عند دعم، دي قمة منطقة'
        if passed >= 5:
            _c4 = get_klines(base + 'USDT', '4h', 60)
            if len(_c4) >= 30:
                _cl4 = [c[3] for c in _c4]
                if price < ema(_cl4, 25) and rsi(_cl4) < 45: _et_ok = False
        if passed >= 5 and not _et_ok and base == best_sym and g_sup:
            best_reason = 'متبعتتش ENTRY عشان 4 ساعات نازل تحت EMA25 وRSI ضعيف - ترييحة في نزول مش بداية'
        if passed >= 5 and _et_ok and len(entries) >= 2 and base == best_sym:
            best_reason = 'مؤهلة ENTRY واتمنعت بسقف ترند بدري: دخولين في التشغيل الواحد كفاية'
        if passed >= 5 and _et_ok and len(entries) < 2:
            stop = low20 * 0.995; risk = price - stop
            if risk > price * 0.045:
                if base == best_sym: best_reason = f'متبعتتش ENTRY عشان الوقف بعيد {risk/price*100:.1f}% عن الدخول - مخاطرة مرفوضة'
                continue
            if risk <= 0:
                if base == best_sym: best_reason = "متبعتتش ENTRY عشان الوقف فوق الدخول - مخاطرة مش محسوبة"
                continue
            t1 = price + risk * 1.5; t2 = price + risk * 3; t3 = price + risk * 5
            _zone_lo = low20 * 0.99
            if price > high10: _zone_pos = "أعلى من سقف المنطقة"
            elif price < _zone_lo: _zone_pos = "أدنى من قاع المنطقة"
            else: _zone_pos = "داخل المنطقة"
            _sent = send(f"🟢 [EARLY TREND - ENTRY] {base}/USDT | mexc\nالتقييم: {3+passed}/10 | استراتيجية: Early Trend\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: ترييحة ({_zone_pos}) {fmt(price)} في [{fmt(_zone_lo)}-{fmt(high10)}] +2, عند الدعم {fmt(low20)} +2, شمعة رفض +2, RSI برد {r} +1, فوليوم هادي في الترييحة +1, فوق EMA50 +1, فاندينج مقبول +1\nإدارة (أخوات): بيع 25% عند هدف 1 وانقل الوقف على الدخول | بيع 50% عند هدف 2 | بيع 25% عند هدف 3 | مخاطرة 1-2% بس من رأس المال | لو خسرت صفقتين ورا بعض اقفل اليوم")
            if _sent: entries.append(base + '/USDT')
            elif base == best_sym: best_reason = 'كانت مؤهلة ENTRY و' + (STATS.get('last_reason') or 'اتمنعت لسبب مش متسجل')
        elif passed >= 4 and len(watch) < 5:
            send(f"📈 [EARLY TREND - WATCH] {base}/USDT | mexc\nالتقييم: {passed}/6 - مراقبة، مش دخول | السعر: {fmt(price)} - RSI: {r}\nالمعنى: مستني تأكيد - ENTRY هيجي لما توصل 5/6 - متدخلش دلوقتي") and watch.append(base + '/USDT')
        elif chg >= 6 and abs(price - e20) / price <= 0.02 and len(watch) < 5:
            send(f"📈 [GAINERS PULLBACK - WATCH] {base}/USDT | mexc\nالتقييم: رابح +{chg:.1f}% في 24h ورجع لـ EMA20 | السعر: {fmt(price)}\nالمعنى: طار خلاص - متدخلش مطاردة، استنى ترييحة عند الدعم") and watch.append(base + '/USDT')
    print(f'ET DONE checked={checked} filtered={filtered} entries={len(entries)}', flush=True)
    return {'checked': checked, 'analyzed': analyzed, 'filtered': filtered, 'watchlist': watch, 'entries': entries, 'errors': 0, 'best': f'{best_sym} {best}/6', 'best_reason': best_reason}

def run_money_flow(uni):
    checked = 0; analyzed = 0; filtered = 0; watch = []; entries = []; best = 0; best_sym = ''; best_reason = ''; grad_checked = 0; grad_near = ''; grad_near_score = -1; grad_near_sym = ''
    _emf_t0 = time.time(); _emf_kline_t = 0.0; _emf_kline_n = 0; _base_kline_t = 0.0; _base_kline_n = 0; _emf_main_t = 0.0
    _emf_t0 = time.time(); _emf_kline_t = 0.0; _emf_kline_n = 0; _base_kline_t = 0.0; _base_kline_n = 0
    _flow_watch_only = True  # تدفق ملغي كدخول ورصد: نجاح محسوم 15% من 13 - ظل تشخيصي في التقرير بس، والقاعدة LIGHT منفصلة
    cands, filtered = ranked(uni, 250000, 200)
    for base, info in cands:
        # v11.2 FIX: exclude BTC/ETH from Early Money Flow altcoin accumulation scan
        if base in ('BTC', 'ETH'):
            continue
        checked += 1
        _kt = time.time(); cs = get_klines(base + 'USDT', '60m', 120); _emf_kline_t += time.time() - _kt; _emf_kline_n += 1
        if len(cs) < 96: continue
        analyzed += 1
        vols = [c[4] for c in cs]; closes = [c[3] for c in cs]; price = closes[-1]
        _chg6h = (price / closes[-7] - 1) * 100 if len(closes) >= 7 and closes[-7] else 0
        if 1.2 <= _chg6h <= 6.5 and info.get('chg', 0) < 8 and len(watch) < 5:
            grad_checked += 1
            _kt = time.time(); _cs15 = get_klines(base + 'USDT', '15m', 32); _emf_kline_t += time.time() - _kt; _emf_kline_n += 1
            if len(_cs15) >= 24:
                _c15 = [c[3] for c in _cs15[-24:]]; _l15 = [c[2] for c in _cs15[-24:]]; _v15 = [c[4] for c in _cs15[-24:]]
                _chg15 = (_c15[-1] / _c15[0] - 1) * 100 if _c15[0] else 0
                _big = max((_c15[i] / _c15[i - 1] - 1) * 100 for i in range(1, len(_c15))) if len(_c15) > 1 else 99
                _sw = [min(_l15[i:i + 4]) for i in range(0, 24, 4)]
                _hl15 = sum(1 for i in range(1, len(_sw)) if _sw[i] > _sw[i - 1])
                _vr = (sum(_v15[12:]) / 12) / ((sum(_v15[:12]) / 12) + 1e-9)
                _gscore = sum([2.0 <= _chg15 <= 5.0, _big <= _chg15 * 0.5, _hl15 >= 3, 1.1 <= _vr <= 2.0])
                if _gscore > grad_near_score:
                    grad_near_score = _gscore; grad_near_sym = base
                    grad_near = f"{base} {_gscore}/4 صعود6س {_chg15:.1f}% قيعان {_hl15} فوليوم {_vr:.1f}x اكبر شمعة {_big:.1f}%"
                if _gscore == 4:
                    _lo48 = min(c[2] for c in cs[-48:]); _hi48 = max(c[1] for c in cs[-48:])
                    _from_lo = (price / _lo48 - 1) * 100 if _lo48 else 99
                    _cstop = min(_l15[-12:]) * 0.995; _crisk = price - _cstop
                    if 0 < _crisk / price <= 0.045 and len(entries) < 20 and _from_lo <= 8 and price <= _hi48 * 0.99:
                        _ct1 = price + _crisk * 1.5; _ct2 = price + _crisk * 3; _ct3 = price + _crisk * 5
                        _csent = send(f"🐢 [زحف بدري - ENTRY] {base}/USDT | mexc\nالتقييم: 8/10 | استراتيجية: زحف كامل 4/4 - صعود هادي قبل الطيران\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(_cstop)}\nهدف 1: {fmt(_ct1)} | هدف 2: {fmt(_ct2)} | هدف 3: {fmt(_ct3)}\nالتفاصيل: طلعت {_chg15:.1f}% في 6 ساعات على الهادي + قيعان أعلى {_hl15} مرات على 15 دقيقة + فوليوم بيزيد على الهادي {_vr:.1f}x + اكبر شمعة {_big:.1f}% بس مفيش شمعة واحدة طيرتها\nإدارة (أخوات): بيع 25% عند هدف 1 وانقل الوقف على الدخول | بيع 50% عند هدف 2 | بيع 25% عند هدف 3 | مخاطرة 1-2% بس من رأس المال | لو خسرت صفقتين ورا بعض اقفل اليوم")
                        if _csent: entries.append(base + '/USDT')
                        else:
                            _gr = ' | متبعتتش ENTRY عشان ' + (STATS.get('last_reason') or 'سبب مش متسجل')
                            if base == grad_near_sym and _gr not in grad_near and grad_near.count("متبعتتش ENTRY") < 1: grad_near += _gr
                    else:
                        if base == grad_near_sym: grad_near += f" | متبعتتش ENTRY عشان الوقف بعيد {_crisk/price*100:.1f}% او طالعة {_from_lo:.1f}% من قاع 48س او لازقة في قمتها"
                        send(f"👀 [زحف بدري - WATCH] {base}/USDT | mexc\nالتقييم: 7/10 | السعر: {fmt(price)} - زحف كامل 4/4 بس طالعة {_from_lo:.1f}% من قاع 48 ساعة او الوقف بعيد {_crisk/price*100:.1f}%\nالمعنى: مراقبة بس، متدخلش من قمة") and watch.append(base + '/USDT')
        r = rsi(closes); r_prev = rsi(closes[:-1]); e20 = ema(closes, 20); e20_prev = ema(closes[:-1], 20); e50 = ema(closes, 50); e50_prev = ema(closes[:-1], 50)
        _lo96 = min(c[2] for c in cs[-96:]); _hi24 = max(c[1] for c in cs[-24:]); _lo24 = min(c[2] for c in cs[-24:])
        _run96 = (price / _lo96 - 1) * 100 if _lo96 else 99
        _chg4d = (price / closes[-96] - 1) * 100 if len(closes) >= 96 and closes[-96] else 99
        _rng24 = (_hi24 - _lo24) / price * 100 if price else 99
        _atr_now = sum(c[1] - c[2] for c in cs[-12:]) / 12; _atr_old = sum(c[1] - c[2] for c in cs[-48:-12]) / 36
        _compress = _atr_old > 0 and _atr_now < _atr_old * 0.78
        _vol6 = sum(vols[-6:]) / 6; _vol_prev = sum(vols[-30:-6]) / 24
        _vol_ratio = (_vol6 / _vol_prev) if _vol_prev > 0 else 0.0
        _vol_pick = _vol_prev > 0 and 1.15 <= _vol_ratio <= 2.2
        _gv = sum(c[4] for c in cs[-12:] if c[3] > c[0]); _rv = sum(c[4] for c in cs[-12:] if c[3] <= c[0])
        _buy12 = (_gv > _rv * 1.35) and (_vol_ratio >= 1.0)
        _obv = sum((c[4] if c[3] > c[0] else -c[4]) for c in cs[-24:])
        _no_new_low = min(c[2] for c in cs[-18:]) >= _lo96 * 1.005
        _hl = min(c[2] for c in cs[-8:]) >= min(c[2] for c in cs[-24:-8]) * 0.998
        _r_old = rsi(closes[:-12]); _rsi_turn = 42 <= r <= 60 and r > _r_old
        _e20_old = ema(closes[:-12], 20); _ema_flat = abs(e20 - _e20_old) / price <= 0.015 and abs(price - e20) / price <= 0.02
        _upper24 = price >= _lo24 + (_hi24 - _lo24) * 0.55
        _early_pts = sum([_run96 <= 16, _chg4d <= 6, _rng24 <= 6.5, _compress, _vol_pick, _buy12, _obv > 0, _no_new_low and _hl, _rsi_turn, _ema_flat and _upper24])
        if _early_pts > best: best = _early_pts; best_sym = base; best_reason = ''
        _early_confirm = (cs[-1][3] > cs[-1][0] and price > closes[-4] and r <= 68 and _vol_ratio >= 1.0)
        if _early_pts >= 8 and _early_confirm and _run96 <= 16 and len(entries) < 20 and not _flow_watch_only:
            stop = _lo24 * 0.995; risk = price - stop
            if 0 < risk / price <= 0.045:
                t1 = price + risk * 1.5; t2 = price + risk * 3; t3 = price + risk * 5
                _sent = send(f"🌱 [MONEY FLOW - ENTRY] {base}/USDT | mexc\nالتقييم: {_early_pts}/10 | استراتيجية: بداية تجميع - قبل الطلعة\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: فوق قاع 4 ايام {_run96:.1f}% بس + تغير 4 ايام {_chg4d:.1f}% + رينج 24 ساعة {_rng24:.1f}% + تقلب بينضغط + فوليوم 6س/24س {_vol_ratio:.2f}x + شراء اقوى من بيع في 12 ساعة ({_gv/(_rv+1e-9):.1f}x) + OBV طالع + مفيش قاع جديد من 18 ساعة + RSI {r} بيقلب لفوق + EMA20 مسطحة والسعر لازق فيها\nإدارة (أخوات): بيع 25% عند هدف 1 وانقل الوقف على الدخول | بيع 50% عند هدف 2 | بيع 25% عند هدف 3 | مخاطرة 1-2% بس من رأس المال | لو خسرت صفقتين ورا بعض اقفل اليوم")
                if _sent:
                    entries.append(base + '/USDT')
                    if base == best_sym: best_reason = 'اتبعتت ENTRY'
                elif base == best_sym: best_reason = 'كانت مؤهلة ENTRY و' + (STATS.get('last_reason') or 'اتمنعت لسبب مش متسجل')
                continue
        if _early_pts >= 8:
            _stop = _lo24 * 0.995; _risk = (price - _stop) / price * 100 if price else 99
            _why = ('تدفق ملغي بعد 15% محسوم - ظل تشخيصي بس' if _flow_watch_only and _early_confirm else
                    'مفيش تأكيد دخول: شمعة خضرا/فوق 4س او RSI<=68 او فوليوم 6س/24س>=1.0x' if not _early_confirm else
                    f'الوقف بعيد {_risk:.1f}% اكتر من 4.5%' if _risk > 4.5 else
                    'وصلنا حد 2 دخول Money Flow' if len(entries) >= 2 else 'اتبعتت قبل كده في اخر 4 ساعات او اتلغت بفلتر الشارت')
            if base == best_sym: best_reason = f'متبعتتش ENTRY عشان {_why}'
            if not _early_confirm and len(watch) < 5 and not _flow_watch_only:
                if send(f"🌱 [MONEY FLOW - WATCH] {base}/USDT | mexc\nالتقييم: {_early_pts}/10 | السعر: {fmt(price)} - تجميع كامل مستني تأكيد أخضر\nالمعنى: كل الشروط كاملة، ناقص شمعة ساعة خضرا والسعر فوق قفلة 4 ساعات فاتت - مراقبة بس، متدخلش"):
                    watch.append(base + '/USDT')
        if _early_pts == 7:
            if _run96 > 16:
                if base == best_sym: best_reason = f"متبعتتش WATCH عشان فوق قاع 4 ايام {_run96:.1f}% اكتر من 16% - طلعت خلاص مش بداية"
            elif len(watch) >= 5 or _flow_watch_only:
                if base == best_sym and not _flow_watch_only: best_reason = "متبعتتش WATCH عشان وصلنا حد 5 مراقبة"
            else:
                _sent = send(f"🌱 [MONEY FLOW - WATCH] {base}/USDT | mexc\nالتقييم: 7/10 | السعر: {fmt(price)} - بداية تجميع بتتكون\nالمعنى: فوق قاع 4 ايام {_run96:.1f}% بس، تقلب بينضغط وفوليوم بيصحى - مستني تأكيد اخضر، ENTRY هيجي لو كملت 8/10 - مش دخول دلوقتي")
                if _sent: watch.append(base + '/USDT')
                elif base == best_sym: best_reason = "متبعتتش WATCH عشان اتبعتت قبل كده في اخر 4 ساعات او اتمنعت بالتكرار"
        base_cs = cs[-13:-1]; base_hi = max(c[1] for c in base_cs); base_lo = min(c[2] for c in base_cs)
        _rng = (base_hi - base_lo) / price if price else 1
        _grad = sum(vols[-3:]) / 3 / (sum(vols[-11:-4]) / 7 + 1e-9)
        _pgrad = sum(vols[-4:-1]) / 3 / (sum(vols[-12:-5]) / 7 + 1e-9)
        _was = _pgrad >= 1.3 and closes[-2] > e20_prev and 50 <= r_prev <= 68
        _higher_lows = min(c[2] for c in cs[-6:-1]) >= min(c[2] for c in cs[-13:-6]) * 0.998
        _upper_base = price >= base_lo + (base_hi - base_lo) * 0.65
        _green_vol = sum(c[4] for c in cs[-7:-1] if c[3] > c[0]); _red_vol = sum(c[4] for c in cs[-7:-1] if c[3] <= c[0])
        _buy_vol = _green_vol > _red_vol * 1.2
        _trend = price > e20 > e50 and e20 > e20_prev and e50 >= e50_prev
        _confirm = cs[-1][3] > cs[-1][0] and price > closes[-4] and r > r_prev
        _not_extended = price <= e20 * 1.03 and info.get('chg', 0) < 8
        _prior_low = min(c[2] for c in cs[-96:-13]) if len(cs) >= 96 else price
        _prior_run = (price / _prior_low - 1) * 100 if _prior_low else 0
        _not_after_pump = _prior_run <= 18
        _tao = _not_after_pump and _rng <= 0.035 and _grad >= 1.3 and 50 <= r <= 68 and _higher_lows and _upper_base and _buy_vol and _trend and _confirm and _not_extended
        if _tao and not _was and len(entries) < 20 and not _flow_watch_only:
            stop = base_lo * 0.995; risk = price - stop
            if risk <= 0 or risk / price > 0.04: continue
            t1 = price + risk * 1.5; t2 = price + risk * 3; t3 = price + risk * 5
            _score = 7 + (1 if _grad >= 1.8 else 0) + (1 if _rng <= 0.02 and _green_vol > _red_vol * 1.6 else 0)
            send(f"💰 [MONEY FLOW - ENTRY] {base}/USDT | mexc\nالتقييم: {_score}/10 | استراتيجية: Early Money Flow - نموذج تجميع TAO\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: قاعدة 12 ساعة رينج {_rng*100:.1f}% + قيعان صاعدة + فوليوم شرائي بيزيد {_grad:.1f}x + RSI {r} طالع + فوق EMA20/50 + مش ممتد\nإدارة (أخوات): بيع 25% عند هدف 1 وانقل الوقف على الدخول | بيع 50% عند هدف 2 | بيع 25% عند هدف 3 | مخاطرة 1-2% بس من رأس المال | لو خسرت صفقتين ورا بعض اقفل اليوم") and entries.append(base + '/USDT')
            continue
        peak = max(c[1] for c in cs[-96:]); trough = min(c[2] for c in cs[-96:])
        crash = (1 - trough / peak) * 100 if peak else 0
        trough_age = len(cs) - 1 - ([c[2] for c in cs].index(trough) if trough in [c[2] for c in cs] else 0)
        b_hi = max(c[1] for c in cs[-24:]); b_lo = min(c[2] for c in cs[-24:])
        e7 = ema(closes, 7); e25 = ema(closes, 25)
        vx = (sum(vols[-6:]) / 6) / ((sum(vols[-24:-6]) / 18) + 1e-9)
        base_ok = (crash >= 35 and trough_age >= 18 and b_lo and (b_hi / b_lo - 1) * 100 <= 38
                   and trough * 1.08 <= price <= trough * 1.85
                   and min(c[2] for c in cs[-12:]) >= min(c[2] for c in cs[-24:-12]) * 0.99
                   and e7 > e25 and 42 <= r <= 75 and vx >= 1.15
                   and (price / closes[-2] - 1) * 100 <= 12 if closes[-2] else False)
        if not base_ok:
            if _rng <= 0.04 and _grad > 1.2 and _higher_lows and _trend and r <= 68 and len(watch) < 5 and not _flow_watch_only:
                send(f"👀 [MONEY FLOW - WATCH] {base}/USDT | mexc\nالتقييم: {6+(1 if _grad>=1.8 else 0)}/10 | السعر: {fmt(price)} - RSI {r}\nالمعنى: تجميع بيتبني فوق EMA20/50، لسه مفيش تأكيد دخول - مش دخول دلوقتي") and watch.append(base + '/USDT')
            continue
        prior_hi = max(c[1] for c in cs[-27:-3])
        score = 7 + (1 if crash >= 50 else 0) + (1 if vx >= 1.6 else 0)
        if price > prior_hi * 1.005 and vx >= 1.4 and len(entries) < 20 and not danger(cs) and not _flow_watch_only:
            stop = min(c[2] for c in cs[-6:]) * 0.997; risk = price - stop
            if risk <= 0 or risk / price > 0.06: continue
            t1 = price + risk * 1.5; t2 = price + risk * 3; t3 = price + risk * 5
            send(f"💰 [MONEY FLOW - ENTRY] {base}/USDT | mexc\nالتقييم: {score}/10 | استراتيجية: Early Money Flow - تجميع بعد انهيار\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: انهيار {crash:.0f}% وبعده تجميع هادي + قيعان أعلى + كسر سقف القاعدة {fmt(prior_hi)} بإغلاق + فوليوم {vx:.1f}x على الهادي + RSI {r}\nإدارة (أخوات): بيع 25% عند هدف 1 وانقل الوقف على الدخول | بيع 50% عند هدف 2 | بيع 25% عند هدف 3 | مخاطرة 1-2% بس من رأس المال | لو خسرت صفقتين ورا بعض اقفل اليوم") and entries.append(base + '/USDT')
        elif len(watch) < 5 and not _flow_watch_only:
            send(f"👀 [MONEY FLOW - WATCH] {base}/USDT | mexc\nالتقييم: {score}/10 | السعر: {fmt(price)} - منطقة التجميع [{fmt(b_lo)}-{fmt(b_hi)}] - RSI {r}\nالمعنى: تجميع هادي بعد انهيار {crash:.0f}%، قيعان أعلى وEMA7 فوق EMA25، مستني كسر {fmt(b_hi)} - مش دخول دلوقتي") and watch.append(base + '/USDT')
    _emf_main_t = time.time() - _emf_t0
    _seen = {b for b, _ in cands}; _extra, _ = ranked(uni, 50000, 400); _base_checked = 0; _base_near = ''; _base_near_score = -1
    _base_list = [(b, i) for b, i in _extra if b not in _seen and b not in ('BTC', 'ETH') and -3 <= i.get('chg', 0) <= 9]
    _kt = time.time()
    try:
        from concurrent.futures import ThreadPoolExecutor as _TPE
        with _TPE(max_workers=8) as _ex:
            list(_ex.map(lambda b: get_klines(b + 'USDT', '60m', 120), [b for b, _ in _base_list]))
    except Exception as _e:
        print(f'[BASE-PREFETCH] فشل التوازي، هنكمل تسلسلي: {_e}', flush=True)
    _base_kline_t += time.time() - _kt; _base_kline_n += len(_base_list)
    for base, info in _base_list:
        cs = get_klines(base + 'USDT', '60m', 120)
        if len(cs) < 96: continue
        checked += 1; analyzed += 1; _base_checked += 1
        closes = [c[3] for c in cs]; vols = [c[4] for c in cs]; price = closes[-1]; r = rsi(closes)
        _b = cs[-78:-6]; _bhi = max(c[1] for c in _b); _blo = min(c[2] for c in _b)
        if not _blo: continue
        _vx = (sum(vols[-6:]) / 6) / ((sum(vols[-30:-6]) / 24) + 1e-9)
        _hl = min(c[2] for c in cs[-12:]) >= min(c[2] for c in cs[-36:-12]) * 0.995
        _conds = [('رينج قاعدة ضيق', (_bhi / _blo - 1) * 100 <= 14), ('قرب/كسر السقف', _bhi * 0.97 <= price <= _bhi * 1.04), ('قيعان أعلى', _hl), ('فوليوم بيصحى', 1.2 <= _vx <= 3.5), ('RSI مظبوط', 48 <= r <= 66), ('شمعة خضرا', cs[-1][3] > cs[-1][0])]
        _bs = sum(v for _, v in _conds); _miss = ' + '.join(k for k, v in _conds if not v) or ('كاملة ولسه مكسرتش السقف فعليا' if price < _bhi * 0.995 else 'كاملة وكاسرة السقف')
        if _bs > _base_near_score:
            _base_near_score = _bs
            _base_near = f"{base} {_bs}/6 رينج قاعدة {(_bhi/_blo-1)*100:.1f}% سعر/سقف {price/_bhi:.3f} فوليوم {_vx:.1f}x RSI {r} حالة: {_miss}"
        if (_bhi / _blo - 1) * 100 > 14: continue
        if _bhi * 0.995 <= price <= _bhi * 1.04 and _hl and 1.2 <= _vx <= 3.5 and 48 <= r <= 66 and cs[-1][3] > cs[-1][0]:
            stop = _bhi * 0.985; risk = price - stop
            if 0 < risk / price <= 0.035:
                t1 = price + risk * 1.5; t2 = price + risk * 3; t3 = price + risk * 5
                _bsent = send(f"🌱 [BASE BREAKOUT - ENTRY] {base}/USDT | mexc\nالتقييم: 8/10 | استراتيجية: كسر قاعدة ايام - نموذج LIGHT\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: قاعدة 3 ايام رينج {(_bhi/_blo-1)*100:.1f}% [{fmt(_blo)}-{fmt(_bhi)}] + كسر سقف القاعدة + قيعان أعلى + فوليوم بيصحى {_vx:.1f}x + RSI {r}\nإدارة (أخوات): بيع 25% عند هدف 1 وانقل الوقف على الدخول | بيع 50% عند هدف 2 | بيع 25% عند هدف 3 | مخاطرة 1-2% بس من رأس المال | لو خسرت صفقتين ورا بعض اقفل اليوم")
                if _bsent:
                    entries.append(base + '/USDT')
                    if _base_near.startswith(base + ' '): _base_near += ' | اتبعتت ENTRY'
                elif _base_near.startswith(base + ' '): _base_near += ' | متبعتتش: ' + (STATS.get('last_reason') or 'سبب مش متسجل')
    _base_t = time.time() - _emf_t0 - _emf_main_t
    _timing = f"تجميع {_emf_main_t:.1f}ث (شموع {_emf_kline_t:.1f}ث/{_emf_kline_n} طلب، حساب {_emf_main_t-_emf_kline_t:.1f}ث) | قاعدة {_base_t:.1f}ث (شموع {_base_kline_t:.1f}ث/{_base_kline_n} طلب، حساب {_base_t-_base_kline_t:.1f}ث)"
    print(f'MF DONE checked={checked} filtered={filtered} entries={len(entries)} watch={len(watch)} timing={_timing}', flush=True)
    return {'checked': checked, 'analyzed': analyzed, 'filtered': filtered, 'watchlist': watch, 'entries': entries, 'errors': 0, 'best': f'{best_sym} {best}/10', 'best_reason': best_reason, 'grad_checked': grad_checked, 'grad_near': grad_near, 'base_checked': _base_checked, 'base_near': _base_near, 'timing': _timing}

def run_pre_pump(uni):
    checked = 0; analyzed = 0; filtered = 0; watch = []; entries = []; note = btc_note(); near = []
    cands, filtered = ranked(uni, 100000, 200, start=100)
    try:
        from concurrent.futures import ThreadPoolExecutor as _TPE
        _jobs = [(b, iv) for b, _ in cands for iv in ('5m', '15m', '60m', '4h', '1d')]
        with _TPE(max_workers=8) as _ex:
            list(_ex.map(lambda j: get_klines(j[0] + 'USDT', j[1], 40), _jobs))
    except Exception as _e:
        print(f'[PRE] prefetch {_e}', flush=True)
    for base, info in cands:
        checked += 1
        cs5 = get_klines(base + 'USDT', '5m', 40); cs15 = get_klines(base + 'USDT', '15m', 40); cs1 = get_klines(base + 'USDT', '60m', 40); cs4 = get_klines(base + 'USDT', '4h', 40); csD = get_klines(base + 'USDT', '1d', 40)
        if not cs5 or not cs15 or not cs1 or not cs4 or not csD: continue
        a5 = analyze_tf(cs5); a15 = analyze_tf(cs15); a1 = analyze_tf(cs1); a4 = analyze_tf(cs4); aD = analyze_tf(csD)
        if not all([a5, a15, a1, a4, aD]): continue
        analyzed += 1
        g5 = a5['higher_lows'] and a5['vol'] > a5['avg_vol']
        g15 = a15['close'] > a15['ema20'] and 45 <= a15['rsi'] <= 65 and a15['green']
        g1 = a1['close'] > a1['ema50'] and a1['reject'] and a1['vol'] > a1['avg_vol']
        g4 = a4['close'] > a4['ema50'] and a4['higher_lows'] and a4['rsi'] < 70
        gD = aD['rsi'] < 70 and aD['close'] > aD['ema20']
        passed = sum([g5, g15, g1, g4, gD]); price = info['price']
        _d_lo = min(c[2] for c in csD[-14:]); _d_run = (price / _d_lo - 1) * 100 if _d_lo else 99
        if _d_run > 20: passed = min(passed, 2)
        if passed == 3: near.append(f'{base}:{passed}')
        if passed >= 4 and not danger(cs1) and len(entries) < 20:
            low1 = min(c[2] for c in cs1[-6:]); stop = low1 * 0.995; risk = price - stop
            if risk <= 0 or risk / price < 0.003 or risk / price > 0.04: continue
            _gates = [n for n, ok in [('5m تجميع', g5), ('15m ترند بدأ', g15), ('1h مشترين', g1), ('4h اتجاه معانا', g4), ('1D مش قمة', gD)] if ok]
            t1 = price + risk * 1.5; t2 = price + risk * 3; t3 = price + risk * 5
            send(f"🎯 [PRE-PUMP - ENTRY] {base}/USDT | mexc\nالتقييم: {4+passed}/10 | استراتيجية: Pre-Pump MTF - تحليل 5 فريمات\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: {' + '.join(_gates)} ({passed}/5 فريمات)\n{note}\nإدارة (أخوات): بيع 25% عند هدف 1 وانقل الوقف على الدخول | بيع 50% عند هدف 2 | بيع 25% عند هدف 3 | مخاطرة 1-2% بس من رأس المال | لو خسرت صفقتين ورا بعض اقفل اليوم") and entries.append(base + '/USDT')
        elif passed == 3 and g5 and g15 and len(watch) < 2 and not (a1['close'] < a1['ema20'] and a1['rsi'] < 42):
            _ok = [n for n, ok in [('5m تجميع', g5), ('15m ترند بدأ', g15), ('1h مشترين', g1), ('4h اتجاه معانا', g4), ('1D مش قمة', gD)] if ok]
            _no = [n for n, ok in [('5m تجميع', g5), ('15m ترند بدأ', g15), ('1h مشترين', g1), ('4h اتجاه معانا', g4), ('1D مش قمة', gD)] if not ok]
            send(f"👀 [PRE-PUMP - WATCH] {base}/USDT | mexc\nالفريمات المتفقة: {passed}/5 | السعر: {fmt(price)}\nاللي اتحقق: {' + '.join(_ok)}\nاللي ناقص: {' + '.join(_no)}\nالمعنى: الفريمات الصغيرة بدأت، مستني الكبيرة تأكد - متدخلش دلوقتي") and watch.append(base + '/USDT')
    print(f'PRE DONE checked={checked} filtered={filtered} entries={len(entries)} near3={near[:5]}', flush=True)
    return {'checked': checked, 'analyzed': analyzed, 'filtered': filtered, 'watchlist': watch, 'entries': entries, 'errors': 0}

def run_gainers(uni):
    checked = 0; analyzed = 0; filtered = 0; watch = []; entries = []; _over = 0; _under = 0; _liq = 0
    _grad_n = 0; _spike_n = 0; _near = ''; _near_score = -1
    # الاختيار بأول الحركة مش بأعلى سيولة: اللي بيبدأ يتحرك سيولته لسه قليلة
    _pool = [(k, v) for k, v in uni.items() if not is_bad(k) and float(v.get('vol') or 0) >= 150000 and 2.0 <= v.get('chg', 0) <= 18.0]
    _pool.sort(key=lambda x: -x[1].get('chg', 0))
    # تجميع قبل الشمعة: لسه ما اتحركتش، بنبص على الأعلى سيولة منها
    _acc = [(k, v) for k, v in uni.items() if not is_bad(k) and float(v.get('vol') or 0) >= 300000 and -3.0 <= v.get('chg', 0) < 2.0]
    _acc.sort(key=lambda x: -float(x[1].get('vol') or 0))
    _seen = {k for k, v in _pool[:60]}
    cands = _pool[:60] + [(k, v) for k, v in _acc[:40] if k not in _seen]
    filtered = len(uni) - len(cands)
    for base, info in cands:
        checked += 1
        chg = info.get('chg', 0)
        vol24 = float(info.get('vol') or 0)
        cs = get_klines(base + 'USDT', '60m', 50)
        if len(cs) < 30: continue
        analyzed += 1
        closes = [c[3] for c in cs]; vols = [c[4] for c in cs]; price = closes[-1]
        e20 = ema(closes, 20); e50 = ema(closes, 50); r = rsi(closes)
        avg_vol = sum(vols[-25:-1]) / 24 if len(vols) >= 25 else (sum(vols[:-1]) / max(len(vols) - 1, 1))
        vol_ratio = vols[-1] / (avg_vol + 1e-9)
        prev_vol_ratio = vols[-2] / (avg_vol + 1e-9) if len(vols) >= 2 else 0.0
        vol_accel = (sum(vols[-3:]) / 3) / ((sum(vols[-9:-3]) / 6) + 1e-9) if len(vols) >= 9 else 1.0
        prior_hi = max(c[1] for c in cs[-25:-1])
        chg_1h = (closes[-1] / closes[-2] - 1) * 100 if len(closes) >= 2 and closes[-2] else 0
        chg_4h = (closes[-1] / closes[-5] - 1) * 100 if len(closes) >= 5 and closes[-5] else 0
        green_candle = cs[-1][3] > cs[-1][0]
        higher_lows = min(c[2] for c in cs[-6:-1]) >= min(c[2] for c in cs[-12:-6]) * 0.995
        liq_ok = vol24 >= 150000
        # زحف شمعة شمعة: حركة متوزعة، مش شمعة واحدة عاملة كل الصعود
        _last6 = cs[-6:]
        _gains = [((c[3] / c[0] - 1) * 100 if c[0] else 0) for c in _last6]
        _green6 = sum(1 for g in _gains if g > 0)
        _max_candle = max(_gains) if _gains else 0
        _move6 = (closes[-1] / closes[-7] - 1) * 100 if len(closes) >= 7 and closes[-7] else 0
        _lows_up = min(c[2] for c in cs[-3:]) >= min(c[2] for c in cs[-6:-3]) * 0.998
        gradual = (_green6 >= 4 and _max_candle <= 4.0 and _lows_up
                   and 2.0 <= _move6 <= 14.0 and _max_candle <= max(_move6 * 0.45, 2.0))
        one_candle = _max_candle > 5.0 or (_move6 > 3.0 and _max_candle > _move6 * 0.6)
        # تجميع قبل الشمعة: رينج ضيق، سعر لازق في سقفه، فوليوم بيزيد بهدوء
        _rng_hi = max(c[1] for c in cs[-12:]); _rng_lo = min(c[2] for c in cs[-12:])
        _rng_pct = ((_rng_hi / _rng_lo - 1) * 100) if _rng_lo else 99
        accum = (chg < 2.0 and _rng_pct <= 6.0 and price >= _rng_hi * 0.975
                 and vol_accel >= 1.3 and 48 <= r <= 65 and higher_lows and not one_candle)
        vol_sustained = (vol_ratio >= 1.8 and (prev_vol_ratio >= 1.1 or vol_accel >= 1.25))
        vol_watch_ok = (vol_ratio >= 1.4 and vol_accel >= 1.15)
        breakout_now = liq_ok and gradual and not one_candle and vol_sustained and price >= prior_hi * 0.998 and green_candle and 52 <= r <= 73 and price > e20 and chg_4h >= 1.5
        # دخول الزحف نفسه حتى قبل كسر القمة، طالما بيتحرك كل شمعة
        creep_entry = liq_ok and gradual and not one_candle and price > e20 and 50 <= r <= 68 and vol_accel >= 1.15 and price >= prior_hi * 0.97
        pre_breakout = liq_ok and gradual and not one_candle and vol_watch_ok and price >= prior_hi * 0.975 and higher_lows and 48 <= r <= 70 and chg_1h >= 0.3
        if gradual: _grad_n += 1
        if one_candle: _spike_n += 1
        _sc = (_green6 + (2 if _lows_up else 0) + (2 if gradual else 0) + (1 if vol_accel >= 1.15 else 0)
               + (1 if price >= prior_hi * 0.97 else 0) - (3 if one_candle else 0))
        if _sc > _near_score and not one_candle:
            _miss = []
            if _green6 < 4: _miss.append(f'خضرا {_green6}/6')
            if not _lows_up: _miss.append('قيعان مش طالعة')
            if _move6 < 2.0: _miss.append(f'حركة 6س {_move6:.1f}% قليلة')
            if _move6 > 14: _miss.append(f'حركة 6س {_move6:.1f}% كتير')
            if vol_accel < 1.15: _miss.append(f'تسارع فوليوم {vol_accel:.2f}x')
            if price < prior_hi * 0.97: _miss.append(f'بعيدة عن القمة {price/prior_hi:.3f}')
            if not (52 <= r <= 68): _miss.append(f'RSI {r}')
            if price <= e20: _miss.append('تحت EMA20')
            if chg < 2.0 and _rng_pct > 6.0: _miss.append(f'رينج {_rng_pct:.1f}% واسع')
            _near_score = _sc
            _near = f"{base} خضرا {_green6}/6 حركة6س {_move6:.1f}% اكبر شمعة {_max_candle:.1f}% فوليوم تسارع {vol_accel:.2f}x RSI {r} ناقص: {', '.join(_miss) if _miss else 'كاملة'}"
        if (breakout_now or creep_entry) and danger(cs):
            _near = f"{base} زحف كامل واتمنع: فحص خطر (امتداد/ذيل رفض) حركة6س {_move6:.1f}% RSI {r}"
        elif (breakout_now or creep_entry) and len(entries) < 20:
            _stops = [s for s in (prior_hi * 0.985, min(c[2] for c in cs[-2:]) * 0.997, e20 * 0.995) if s < price]
            stop = max(_stops) if _stops else price * 0.97
            if price - stop < price * 0.008: stop = price * 0.992
            risk = price - stop
            if risk <= 0 or risk / price > 0.05:
                _near = f"{base} زحف كامل واتمنع: الوقف بعيد {risk/price*100:.1f}% حركة6س {_move6:.1f}% RSI {r}"
                continue
            t1 = price + risk * 1.5; t2 = price + risk * 3; t3 = price + risk * 5
            score = 7.5 + (0.5 if vol24 >= 2000000 else 0.0) + (0.5 if vol_ratio >= 2.8 else 0.0) + (0.5 if vol_accel >= 1.5 else 0.0) + (0.5 if e20 > e50 else 0.0)
            score = min(score, 10.0)
            _sent = send(f"🚀 [GAINERS - ENTRY] {base}/USDT | mexc\nالتقييم: {score:.1f}/10 | استراتيجية: Gainers Breakout (بداية انطلاق + تأكيد سيولة)\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: 24h +{chg:.1f}% (6h +{_move6:.1f}% على {_green6} شموع خضرا، اكبر شمعة {_max_candle:.1f}%) + سيولة ${vol24/1e6:.2f}M + قمة {fmt(prior_hi)} + فوليوم {vol_ratio:.1f}x (تسارع {vol_accel:.1f}x) + RSI {r}\nإدارة (أخوات): بيع 25% عند هدف 1 وانقل الوقف على الدخول | بيع 50% عند هدف 2 | بيع 25% عند هدف 3 | مخاطرة 1-2% بس من رأس المال | لو خسرت صفقتين ورا بعض اقفل اليوم")
            if _sent: entries.append(base + '/USDT')
            else: _near = f"{base} زحف كامل واتمنع في الإرسال: تكرار/تعارض/تهدئة وقف"
        elif (pre_breakout or accum) and len(watch) < 5:
            _kind = 'تجميع قبل الشمعة' if accum and not pre_breakout else 'زحف قرب القمة'
            _sent = send(f"👀 [GAINERS - WATCH] {base}/USDT | mexc\nالتقييم: 6.5/10 | {_kind} | السعر: {fmt(price)} - 24h +{chg:.1f}% | رينج 12س {_rng_pct:.1f}% وسعر/سقف {price/_rng_hi:.3f} | سيولة ${vol24/1e6:.2f}M - فوليوم {vol_ratio:.1f}x (تسارع {vol_accel:.1f}x) - RSI {r}\nالمعنى: {'لسه ما اتحركتش، رينج ضيق وفوليوم بيزيد والسعر لازق في السقف، دي اللي ممكن تطير في شمعة ونتابعها قبل ما تحصل' if accum and not pre_breakout else 'بتزحف شمعة شمعة وقربت من القمة، ننتظر إغلاق تأكيدي فوقها'}")
            if _sent: watch.append(base + '/USDT')
    print(f'GAINERS DONE checked={checked} entries={len(entries)} watch={len(watch)}', flush=True)
    return {'checked': checked, 'analyzed': analyzed, 'filtered': filtered, 'watchlist': watch, 'entries': entries, 'errors': 0, 'over': _over, 'under': _under, 'liq': _liq, 'grad_n': _grad_n, 'spike_n': _spike_n, 'near': _near}

def run_catalyst(uni):
    checked = 0; analyzed = 0; filtered = 0; watch = []; entries = []; best = 0; best_sym = ''; best_reason = ''; fresh = 0
    cands, filtered = ranked(uni, 250000, 200)
    for base, info in cands:
        checked += 1
        cs = get_klines(base + 'USDT', '60m', 60)
        if len(cs) < 40: continue
        analyzed += 1
        vols = [c[4] for c in cs]; closes = [c[3] for c in cs]; price = closes[-1]
        avg_vol = sum(vols[-31:-7]) / 24; spike = vols[-1] / avg_vol if avg_vol > 0 else 0
        r = rsi(closes); e25 = ema(closes, 25)
        _chg1h = (closes[-1] - closes[-2]) / closes[-2] * 100 if closes[-2] else 0
        _chg4h = (closes[-1] / closes[-5] - 1) * 100 if len(closes) >= 5 and closes[-5] else 0
        prior_hi = max(c[1] for c in cs[-25:-1])
        prev_close = closes[-2] if len(closes) >= 2 else 0
        if spike >= 1.5:
            _cs15 = get_klines(base + 'USDT', '15m', 32); fresh += 1 if len(_cs15) >= 24 else 0
        if spike > best:
            best = spike; best_sym = base
            _why = []
            if spike < 2.0: _why.append(f"فوليوم {spike:.1f}x اقل من 2x للمراقبة")
            if _chg1h >= 2.0: _why.append(f"السعر اتحرك {_chg1h:.1f}% في ساعة - مش تجميع هادي")
            if _chg4h > 6.0: _why.append(f"صعود 4س {_chg4h:.1f}% - موجة متأخرة")
            if price < prior_hi * 0.98: _why.append(f"السعر {fmt(price)} لسه بعيد تحت قمة 24س {fmt(prior_hi)}")
            if r > 68: _why.append(f"RSI {r} عالي")
            if price <= prior_hi: _why.append("لسه مكسرش قمة 24س عشان ENTRY")
            if danger(cs): _why.append("خطر امتداد/ذيل رفض")
            if price > e25 * 1.05: _why.append("ممتد فوق EMA25 اكتر من 5%")
            best_reason = "متبعتتش عشان: " + " + ".join(_why) if _why else "كانت مؤهلة واتبعتت او اتمنعت بالتكرار"
        if spike >= 2.0 and _chg1h < 2.0 and prior_hi * 0.98 <= price <= prior_hi and r <= 68 and len(watch) < 3:
            send(f"📰 [CATALYST - WATCH] {base}/USDT | mexc\nالتقييم: 7/10 | السعر: {fmt(price)} - فوليوم {spike:.1f}x والسعر لسه تحت قمة 24 ساعة {fmt(prior_hi)}\nالمعنى: في حد بيجمع قبل الكسر، مستني إغلاق فوق {fmt(prior_hi)} - متدخلش دلوقتي") and watch.append(base + '/USDT')
            continue
        if spike < 1.5 or _chg1h < 1.0: continue
        bad = danger(cs)
        clean = (not bad and price > prior_hi and r <= 68 and price <= e25 * 1.05 and _chg4h <= 6.0)
        if clean and len(entries) < 20:
            _gate = None
            if not PROOF.get('ok'): _gate = 'داتا الأسعار مفيهاش إجماع التشغيلة دي'
            elif BTC_RSI15[0] is not None and BTC_RSI15[0] >= 72: _gate = f"BTC سخن RSI {BTC_RSI15[0]} على 15د - مطاردة كسر خطرة"
            elif spike < 3.0 and r >= 64: _gate = f'فوليوم {spike:.1f}x بس و RSI {r} - استنى إعادة اختبار {fmt(prior_hi)}'
            elif prev_close <= prior_hi * 0.998: _gate = f'أول شمعة كسر بس لسه من غير تثبيت فوق {fmt(prior_hi)}'
            if _gate:
                send(f"📰 [CATALYST - WATCH] {base}/USDT | okx\nالتقييم: 7/10 | السعر: {fmt(price)} - اتنزلت من ENTRY: {_gate}\nالتفاصيل: كسر قمة 24 ساعة {fmt(prior_hi)} + فوليوم {spike:.1f}x + RSI {r} - متدخلش دلوقتي") and watch.append(base + '/USDT')
                continue
            score = 8 if spike >= 3.5 else 7
            stop = min(c[2] for c in cs[-4:]) * 0.997; risk = price - stop
            if risk <= 0 or risk / price > 0.06: continue
            t1 = price + risk * 1.5; t2 = price + risk * 3; t3 = price + risk * 5
            send(f"📰 [CATALYST - ENTRY] {base}/USDT | mexc\nالتقييم: {score}/10 | استراتيجية: Catalyst - كسر نضيف\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(stop)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nالتفاصيل: كسر قمة 24 ساعة {fmt(prior_hi)} بإغلاق مؤكد + فوليوم {spike:.1f}x + 4h +{_chg4h:.1f}% + RSI {r} + مش ممتد\nإدارة (أخوات): بيع 25% عند هدف 1 وانقل الوقف على الدخول | بيع 50% عند هدف 2 | بيع 25% عند هدف 3 | مخاطرة 1-2% بس من رأس المال | لو خسرت صفقتين ورا بعض اقفل اليوم") and entries.append(base + '/USDT')
    print(f'CAT DONE checked={checked} filtered={filtered} entries={len(entries)} watch={len(watch)}', flush=True)
    return {'checked': checked, 'analyzed': analyzed, 'filtered': filtered, 'watchlist': watch, 'entries': entries, 'errors': 0, 'best': f'{best_sym} فوليوم {best:.1f}x', 'best_reason': best_reason, 'fresh': fresh}



def register_shadow(strat, sym, price, inval, target):
    # تتبع ظل لاستراتيجيات الرصد: نسجل المراقبة ونتابع نتيجتها من غير دخول حقيقي
    try:
        sh = TRACKER.setdefault('shadow', [])
        if any(x.get('sym') == sym and x.get('strat') == strat and x.get('status') == 'OPEN' for x in sh):
            return
        sh.append({'sym': sym, 'strat': strat, 'ts': int(time.time()), 'price': float(price),
                   'inval': float(inval), 'target': float(target), 'status': 'OPEN',
                   'mfe': 0.0, 'mae': 0.0, 'last_check_ts': int(time.time())})
        TRACKER['shadow'] = sh[-120:]
        save_tracker()
    except Exception:
        pass

def update_shadow(uni):
    sh = TRACKER.get('shadow', [])
    print(f'[SHADOW] loaded={len(sh)}', flush=True)
    if not sh: return
    now = int(time.time()); changed = False
    for rec in sh:
        if rec.get('status') != 'OPEN': continue
        sym = rec.get('sym'); entry = float(rec.get('price') or 0)
        inval = float(rec.get('inval') or 0); target = float(rec.get('target') or 0)
        _since = int(rec.get('last_check_ts') or rec.get('ts') or now)
        _n = min(192, max(5, (now - _since) // 900 + 2))
        cs = get_klines(str(sym) + 'USDT', '15m', int(_n)) if sym else []
        _px = float((uni.get(sym) or {}).get('price') or 0)
        if entry > 0 and _px > 0:
            rec['mfe'] = max(float(rec.get('mfe') or 0), (_px / entry - 1) * 100)
            rec['mae'] = min(float(rec.get('mae') or 0), (_px / entry - 1) * 100)
        print(f'[SHADOW-UPD] {sym} candles={len(cs)} px={_px} entry={entry} inval={inval} target={target} mae={rec.get("mae")} mfe={rec.get("mfe")}', flush=True)
        rec['last_check_ts'] = now; changed = True
        for _i, (o, h, l, c, v) in enumerate(cs):
            if now - (len(cs) - _i) * 900 < int(rec.get('ts') or now): continue  # قبل التسجيل
            if entry > 0:
                rec['mfe'] = max(float(rec.get('mfe') or 0), (h / entry - 1) * 100)
                rec['mae'] = min(float(rec.get('mae') or 0), (l / entry - 1) * 100)
            _t_hit = bool(target and h >= target); _i_hit = bool(inval and l <= inval)
            if _t_hit and _i_hit:
                if abs(o - inval) <= abs(o - target): _t_hit = False
                else: _i_hit = False
            _risk = entry - inval
            if _t_hit:
                rec['status'] = 'WIN'; rec['closed_ts'] = now
                rec['r'] = round((target - entry) / _risk, 2) if _risk > 0 else 0.0; break
            if _i_hit:
                rec['status'] = 'LOSS'; rec['closed_ts'] = now; rec['r'] = -1.0; break
        if rec.get('status') == 'OPEN' and _px > 0:
            # حسم بالسعر الحي لو الشموع ما جتش أو اللمسة في الشمعة الجارية
            _risk = entry - inval
            if target and _px >= target:
                rec['status'] = 'WIN'; rec['closed_ts'] = now
                rec['r'] = round((target - entry) / _risk, 2) if _risk > 0 else 0.0
            elif inval and _px <= inval:
                rec['status'] = 'LOSS'; rec['closed_ts'] = now; rec['r'] = -1.0
        if rec.get('status') == 'OPEN' and entry > 0 and inval and inval < entry:
            # حسم احتياطي من الحركة المسجلة نفسها لو الأدنى عدى مسافة المخاطرة
            if float(rec.get('mae') or 0) <= -((entry - inval) / entry * 100):
                rec['status'] = 'LOSS'; rec['closed_ts'] = now; rec['r'] = -1.0
            elif target and float(rec.get('mfe') or 0) >= ((target - entry) / entry * 100):
                _risk = entry - inval
                rec['status'] = 'WIN'; rec['closed_ts'] = now
                rec['r'] = round((target - entry) / _risk, 2) if _risk > 0 else 0.0
        if rec.get('status') == 'OPEN' and now - int(rec.get('ts') or now) > 48 * 3600:
            rec['status'] = 'EXPIRED'; rec['closed_ts'] = now
    if changed: save_tracker()

def shadow_summary():
    sh = TRACKER.get('shadow', [])
    if not sh: return 'تتبع ظل الرصد: لسه مفيش حالات'
    parts = []
    for strat in ('SMC', 'WYCKOFF', 'RETEST'):
        rows = [x for x in sh if x.get('strat') == strat]
        if not rows: continue
        win = sum(1 for x in rows if x.get('status') == 'WIN')
        loss = sum(1 for x in rows if x.get('status') == 'LOSS')
        exp = sum(1 for x in rows if x.get('status') == 'EXPIRED')
        opn = sum(1 for x in rows if x.get('status') == 'OPEN')
        closed = win + loss
        rate = f"{win / closed * 100:.0f}%" if closed else 'لسه'
        _mfe = [float(x.get('mfe') or 0) for x in rows if x.get('status') != 'OPEN']
        _avg = f" | متوسط اعلى صعود {sum(_mfe) / len(_mfe):+.1f}%" if _mfe else ''
        _rs = []
        for x in rows:
            if x.get('status') not in ('WIN', 'LOSS'): continue
            _e = float(x.get('price') or 0); _iv = float(x.get('inval') or 0); _tg = float(x.get('target') or 0)
            _r = float(x['r']) if x.get('r') is not None else (((_tg - _e) / (_e - _iv)) if x.get('status') == 'WIN' and _e > _iv else -1.0)
            _fee_r = (0.002 * _e / (_e - _iv)) if _e > _iv else 0.0
            _rs.append(_r - _fee_r)
        _exp_s = f" | توقع صافي {sum(_rs) / len(_rs):+.2f}R بعد رسوم تقريبية" if _rs else ''
        parts.append(f"{strat}: {len(rows)} حالة (نجحت {win} | فشلت {loss} | انتهت {exp} | شغالة {opn} | نسبة {rate}{_avg}{_exp_s})")
        _names = []
        for x in rows:
            _s = x.get('sym'); _mfe = float(x.get('mfe') or 0); _mae = float(x.get('mae') or 0)
            if x.get('status') == 'WIN': _names.append(f"✅ {_s} اعلى +{_mfe:.1f}%")
            elif x.get('status') == 'LOSS': _names.append(f"❌ {_s} اعلى +{_mfe:.1f}% قبل الفشل")
            elif x.get('status') == 'EXPIRED': _names.append(f"⌛ {_s} اعلى +{_mfe:.1f}%")
            else: _names.append(f"🟢 {_s} شغالة اعلى +{_mfe:.1f}% ادنى {_mae:.1f}%")
        if _names: parts.append('  ' + ' | '.join(_names))
    return 'تتبع ظل الرصد:\n' + '\n'.join(parts) if parts else 'تتبع ظل الرصد: لسه مفيش حالات'

def run_smc(uni):
    # SMC مرحلة 1: رصد فقط. سويب قاع + استرجاع + CHoCH على 15د = WATCH صامتة، مفيش ENTRY
    checked = 0; analyzed = 0; watch = []; entries = []
    best = ''; best_reason = 'مفيش سويب قاع مسترجع في المرشحين'
    cands, filtered = ranked(uni, 250000, 71)
    for base, info in cands:
        if not (-10.0 <= info.get('chg', 0) <= 4.0):
            continue  # SMC انعكاس: عملة نازلة او هادية، مش مطاردة صاعدة
        checked += 1
        cs = get_klines(base + 'USDT', '15m', 96)
        if len(cs) < 64: continue
        analyzed += 1
        closes = [c[3] for c in cs]; price = closes[-1]
        if price <= 0: continue
        # قاع السيولة: اقل قاع قبل آخر 8 شموع (ساعتين)
        _prior = cs[-40:-8]
        _plow = min(c[2] for c in _prior)
        # شمعة السويب: نزلت تحت القاع وقفلت فوقه (استرجاع)
        _sw = None
        for i in range(len(cs) - 8, len(cs)):
            o, h, l, c, v = cs[i]
            rng = h - l
            if l < _plow * 0.999 and c > _plow and rng > 0 and (min(o, c) - l) / rng >= 0.35:
                _sw = i
        if _sw is None: continue
        _sw_low = cs[_sw][2]
        # اخر قمة صغيرة قبل السويب: كسرها لفوق = CHoCH
        _minor_hi = max(c[1] for c in cs[max(0, _sw - 6):_sw + 1])
        _choch = None
        for i in range(_sw + 1, len(cs)):
            o, h, l, c, v = cs[i]
            if c > _minor_hi and c > o and (c - o) / o * 100 >= 0.30:
                _choch = i; break
        if _choch is None:
            if not best:
                best = base; best_reason = f'سويب قاع {fmt(_sw_low)} واسترجاع، لسه مفيش CHoCH فوق {fmt(_minor_hi)}'
            continue
        # Displacement: جسم وفوليوم شمعة الكسر
        o, h, l, c, v = cs[_choch]
        _avg_v = sum(x[4] for x in cs[_choch - 20:_choch]) / 20 if _choch >= 20 else v
        _vx = v / _avg_v if _avg_v > 0 else 0
        _body = (c - o) / o * 100
        # Order Block: اخر شمعة هابطة قبل شمعة الكسر
        _ob = None
        for i in range(_choch - 1, max(0, _choch - 6) - 1, -1):
            if cs[i][3] < cs[i][0]:
                _ob = (cs[i][2], cs[i][1]); break
        # FVG: فجوة بين قمة الشمعة اللي قبل الكسر وقاع اللي بعدها
        _fvg = None
        if _choch + 1 < len(cs) and cs[_choch - 1][1] < cs[_choch + 1][2]:
            _fvg = (cs[_choch - 1][1], cs[_choch + 1][2])
        r = rsi(closes[:_choch])  # RSI قبل الكسر، بعده بيبقى سخن طبيعي
        _ext = (price / _sw_low - 1) * 100 if _sw_low else 99
        score = 6
        if _vx >= 1.5: score += 1
        if _body >= 0.6: score += 1
        if _fvg: score += 1
        if r <= 60: score += 1
        if r > 72 or _ext > 4.0:
            if not best:
                best = base; best_reason = f'CHoCH حصل بس ممتد {_ext:.1f}% فوق قاع السويب وRSI {r} - مطاردة'
            continue
        # سيولة 1H: قيعان متساوية اتلمست مرتين على الأقل قبل السويب
        _cs1h = get_klines(base + 'USDT', '60m', 72)
        _eq_lows = sum(1 for c in _cs1h[-48:-2] if c[2] <= _plow * 1.003) if len(_cs1h) >= 50 else 0
        _liq1h = _eq_lows >= 2
        if _liq1h: score += 1
        # تدفق شرائي تقريبي من موقع القفلة داخل الشمعة مرجح بالفوليوم (بديل مؤقت عن CVD)
        _flow = 0.0; _flow_v = 0.0
        for _fc in cs[_sw:_choch + 1]:
            if _fc[1] > _fc[2]:
                _flow += _fc[4] * (2 * _fc[3] - _fc[1] - _fc[2]) / (_fc[1] - _fc[2]); _flow_v += _fc[4]
        _flow_ratio = _flow / _flow_v if _flow_v > 0 else 0.0
        if _flow_ratio >= 0.25: score += 1
        score = min(10, score)
        _mf_s = f"سيولة 1H قيعان متساوية x{_eq_lows}" if _liq1h else 'سيولة 15د بس'
        _mf_s += f" + تدفق شرائي تقريبي {_flow_ratio:+.2f}"
        _zone = _fvg or _ob
        _zone_s = f'{fmt(_zone[0])}-{fmt(_zone[1])}' if _zone else 'مش واضحة'
        _zone_name = 'FVG' if _fvg else 'Order Block'
        if len(watch) < 5:
            send(f"🧩 [SMC - WATCH] {base}/USDT | mexc\nالتقييم: {score}/10 | السعر: {fmt(price)} - سويب قاع {fmt(_sw_low)} واسترجاع + CHoCH فوق {fmt(_minor_hi)} على 15د\nمنطقة الرجوع ({_zone_name}): {_zone_s} | الابطال: قفلة 15د تحت {fmt(_sw_low)}\nالتفاصيل: شمعة كسر جسم {_body:.2f}% وفوليوم {_vx:.1f}x + RSI {r} + فوق قاع السويب {_ext:.1f}% بس + {_mf_s}\nالمعنى: مرحلة رصد بس، مستني رجوع للمنطقة وتأكيد - متدخلش دلوقتي") and (watch.append(base + '/USDT'), register_shadow('SMC', base, price, _sw_low, price + 2 * (price - _sw_low)))
    print(f'SMC DONE checked={checked} analyzed={analyzed} watch={len(watch)}', flush=True)
    return {'checked': checked, 'analyzed': analyzed, 'filtered': filtered, 'watchlist': watch, 'entries': entries, 'errors': 0, 'best': best, 'best_reason': best_reason}


def run_retest(uni):
    # Breakout + Retest ظل فقط: كسر سقف 48 ساعة على 1H ثم رجوع يلمس المستوى ويقفل فوقه
    checked = 0; analyzed = 0; watch = []; entries = []
    best = ''; best_reason = 'مفيش كسر حديث مستني ريتست'
    cands, filtered = ranked(uni, 250000, 150)
    for base, info in cands:
        if not (-2.0 <= info.get('chg', 0) <= 12.0):
            continue
        checked += 1
        cs = get_klines(base + 'USDT', '60m', 96)
        if len(cs) < 72: continue
        analyzed += 1
        price = cs[-1][3]
        if price <= 0: continue
        _level = max(c[1] for c in cs[-54:-6])
        _bo = None
        for i in range(len(cs) - 6, len(cs)):
            o, h, l, c, v = cs[i]
            _avg_v = sum(x[4] for x in cs[i - 20:i]) / 20 if i >= 20 else v
            if c > _level * 1.001 and c > o and _avg_v > 0 and v >= 1.3 * _avg_v:
                _bo = i; break
        if _bo is None: continue
        _rt = None
        for i in range(_bo + 1, len(cs)):
            o, h, l, c, v = cs[i]
            if l <= _level * 1.005 and c > _level and c > o:
                _rt = i; break
        if _rt is None:
            if not best:
                best = base; best_reason = f'كسرت {fmt(_level)} بفوليوم ولسه مرجعتش تختبره'
            continue
        if price > _level * 1.02: continue
        _inval = min(cs[_rt][2], _level * 0.995)
        _risk = price - _inval
        if _risk <= 0 or _risk / price > 0.03: continue
        if len(watch) < 5:
            send(f"🔁 [RETEST - WATCH] {base}/USDT | mexc\nالسعر: {fmt(price)} - كسر سقف {fmt(_level)} بفوليوم ورجع اختبره وقفل فوقه على ساعة\nالابطال: قفلة ساعة تحت {fmt(_inval)}\nالمعنى: رصد ظل بس للمقارنة بالدخول المباشر - متدخلش دلوقتي") and (watch.append(base + '/USDT'), register_shadow('RETEST', base, price, _inval, price + 2 * _risk))
    print(f'RETEST DONE checked={checked} analyzed={analyzed} watch={len(watch)}', flush=True)
    return {'checked': checked, 'analyzed': analyzed, 'filtered': filtered, 'watchlist': watch, 'entries': entries, 'errors': 0, 'best': best, 'best_reason': best_reason}

def run_wyckoff(uni):
    # Wyckoff Spring رصد فقط: قاعدة ساعة + كسر كاذب تحت الدعم واسترجاع + SOS فوق نص القاعدة
    checked = 0; analyzed = 0; watch = []; entries = []
    best = ''; best_reason = 'مفيش Spring في المرشحين'
    cands, filtered = ranked(uni, 250000, 71)
    for base, info in cands:
        if not (-8.0 <= info.get('chg', 0) <= 6.0):
            continue
        checked += 1
        cs = get_klines(base + 'USDT', '60m', 84)
        if len(cs) < 72: continue
        analyzed += 1
        closes = [c[3] for c in cs]; price = closes[-1]
        if price <= 0: continue
        _base_cs = cs[-60:-12]  # قاعدة 48 ساعة قبل آخر 12 ساعة
        _sup = min(c[2] for c in _base_cs); _res = max(c[1] for c in _base_cs)
        if _sup <= 0: continue
        _width = (_res / _sup - 1) * 100
        if not (4.0 <= _width <= 16.0): continue
        _touches = sum(1 for c in _base_cs if c[2] <= _sup * 1.01)
        if _touches < 2: continue
        # Spring: قاع تحت الدعم 0.2-2.5% وقفلة راجعة فوق الدعم
        _spring = None
        for i in range(len(cs) - 12, len(cs)):
            o, h, l, c, v = cs[i]
            _dip = (_sup - l) / _sup * 100
            if 0.2 <= _dip <= 2.5 and c > _sup:
                _spring = i
        if _spring is None: continue
        _sp_low = cs[_spring][2]
        _mid = (_sup + _res) / 2
        # SOS: قفلة ساعة فوق نص القاعدة بعد الـSpring، أو اختبار ثانوي بقاع اعلى
        _sos = any(cs[i][3] > _mid and cs[i][3] > cs[i][0] for i in range(_spring + 1, len(cs)))
        _after = cs[_spring + 1:]
        _retest = bool(_after) and min(c[2] for c in _after) > _sp_low and price > _sup
        if not (_sos or _retest):
            if not best:
                best = base; best_reason = f'Spring تحت دعم {fmt(_sup)} واسترجاع، لسه مفيش SOS فوق {fmt(_mid)}'
            continue
        _avg_v = sum(x[4] for x in cs[-36:-12]) / 24
        _vx = (sum(x[4] for x in cs[_spring:]) / max(1, len(cs) - _spring)) / _avg_v if _avg_v > 0 else 0
        r = rsi(closes)
        _ext = (price / _sup - 1) * 100
        if r > 70 or _ext > 6.0 or price >= _res:
            if not best:
                best = base; best_reason = f'Spring حصل بس السعر ممتد {_ext:.1f}% فوق الدعم وRSI {r} - مطاردة'
            continue
        score = 6
        if _sos: score += 1
        if _vx >= 1.3: score += 1
        if _touches >= 3: score += 1
        if r <= 58: score += 1
        if len(watch) < 5:
            send(f"🌊 [WYCKOFF SPRING - WATCH] {base}/USDT | mexc\nالتقييم: {score}/10 | السعر: {fmt(price)} - قاعدة { _width:.1f}% دعم {fmt(_sup)} اتلمس {_touches} مرات وسقف {fmt(_res)}\nSpring: كسر كاذب لقاع {fmt(_sp_low)} واسترجاع فوق الدعم + {'SOS فوق نص القاعدة ' + fmt(_mid) if _sos else 'اختبار ثانوي بقاع اعلى'}\nالتفاصيل: فوليوم {_vx:.1f}x + RSI {r} + فوق الدعم {_ext:.1f}% بس | الابطال: قفلة ساعة تحت {fmt(_sp_low)}\nالمعنى: مرحلة رصد بس، مستني تأكيد وكسر السقف - متدخلش دلوقتي") and (watch.append(base + '/USDT'), register_shadow('WYCKOFF', base, price, _sp_low, _res))
    print(f'WYCKOFF DONE checked={checked} analyzed={analyzed} watch={len(watch)}', flush=True)
    return {'checked': checked, 'analyzed': analyzed, 'filtered': filtered, 'watchlist': watch, 'entries': entries, 'errors': 0, 'best': best, 'best_reason': best_reason}

def get_macro():
    try:
        d = requests.get('https://api.alternative.me/fng/?limit=1', timeout=8).json().get('data', [{}])[0]
        fng = int(d.get('value', 0)); txt = 'خوف شديد - حذر' if fng < 20 else 'خوف' if fng < 40 else 'محايد' if fng < 60 else 'طمع'
        fng_s = f"Fear & Greed {fng} {txt}"
    except Exception:
        fng_s = 'Fear & Greed غير متاح'
    try:
        d = requests.get('https://api.coingecko.com/api/v3/global', timeout=8).json().get('data', {}).get('market_cap_percentage', {})
        _dom = float(d.get('btc', 0) or 0); dom_s = f"BTC Dominance {_dom:.1f}% محايد" if _dom > 0 else 'BTC Dominance غير متاح'
    except Exception:
        dom_s = 'BTC Dominance غير متاح'
    return f"{fng_s} | {dom_s} | ETF:N/A | Liq:N/A"

def btc_analyze():
    cs = get_klines('BTCUSDT', '15m', 96)
    if len(cs) < 64: return 'بيانات BTC 15m مش كفاية', None
    closes = [c[3] for c in cs]; price = closes[-1]; r = rsi(closes)
    base = cs[-17:-1]; b_hi = max(c[1] for c in base); b_lo = min(c[2] for c in base)
    vol_now = sum(c[4] for c in cs[-4:]) / 4; vol_old = sum(c[4] for c in cs[-36:-4]) / 32
    vx = vol_now / vol_old if vol_old else 0
    e25 = ema(closes, 25); rng = (b_hi - b_lo) / price * 100 if price else 99
    chg4 = (price / closes[-17] - 1) * 100 if closes[-17] else 0
    if price > b_hi and vx >= 1.5 and price > e25:
        s = f"كسر قاعدة 4 ساعات لفوق {b_hi:.0f} بفوليوم {vx:.1f}x - السوق بيتحرك لفوق، العملات هتتسحب معاه"
        return s, ('WATCH', f"₿ [BTC - WATCH] BTC/USDT | mexc\nالتقييم: 8/10 | BTC كسر قاعدة لفوق\nالسعر: {price:.0f} | سقف القاعدة: {b_hi:.0f} | قاع السويب: {b_lo:.0f}\nالتفاصيل: قاعدة 4 ساعات رينج {rng:.1f}% + كسر بإغلاق 15 دقيقة + فوليوم {vx:.1f}x + فوق EMA25 + RSI {r}\nالمعنى: دي حركة السوق نفسه، العملات اللي عندها قاعدة هتطلع معاه - راقب إشارات العملات، ومتطاردش BTC وRSI سخن")
    if rng <= 1.6 and price >= b_lo + (b_hi - b_lo) * 0.5 and r <= 58:
        s = f"بيجمع في قاعدة {b_lo:.0f}-{b_hi:.0f} رينج {rng:.1f}% - مستني كسر {b_hi:.0f}"
        return s, ('WATCH', f"₿ [BTC - WATCH] BTC/USDT | mexc\nالتقييم: 7/10 | BTC بيجمع عند قاع\nالسعر: {price:.0f} | القاعدة: {b_lo:.0f}-{b_hi:.0f}\nالتفاصيل: رينج {rng:.1f}% في 4 ساعات + RSI {r} + فوليوم {vx:.1f}x\nالمعنى: لو كسر {b_hi:.0f} بإغلاق وفوليوم، العملات هتتحرك معاه - استعد ومتدخلش قبل الكسر")
    _hi64 = max(c[1] for c in cs[-64:]); _pos = (price - b_lo) / (b_hi - b_lo) * 100 if b_hi > b_lo else 50
    if price < b_lo:
        return f"كسر قاع الرينج {b_lo:.0f} لتحت، دلوقتي {price:.0f} وتحت EMA25", None
    if _hi64 > price * 1.015 and price < e25:
        return f"كسر لفوق واترفض، رجع {price:.0f} تحت EMA25 وقرب قاع الرينج {_pos:.0f}%", None
    if chg4 <= -1.2 and price < e25:
        return f"هابط {chg4:.1f}% في 4 ساعات وتحت EMA25 - العملات هتتضغط", None
    if r >= 72:
        return f"سخن RSI {r} على 15 دقيقة بعد طلعة - مطاردة العملات هنا خطرة", None
    return f"عرضي {price:.0f}، قاعدة {b_lo:.0f}-{b_hi:.0f}، RSI {r}", None

def main():
    print('START SCAN v11.3 FINAL SINGLE-FILE', flush=True)
    t0 = time.time(); load_tracker(); SENT.clear(); VETO_SEEN.clear(); VETOED_SYMS.clear()
    STATS.clear(); STATS.update({'entries': [], 'watchlist': [], 'blocked': [], 'vetoed': []})
    ENTRY_COUNT[0] = 0; ENTRY_RECORDS.clear()
    fetch_proof_prices()
    uni = get_tickers(); UNI_CHG.clear(); UNI_CHG.update({k: v.get('chg', 0) for k, v in uni.items()})
    _btc_cs = get_klines('BTCUSDT', '60m', 30)
    if len(_btc_cs) >= 3:
        _btc_1h = (_btc_cs[-1][3] / _btc_cs[-2][3] - 1) * 100; _btc_3h = (_btc_cs[-1][3] / _btc_cs[-4][3] - 1) * 100
        BTC_OK[0] = True
        print(f'BTC INFO 1h={_btc_1h:.2f}% 3h={_btc_3h:.2f}%', flush=True)
    else:
        BTC_OK[0] = True
    _b15 = get_klines('BTCUSDT', '15m', 60); BTC_RSI15[0] = rsi([c[3] for c in _b15]) if len(_b15) >= 20 else None
    _bs, _balert = btc_analyze(); BTC_STATE[0] = _bs
    if _balert: send(_balert[1])
    results = {}
    for name, fn in [('REV', run_reversal), ('ET', run_early_trend), ('MF', run_money_flow), ('PRE', run_pre_pump), ('CAT', run_catalyst), ('SMC', run_smc), ('WYK', run_wyckoff), ('RET', run_retest), ('GAIN', run_gainers)]:
        ts = time.time()
        try:
            res = fn(uni) or {}; res['duration_s'] = round(time.time() - ts, 2); results[name] = res
        except Exception as e:
            traceback.print_exc()
            try:
                res = fn(uni) or {}; res['duration_s'] = round(time.time() - ts, 1); res['error'] = f'وقعت اول مرة ({e}) واشتغلت في الاعادة'; results[name] = res
            except Exception as e2:
                traceback.print_exc()
                results[name] = {'checked': 0, 'filtered': 0, 'watchlist': [], 'entries': [], 'errors': 1, 'duration_s': round(time.time() - ts, 1), 'error': f'{type(e2).__name__}: {e2}'}

    def _adj_score(rec):
        msg = rec.get('msg', '').split('BTC دلوقتي')[0]; adj = rec.get('score', 0.0); notes = []
        me = re.search(r'دخول:\s*([0-9.]+)', msg); ms = re.search(r'تحت\s*([0-9.]+)', msg)
        if me and ms and float(me.group(1)):
            risk = (float(me.group(1)) - float(ms.group(1))) / float(me.group(1)) * 100
            if risk > 4: adj -= 1.5; notes.append(f'وقف واسع {risk:.1f}%')
            elif risk > 3.5: adj -= 0.8; notes.append(f'وقف {risk:.1f}%')
            elif risk < 2: adj += 0.5; notes.append(f'وقف ضيق {risk:.1f}%')
        mr = re.search(r'RSI\s*(?:برد\s*)?([0-9.]+)', msg)
        if mr:
            r = float(mr.group(1))
            if r >= 70: adj -= 1.5; notes.append(f'RSI سخن {r:.0f}')
            elif r >= 65: adj -= 0.7; notes.append(f'RSI {r:.0f}')
            elif 48 <= r <= 60: adj += 0.4; notes.append(f'RSI مظبوط {r:.0f}')
        mv = re.search(r'فوليوم (?:6س/24س|بيصحى)\s*([0-9.]+)x', msg)
        if mv:
            v = float(mv.group(1))
            if v < 0.8: adj -= 2.0; notes.append(f'فوليوم ميت {v:.1f}x')
            elif v < 1.1: adj -= 0.8; notes.append(f'فوليوم ضعيف {v:.1f}x')
            elif v >= 1.5: adj += 0.5; notes.append(f'فوليوم {v:.1f}x')
        mrun = re.search(r'فوق قاع 4 ايام\s*([0-9.]+)%', msg)
        if mrun:
            run = float(mrun.group(1))
            if run > 10: adj -= 1.5; notes.append(f'طلعت {run:.1f}% من القاع')
            elif run > 7: adj -= 0.7; notes.append(f'فوق القاع {run:.1f}%')
            elif run <= 4: adj += 0.4; notes.append(f'لسه بدري {run:.1f}%')
        mb = re.search(r'تقوية \+([0-9.]+): ([^\n]+)', msg)
        if mb: adj += float(mb.group(1)); notes.append('تقوية ' + mb.group(2))
        rec['adj'] = round(adj, 1); rec['rank_notes'] = ' + '.join(notes)
        return rec['adj']

    ranked_entries = sorted([r for r in ENTRY_RECORDS if r.get('sym') not in VETOED_SYMS], key=lambda x: (-_adj_score(x), x.get('sym', '')))
    # فحص حداثة قبل الارسال: الفحص بياخد دقايق، لو السعر نزل تحت الوقف او هبط 1.5% عن الدخول تتلغي
    _fresh_entries = []
    for _rec in ranked_entries:
        _me = re.search(r'دخول:\s*([0-9.]+)', _rec.get('msg', ''))
        _ms = re.search(r'تحت\s*([0-9.]+)', _rec.get('msg', ''))
        _entry = float(_me.group(1)) if _me else 0
        _stop = float(_ms.group(1)) if _ms else 0
        _cs = get_klines(str(_rec.get('sym')) + 'USDT', '15m', 3)
        _px = float(_cs[-1][3]) if _cs else 0
        if _px > 0 and _entry > 0 and ((_stop and _px <= _stop * 1.002) or _px < _entry * 0.985):
            _reason = f'السعر نزل لـ{fmt(_px)} قبل الارسال (دخول {fmt(_entry)} ووقف {fmt(_stop)}) - اشارة باظت اثناء الفحص'
            STATS['vetoed'].append(f"{_rec.get('sym')}/USDT اتلغت [{_rec.get('strat', '')}]: {_reason}")
            TRACKER.setdefault('vetoes', []).append({'sym': _rec.get('sym'), 'reason': _reason, 'ts': int(time.time())})
            print(f"[FRESHNESS-VETO] {_rec.get('sym')} px={_px} entry={_entry} stop={_stop}", flush=True)
            continue
        _fresh_entries.append(_rec)
    ranked_entries = _fresh_entries
    delivered_entries = []
    for idx, rec in enumerate(ranked_entries, start=1):
        emsg = f"🏅 ترتيب الدخول: #{idx} من {len(ranked_entries)} (تقييم {rec.get('score',0.0):.1f} | ترتيب فعلي {rec.get('adj',0):.1f} | {rec.get('rank_notes','')})\n" + rec['msg']
        if _deliver_telegram(emsg, to_channel=True):
            delivered_entries.append(rec)
            ENTRY_COUNT[0] += 1
            STATS['entries'].append(rec['head'])
            if rec.get('key'):
                STATE[rec['key']] = time.time()
            record_tracked_signal('ENTRY', rec['msg'])
            time.sleep(0.6)
    if delivered_entries:
        save_state()

    rev = results.get('REV', {}); et = results.get('ET', {}); mf = results.get('MF', {}); pp = results.get('PRE', {}); cat = results.get('CAT', {})
    gain = results.get('GAIN', {}); smc = results.get('SMC', {}); wyk = results.get('WYK', {}); ret = results.get('RET', {})
    total = time.time() - t0
    _src = f"المصدر: {_os.environ.get('GITHUB_REPOSITORY','مش GitHub')} | فرع: {_os.environ.get('GITHUB_REF_NAME','-')} | workflow: {_os.environ.get('GITHUB_WORKFLOW','-')} | تشغيل: {_os.environ.get('GITHUB_RUN_ID','-')} | حدث: {_os.environ.get('GITHUB_EVENT_NAME','-')}"
    report = f"⏱️ مدة الفحص الكلي: {total:.0f} ثانية - v11.13 SHADOW-MAE (Pre-Pump 5 فريمات)\n{_src}\n\nتقرير تشخيص شموع OKX (احتياطي KuCoin/Bitget/MEXC) + تيكرز MEXC/Bitget - ملف واحد\n\n"
    report += f"--- REVERSAL | كما هو دون تغيير ---\nمرشحة للفحص: {rev.get('checked',0)} | اتحلل فعلا بشموع كاملة: {rev.get('analyzed',0)} | المدة: {rev.get('duration_s','?')}ث | اتخطى قبل الفحص (مش عملات/فوليوم قليل): {rev.get('filtered',0)}\nمفيش نمط سويب + رفض 1H: {rev.get('fail_1h',0)} من اللي اتحلل (طبيعي - النمط نادر) | مفيش شموع كفاية: {rev.get('no_data',0)}\nدخول ENTRY: {len(rev.get('entries',[]))} | مراقبة WATCH: {len(rev.get('watchlist',[]))}" + (f"\n⚠️ خطأ: {rev['error']}" if rev.get('error') else '') + "\n\n"
    report += f"--- EARLY TREND | مستقل ---\nمرشحة للفحص: {et.get('checked',0)} | اتحلل فعلا: {et.get('analyzed',0)} | المدة: {et.get('duration_s','?')}ث | اتخطى قبل الفحص (مش عملات/فوليوم قليل): {et.get('filtered',0)}\nأخطاء: {et.get('errors',0)}\nمراقبة جديدة WATCH: {len(et.get('watchlist',[]))}\nدخول جديد ENTRY: {len(et.get('entries',[]))} | اقرب عملة: {et.get('best','-')} {et.get('best_reason','')}\n\n"
    report += f"WATCH أسماؤها بتظهر في آخر التقرير للتأكيد - من غير رسالة لوحدها\n\n--- EARLY MONEY FLOW | مستقل (بدون BTC/ETH) ---\nمرشحة للفحص: {mf.get('checked',0)} | اتحلل فعلا: {mf.get('analyzed',0)} | المدة: {mf.get('duration_s','?')}ث | اتخطى قبل الفحص (مش عملات/فوليوم قليل): {mf.get('filtered',0)}\nدخول جديد ENTRY: {len(mf.get('entries',[]))}\nمراقبة WATCH جديدة: {len(mf.get('watchlist',[]))} | اقرب بداية تجميع: {mf.get('best','-')} {mf.get('best_reason','')}\nزحف بدري: اتفحص 15د {mf.get('grad_checked',0)} عملة | اقرب زحف: {mf.get('grad_near','مفيش مرشح زحف')}\nقاعدة LIGHT: اتفحص {mf.get('base_checked',0)} عملة بره الكبار | اقرب قاعدة: {mf.get('base_near') or 'مفيش'}\nوقت EMF من جوه: {mf.get('timing','مش متسجل')}\n\n"
    report += f"--- PRE-PUMP | مستقل - تحليل 5 فريمات مش نسبة ---\nمرشحة للفحص: {pp.get('checked',0)} | اتحلل فعلا: {pp.get('analyzed',0)} | المدة: {pp.get('duration_s','?')}ث\nاتخطى قبل الفحص (مش عملات/فوليوم قليل): {pp.get('filtered',0)}\nدخول جديد ENTRY: {len(pp.get('entries',[]))} | مراقبة WATCH: {len(pp.get('watchlist',[]))}\n\n"
    report += f"--- CATALYST | مستقل ---\nمرشحة للفحص: {cat.get('checked',0)} | اتحلل فعلا: {cat.get('analyzed',0)} | المدة: {cat.get('duration_s','?')}ث\nاتخطى قبل الفحص (مش عملات/فوليوم قليل): {cat.get('filtered',0)}\nدخول جديد ENTRY: {len(cat.get('entries',[]))} | مراقبة WATCH: {len(cat.get('watchlist',[]))} | اعلى فوليوم مفاجئ: {cat.get('best','-')} {cat.get('best_reason','')} | اتفحص 15د فريش {cat.get('fresh',0)} عملة فوليومها عالي\n\n"
    _maxchg = max([v.get('chg', 0) for k, v in uni.items() if not is_bad(k) and v['vol'] >= 250000], default=0)
    report += f"--- GAINERS | زحف شمعة شمعة + تجميع قبل الشمعة، الشمعة الواحدة مرفوضة ---\nاتفحص: {gain.get('checked',0)} | اتحلل فعلا: {gain.get('analyzed',0)} | بتزحف فعلا: {gain.get('grad_n',0)} | اترفضت شمعة واحدة: {gain.get('spike_n',0)}\nدخول جديد ENTRY: {len(gain.get('entries',[]))} | مراقبة WATCH: {len(gain.get('watchlist',[]))} | اقرب حالة: {gain.get('near') or 'مفيش'} | اعلى صعود 24h بفوليوم كفاية: {_maxchg:.1f}%\n\n"
    report += f"--- SMC | مرحلة 1 رصد فقط - سويب + CHoCH على 15د، مفيش ENTRY ---\nمرشحة للفحص: {smc.get('checked',0)} | اتحلل فعلا: {smc.get('analyzed',0)} | المدة: {smc.get('duration_s','?')}ث\nمراقبة WATCH جديدة: {len(smc.get('watchlist',[]))} | اقرب حالة: {smc.get('best') or 'لا يوجد'} {smc.get('best_reason','')}\n\n"
    report += f"--- WYCKOFF | رصد فقط - Spring + SOS على ساعة، مفيش ENTRY ---\nمرشحة للفحص: {wyk.get('checked',0)} | اتحلل فعلا: {wyk.get('analyzed',0)} | المدة: {wyk.get('duration_s','?')}ث\nمراقبة WATCH جديدة: {len(wyk.get('watchlist',[]))} | اقرب حالة: {wyk.get('best') or 'لا يوجد'} {wyk.get('best_reason','')}\n\n"
    report += f"--- RETEST | رصد ظل فقط - كسر + إعادة اختبار على ساعة، مفيش ENTRY ---\nمرشحة للفحص: {ret.get('checked',0)} | اتحلل فعلا: {ret.get('analyzed',0)} | المدة: {ret.get('duration_s','?')}ث\nمراقبة WATCH جديدة: {len(ret.get('watchlist',[]))} | اقرب حالة: {ret.get('best') or 'لا يوجد'} {ret.get('best_reason','')}\n\n"
    report += shadow_summary() + "\n\n"
    report += f"MACRO: BTC {BTC_STATE[0]} | {get_macro()}\n"
    _wn = STATS.get('watchlist', [])
    _w_syms = []
    for _x in _wn:
        _m = re.search(r'\b([A-Z0-9]+/USDT)\b', _x)
        _s = _m.group(1) if _m else _x
        if _s in ('BTC/USDT', 'ETH/USDT'): continue
        if _s not in _w_syms: _w_syms.append(_s)
    report += "WATCH: " + (', '.join(_w_syms) if _w_syms else 'لا يوجد') + "\n"
    report += "ENTRY: " + (', '.join(STATS['entries']) if STATS['entries'] else 'لا يوجد') + "\n"
    _vt = STATS.get('vetoed', [])
    _v_syms = []
    for _vx in _vt:
        _vm = re.search(r'\b([A-Z0-9]{1,10})/USDT\b', _vx)
        _vs = _vm.group(1) if _vm else _vx.split('/')[0]
        if _vs not in _v_syms: _v_syms.append(_vs)
    report += "VETO: " + (f"{len(_v_syms)} (" + ', '.join(_v_syms) + ")" if _v_syms else "0") + "\n"
    _tracker_line = update_and_summarize_tracker(uni)
    _veto_top = STATS.get('vetoed', [])[:3]
    _vb = []
    for x in _veto_top:
        _r = x.split(']: ', 1)[-1]
        _r = re.sub(r'مقاومة قديمة ([0-9.]+) اتلمست (\d+) مرات فوق السعر ([0-9.]+)% ولسه متكسرتش بقفلة ساعة', r'مقاومة \1 (+\3%، \2 لمسات)', _r)
        if _r not in _vb: _vb.append(_r)
    _veto_brief = ' | '.join(_vb) if _vb else 'لا يوجد إلغاء'
    _shot_near = ', '.join(x for x in [et.get('best', '').strip(), re.split(r' (?:ناقص|حالة):', mf.get('base_near', ''))[0].strip(), cat.get('best', '').strip()] if x and not x.startswith('-'))
    _entry_cnt = len(delivered_entries)
    _watch_cnt = len(STATS.get('watchlist', []))
    _verdict = ('مراقبة فقط' if (_entry_cnt == 0 and _watch_cnt >= 5) else ('انتظار/حذر' if _entry_cnt == 0 else f'مراجعة {_entry_cnt} دخول'))
    _proof_tag = 'إجماع 5/5' if PROOF.get('ok') else 'إجماع ناقص'
    report += f"خلاصة: {_verdict} ({_proof_tag}) | أقرب: {_shot_near or '-'} | منع: {_veto_brief}\n"
    report += f"تتبع: {_tracker_line}\n"
    if delivered_entries:
        rank_lines = "\n".join(
            f"{i}. {r['sym']} — فعلي {r.get('adj',0):.1f} (خام {r['score']:.1f}) {r.get('rank_notes','')} ({r['strat']})"
            for i, r in enumerate(delivered_entries, start=1)
        )
        report += f"ترتيب الدخول (الأفضل للأسوأ):\n{rank_lines}\n"
    _cov = []
    for _nm, _r in [('REVERSAL', rev), ('EARLY TREND', et), ('MONEY FLOW', mf), ('PRE-PUMP', pp), ('CATALYST', cat), ('GAINERS', gain), ('SMC', smc), ('WYCKOFF', wyk)]:
        _chk = _r.get('checked', 0) or 0; _an = _r.get('analyzed', 0) or 0
        if _chk >= 10 and _an < _chk * 0.8: _cov.append(f"{_nm} اتحلل {_an}/{_chk}")
    if _cov:
        report += "⚠️ تحذير تغطية ناقصة: " + " | ".join(_cov) + "\n"
    _chunk = ''
    for _ln in report.splitlines():
        if _chunk and len(_chunk) + len(_ln) + 1 > 3500:
            print('[REPORT-SENT]', _deliver_telegram(_chunk), flush=True); time.sleep(0.5); _chunk = _ln
        else:
            _chunk = (_chunk + '\n' + _ln) if _chunk else _ln
    if _chunk:
        print('[REPORT-SENT]', _deliver_telegram(_chunk), flush=True)
    time.sleep(0.5)
    send_tracking_message(uni)

if __name__ == '__main__':
    main()
