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
            r = requests.post(f'https://api.telegram.org/bot{TOKEN}/sendMessage', json={'chat_id': _chat, 'text': msg[:4000]}, timeout=12)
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
    if b in {'JGGL', 'EGL1'}: return True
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
        g.append(max(d, 0)); l.append(max(-d, 0))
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
                    raw_chg = float(t.get('priceChangePercent') or 0)
                    uni[base]['chg'] = raw_chg * 100.0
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
        c1 = get_klines(base + 'USDT', '60m', 96)
        c4 = get_klines(base + 'USDT', '4h', 60)
        if len(c1) < 72 or len(c4) < 30 or len(c15) < 30: return None
        price = c1[-1][3]
        cl1 = [c[3] for c in c1]; cl4 = [c[3] for c in c4]; cl15 = [c[3] for c in c15]
        r1 = rsi(cl1); r15 = rsi(cl15)
        # فيتو رفض المقاومة v11.14: منطقة مقاومة 3 ايام، مش قمة 24 ساعة بس
        seg = c1[-75:-3]
        hi72 = max(c[1] for c in seg)
        zone_lo = hi72 * 0.99
        broke = max(c[3] for c in c1[-3:]) > hi72
        touches = 0; _in_zone = False
        for c in seg:
            if c[1] >= zone_lo:
                if not _in_zone: touches += 1; _in_zone = True
            elif c[1] < zone_lo * 0.997:
                _in_zone = False
        dist_zone = (zone_lo / price - 1) * 100 if price else 99
        is_breakout = any(x in head for x in ('BASE BREAKOUT', 'CATALYST', 'GAINERS'))
        if not broke and touches >= 2 and 0 <= dist_zone <= 2.0 and not (is_breakout and price >= hi72 * 0.995):
            return f'مقاومة اترفضت {fmt(zone_lo)}-{fmt(hi72)} اتلمست {touches} مرات والسعر تحتها {dist_zone:.1f}% - مفيش شراء لحد قفلة ساعة فوق {fmt(hi72)}'
        # رفض حديث: لمس المقاومة في اخر 12 ساعة ونزل وعمل قمة اقل
        recent = c1[-12:]
        peak_i = max(range(len(recent)), key=lambda i: recent[i][1])
        peak = recent[peak_i][1]
        if not broke and peak >= hi72 * 0.99 and peak_i < len(recent) - 2:
            drop = (peak - price) / peak * 100 if peak else 0
            lower_high = max(c[1] for c in recent[peak_i + 1:]) < peak * 0.998
            if drop > 0.8 and lower_high:
                return f'رفض مقاومة {fmt(peak)} ونزول {drop:.1f}% وقمة اقل بعدها - مفيش شراء لحد قفلة ساعة فوق {fmt(peak)}'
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
                TRACKER = {'entries': data.get('entries', []), 'watches': data.get('watches', []), 'vetoes': [x for x in data.get('vetoes', []) if (now - x.get('ts', 0)) <= 24 * 3600], 'shadow': data.get('shadow', [])}
    except Exception as e:
        print('[TRACKER-LOAD]', e, flush=True)

def save_tracker():
    try:
        _atomic_json_dump(TRACKER_FILE, TRACKER)
    except Exception as e:
        print('[TRACKER-SAVE]', e, flush=True)

def _dedup_vetoes_24h(now):
    seen = set(); uniq = []
    for x in TRACKER.get('vetoes', []):
        if (now - x.get('ts', now)) > 24 * 3600:
            continue
        sym = str(x.get('sym', '')).strip().upper()
        rsn = str(x.get('reason', '')).split(' اتلمست ')[0][:40]
        key = (sym, rsn)
        if sym and key not in seen:
            seen.add(key); uniq.append(x)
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
    return {'sym': m_sym.group(1), 'strat': (m_head.group(1).strip() if m_head else 'ENTRY'), 'entry': _f(m_ent), 'stop': _f(m_sl), 't1': _f(m_t1), 't2': _f(m_t2), 't3': _f(m_t3), 'ts': int(time.time()), 'status': 'OPEN'}

def _has_active_conflict(sym, now_ts=None):
    sym_u = str(sym or '').strip().upper()
    if not sym_u:
        return False
    now_ts = int(now_ts or time.time())
    for x in TRACKER.get('entries', []):
        if str(x.get('sym', '')).strip().upper() != sym_u:
            continue
        st = str(x.get('status', 'OPEN')).upper()
        if st in ('OPEN', 'TP1', 'TP2'):
            return True
        if st == 'SL':
            _closed = int(x.get('closed_ts') or 0)
            if _closed and now_ts - _closed < 24 * 3600:
                return True
            _e = float(x.get('entry') or 0); _s = float(x.get('stop') or 0); _px = float(x.get('exit_price') or 0)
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
            rec['status'] = 'DONE'; rec['final_tp'] = 3; rec['done_reason'] = 'جابت أهدافها كاملة'; changed = True
        st = rec.get('status', 'OPEN')
        if st in ('OPEN', 'TP1', 'TP2'):
            sym = rec.get('sym'); info = uni.get(sym)
            px = float(info.get('price') or 0) if info else 0.0
            entry_px = float(rec.get('entry') or 0)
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
                    if _cts < _entry_ts: continue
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
                            rec['close_reason'] = f'SL level={sl} lo15={_lo}'; changed = True
                            events.append(('SL', sym, rec.get('strat', 'ENTRY'), entry_px, sl, (sl - entry_px) / entry_px * 100.0, dict(rec)))
                        else:
                            rec['status'] = 'DONE'; rec['final_tp'] = _lvl
                            rec['done_reason'] = ('جابت هدف وارتدت للدخول' if _lvl == 1 else 'جابت هدفين وارتدت للدخول')
                            rec['closed_ts'] = _cts + 900; rec['exit_price'] = entry_px; changed = True
                            events.append((f'DONE{_lvl}', sym, rec.get('strat', 'ENTRY'), entry_px, entry_px, 0.0, dict(rec)))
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
                    rec['close_reason'] = f'TP{_nl} live px={px} level={_next_tp}'; changed = True
                    events.append((f'TP{_nl}', sym, rec.get('strat', 'ENTRY'), entry_px, _next_tp, (_next_tp - entry_px) / entry_px * 100.0, dict(rec)))
        st = rec.get('status', 'OPEN')
        if st == 'OPEN': open_cnt += 1
        elif st.startswith('TP'): tp1_cnt += 1
        elif st == 'DONE': done_cnt += 1
        elif st == 'SL': sl_cnt += 1
        elif st == 'EXPIRED': exp_cnt += 1
    if changed:
        save_tracker()
    for ev_st, sym, strat, entry_px, px, pnl_pct, _rec in events:
        _t1 = _rec.get('t1'); _t2 = _rec.get('t2'); _t3 = _rec.get('t3'); _sl = _rec.get('stop')
        _hit = int(ev_st[2:]) if ev_st.startswith('TP') else (int(ev_st[4:]) if ev_st.startswith('DONE') else 0)
        _targets = '\n'.join([f"{'✅' if i <= _hit else '⬜'} هدف {i}: {fmt(v)}" for i, v in ((1, _t1), (2, _t2), (3, _t3)) if v])
        _times = (f"وقت الدخول: {_fmt_ts(_rec.get('ts'))}\nوقت الحسم: {_fmt_ts(_rec.get('closed_ts') or now)}\nقعدت شغالة: {_fmt_duration(_rec.get('ts'), _rec.get('closed_ts') or now)}")
        if ev_st.startswith('TP'):
            msg = (f"✅ [صفقة نجحت - {ev_st}] {sym}/USDT\nالاستراتيجية: {strat}\nدخول: {fmt(entry_px)}\nوقف: قفلة ساعة تحت {fmt(_sl)}\n{_targets}\nسعر الوصول: {fmt(px)} | الربح: +{pnl_pct:.2f}%\n{_times}\nالحالة: ضربت {ev_st} — التزم بإدارة الأرباح ونقل الوقف")
        elif ev_st == 'SL':
            msg = (f"🛑 [صفقة ضربت وقف - SL] {sym}/USDT\nالاستراتيجية: {strat}\nدخول: {fmt(entry_px)}\nوقف: قفلة ساعة تحت {fmt(_sl)}\n{_targets}\nسعر الخروج: {fmt(px)} | الخسارة: {pnl_pct:.2f}%\n{_times}\nالحالة: خرجت على الوقف — راجع حد الخسارة اليومي")
        elif ev_st.startswith('DONE'):
            _lvl_txt = 'هدف وارتداد للدخول' if ev_st == 'DONE1' else 'هدفين وارتداد للدخول'
            _done_txt = 'جابت هدف' if ev_st == 'DONE1' else 'جابت هدفين'
            msg = (f"🏁 [صفقة اتقفلت - {_lvl_txt}] {sym}/USDT\nالاستراتيجية: {strat}\nدخول: {fmt(entry_px)}\n{_targets}\n{_times}\nالحالة: {_done_txt} والسعر رجع للدخول (الوقف كان اتنقل للدخول)، الصفقة ناجحة ومنتهية وخرجت من المراقبة")
        else:
            msg = (f"⌛ [صفقة منتهية - 48h] {sym}/USDT\nالاستراتيجية: {strat}\nدخول: {fmt(entry_px)}\n{_times}\nالحالة: انتهت صلاحية التتبع بعد 48 ساعة")
        _deliver_telegram(msg, to_channel=(ev_st.startswith('TP') or ev_st == 'SL' or ev_st.startswith('DONE')))
        time.sleep(0.5)
    recent_w = [x.get('sym') for x in TRACKER['watches'] if (now - x.get('ts', now)) <= 6 * 3600]
    uniq_w = []
    for s in recent_w:
        if s and s not in uniq_w: uniq_w.append(s)
    closed = done_cnt + sl_cnt
    win_rate = f"{(done_cnt / closed) * 100:.0f}%" if closed > 0 else "—"
    veto_cnt = len(_dedup_vetoes_24h(now))
    return (f"ENTRY محفوظة: {len(TRACKER['entries'])} (مفتوح {open_cnt} | هدف ولسه شغالة {tp1_cnt} | مقفولة ناجحة {done_cnt} | وقف {sl_cnt} | منتهي {exp_cnt} | نسبة نجاح مقفولة {win_rate}) | WATCH آخر 6س: {', '.join(uniq_w[:8]) if uniq_w else 'لا يوجد'} | ملغاة 24س (فريدة): {veto_cnt}")

def tracker_summary_line():
    now = int(time.time())
    open_cnt = sum(1 for r in TRACKER['entries'] if r.get('status', 'OPEN') == 'OPEN')
    tp_cnt = sum(1 for r in TRACKER['entries'] if str(r.get('status', '')).startswith('TP'))
    done_cnt = sum(1 for r in TRACKER['entries'] if r.get('status') == 'DONE')
    sl_cnt = sum(1 for r in TRACKER['entries'] if r.get('status') == 'SL')
    exp_cnt = sum(1 for r in TRACKER['entries'] if r.get('status') == 'EXPIRED')
    closed = done_cnt + sl_cnt
    win_rate = f"{done_cnt / closed * 100:.0f}%" if closed else '—'
    recent_w = [x.get('sym') for x in TRACKER.get('watches', []) if (now - x.get('ts', now)) <= 6 * 3600]
    uniq_w = []
    for s in reversed(recent_w):
        if s and s not in uniq_w: uniq_w.append(s)
    veto_cnt = len(_dedup_vetoes_24h(now))
    return (f"ENTRY محفوظة: {len(TRACKER['entries'])} (مفتوح {open_cnt} | هدف ولسه شغالة {tp_cnt} | مقفولة ناجحة {done_cnt} | وقف {sl_cnt} | منتهي {exp_cnt} | نسبة نجاح مقفولة {win_rate}) | WATCH آخر 6س: {', '.join(uniq_w[:8]) if uniq_w else 'لا يوجد'} | ملغاة 24س (فريدة): {veto_cnt}")

def send_tracking_message(uni):
    now = int(time.time())
    groups = {'OPEN': [], 'TP': [], 'SL': [], 'DONE': [], 'EXPIRED': [], 'OTHER': []}
    _stats = {}; sym_count = {}; open_count = {}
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
            _ft = int(rec.get('final_tp') or 3); _w = 0.0
            for _k, _wt in ((1, 0.50), (2, 0.25), (3, 0.25)):
                _tv = float(rec.get(f't{_k}') or 0)
                if _k <= _ft and _tv > entry: _w += _wt * (_tv - entry) / entry * 100.0
            if _w > 0: pnl = _w
        dup = f" ⚠️×{open_count[sym]}" if st == 'OPEN' and open_count.get(sym, 0) > 1 else ""
        _strat = str(rec.get('strat', '')).replace(' - ENTRY', '')
        _strat = {'EARLY TREND': 'ترند بدري', 'MONEY FLOW': 'تدفق', 'PRE-PUMP': 'بري بامب', 'CATALYST': 'كاتاليست', 'GAINERS': 'جينرز', 'BASE BREAKOUT': 'قاعدة', 'زحف بدري': 'زحف', 'REVERSAL': 'ريفيرسال'}.get(_strat, _strat)
        if _strat.startswith('GAINERS'): _strat = 'جينرز'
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
    closed_n = len(groups['DONE']) + len(groups['SL'])
    win = f"{len(groups['DONE']) / closed_n * 100:.0f}%" if closed_n else '—'
    parts = [f"📋 تتبع الإشارات بالأسماء | {len(TRACKER['entries'])} سجل / {len(sym_count)} عملة | نسبة نجاح مقفولة {win} | ملغاة 24س (فريدة) {veto_cnt}"]
    parts.append("\n🔬 تشخيص كل استراتيجية (هدف كلي=نشط+مقفول ناجح | محسوم=مقفول ناجح+وقف):")
    for _name, _s in sorted(_stats.items(), key=lambda kv: -kv[1]['n']):
        _res = _s['done'] + _s['sl']
        _wr = f"{_s['done'] / _res * 100:.0f}%" if _res else '—'
        _risk = sum(_s['risk']) / len(_s['risk']) if _s['risk'] else 0
        _rew = sum(_s['rew']) / len(_s['rew']) if _s['rew'] else 0
        _age = sum(_s['age']) / len(_s['age']) if _s['age'] else 0
        parts.append(f"{_name}: دخول {_s['n']} | هدف كلي {_s['tp'] + _s['done']} (نشط {_s['tp']} مقفول ناجح {_s['done']}) | وقف {_s['sl']} | مفتوح {_s['open']} | نجاح مقفول {_wr} ({_res}) | وقف متوسط {_risk:.1f}% | هدف1 متوسط +{_rew:.1f}% | عمر المفتوح {_age:.1f} يوم")
    for title, key in [('🟢 مفتوحة (السعر = الدخول)', 'OPEN'), ('✅ ضربت هدف ولسه شغالة', 'TP'), ('🏁 مقفولة خلصت', 'DONE'), ('🛑 ضربت وقف', 'SL'), ('⌛ منتهية', 'EXPIRED')] + ([('❓ حالة مش معروفة', 'OTHER')] if groups.get('OTHER') else []):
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
    try:
        cs = get_klines(base + 'USDT', '60m', 96)
        if len(cs) < 60: return ''
        closes = [c[3] for c in cs]; price = closes[-1]
        if price <= 0: return ''
        notes = []
        _r1 = min(range(len(cs) - 36, len(cs) - 12), key=lambda i: cs[i][2])
        _r2 = min(range(len(cs) - 12, len(cs)), key=lambda i: cs[i][2])
        if cs[_r2][2] <= cs[_r1][2] * 1.005 and rsi(closes[:_r2 + 1]) > rsi(closes[:_r1 + 1]) + 3:
            notes.append('انحراف RSI صاعد')
        _vp = cs[-72:]; _lo = min(c[2] for c in _vp); _hi = max(c[1] for c in _vp)
        if _hi > _lo:
            _bins = [0.0] * 24
            for c in _vp:
                _tp = (c[1] + c[2] + c[3]) / 3
                _bins[min(23, int((_tp - _lo) / (_hi - _lo) * 24))] += c[4]
            _poc = _lo + (_bins.index(max(_bins)) + 0.5) / 24 * (_hi - _lo)
            if _poc <= price <= _poc * 1.03: notes.append(f'فوق POC {fmt(_poc)}')
        _vw = cs[-24:]; _tv = sum(c[4] for c in _vw)
        if _tv > 0:
            _vwap = sum((c[1] + c[2] + c[3]) / 3 * c[4] for c in _vw) / _tv
            if _vwap <= price <= _vwap * 1.015: notes.append(f'استرجاع VWAP {fmt(_vwap)}')
        _sup = min(c[2] for c in cs[-60:-6])
        if _sup > 0 and sum(1 for c in cs[-60:-6] if c[2] <= _sup * 1.01) >= 2 and _sup <= price <= _sup * 1.025:
            notes.append(f'عند منطقة طلب {fmt(_sup)}')
        if abs(cs[_r2][2] / cs[_r1][2] - 1) <= 0.01 and _r2 - _r1 >= 8 and price > cs[_r2][2] * 1.005:
            notes.append('قاع مزدوج')
        _h1 = max(c[1] for c in cs[-24:-12]); _h2 = max(c[1] for c in cs[-12:])
        _l1 = min(c[2] for c in cs[-24:-12]); _l2 = min(c[2] for c in cs[-12:])
        if abs(_h2 / _h1 - 1) <= 0.01 and _l2 > _l1 * 1.005:
            notes.append('مثلث صاعد')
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
        def _bw(_seg):
            _m = sum(c[3] for c in _seg) / len(_seg)
            _sd = (sum((c[3] - _m) ** 2 for c in _seg) / len(_seg)) ** 0.5
            return (4 * _sd / _m if _m else 9), _m
        _bws = [_bw(cs[i-20:i])[0] for i in range(len(cs) - 40, len(cs) + 1)]
        _bw_now, _bb_mid = _bw(cs[-20:])
        if _bws and _bw_now <= sorted(_bws)[len(_bws) // 5] and price > _bb_mid:
            notes.append('ضغط بولينجر والسعر فوق المنتصف')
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
    msg = msg.replace('بيع 25% عند هدف 1 وانقل الوقف على الدخول | بيع 50% عند هدف 2 | بيع 25% عند هدف 3', 'بيع 50% عند هدف 1 وانقل الوقف على الدخول | بيع 25% عند هدف 2 | بيع 25% عند هدف 3')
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
    kind = 'MSG'; m = None
    if not is_report:
        m = re.search(r'\b([A-Z0-9]{1,10})/USDT\b', msg)
        _head = msg.splitlines()[0] if msg else ''
        kind = 'ENTRY' if 'ENTRY' in _head else 'WATCH' if 'WATCH' in _head else 'MSG'
        if kind == 'WATCH':
            _wl = msg.splitlines()[0][:170] if msg else 'WATCH'
            _wk = re.search(r'\[(.*?)\]\s*([A-Z0-9]+/USDT)', _wl)
            _wkey = (_wk.group(1).strip() + '|' + _wk.group(2)) if _wk else _wl
            if any((lambda _m: ((_m.group(1).strip() + '|' + _m.group(2)) if _m else _x) == _wkey)(re.search(r'\[(.*?)\]\s*([A-Z0-9]+/USDT)', _x)) for _x in STATS['watchlist']):
                return True
            if len(STATS['watchlist']) >= 30:
                return False
            STATS['watchlist'].append(_wl)
            record_tracked_signal('WATCH', msg)
            print(f'[WATCH-STORED] {msg[:80]}', flush=True)
            return True
        if kind == 'ENTRY' and m:
            _sym_u = m.group(1).strip().upper()
            _raw_strat = _extract_entry_strat(msg).upper()
            for _key in ('REVERSAL', 'EARLY TREND', 'MONEY FLOW', 'PRE-PUMP', 'GAINERS', 'CATALYST', 'BASE BREAKOUT', 'RETEST'):
                if _key in _raw_strat:
                    _attempts = STATS.setdefault('candidate_attempts', {})
                    _attempts[_key] = _attempts.get(_key, 0) + 1
                    break
            if _has_active_conflict(_sym_u):
                STATS['last_reason'] = f'{_sym_u} لها سجل مفتوح أو متعارض في التتبع - مش صفقة جديدة'
                STATS.setdefault('candidate_fates', []).append(f"{_sym_u} [{_extract_entry_strat(msg).replace(' - ENTRY', '')}] اتمنعت: سجل مفتوح/متعارض")
                print(f"[DEDUP-CONFLICT] {_sym_u}", flush=True)
                return False
            _veto = final_chart_filter(m.group(1), msg)
            if _veto:
                VETOED_SYMS.add(m.group(1))
                ENTRY_RECORDS[:] = [r for r in ENTRY_RECORDS if r.get('sym') != m.group(1)]
                STATS['entries'] = [e for e in STATS['entries'] if (m.group(1) + '/USDT') not in e]
                _strat = _extract_entry_strat(msg).replace(' - ENTRY', '')
                _vkey = (m.group(1), _strat, _veto.split(' اتلمست ')[0])
                if _vkey not in VETO_SEEN:
                    VETO_SEEN.add(_vkey)
                    STATS['vetoed'].append(f"{m.group(1)}/USDT اتلغت [{_strat}]: {_veto}")
                    TRACKER.setdefault('vetoes', []).append({'sym': m.group(1), 'reason': _veto, 'ts': int(time.time())})
                    TRACKER['vetoes'] = [x for x in TRACKER['vetoes'] if (time.time() - x.get('ts', 0)) <= 24 * 3600]
                    save_tracker()
                STATS['last_reason'] = 'اتلغت بفلتر الشارت الأخير: ' + _veto
                STATS.setdefault('candidate_fates', []).append(f"{m.group(1)} [{_strat}] اتلغت فيتو: {_veto}")
                print(f'[VETO] {m.group(1)} {_veto}', flush=True)
                return False
        if m:
            key = m.group(1) + ':' + kind
            if key in SENT:
                STATS['last_reason'] = f'{m.group(1)} اتبعتت قبل كده في نفس التشغيلة'
                if kind == 'ENTRY': STATS.setdefault('candidate_fates', []).append(f"{m.group(1)} [{_extract_entry_strat(msg).replace(' - ENTRY', '')}] اتمنعت: تكرار نفس التشغيلة")
                print(f'[DEDUP] {key}', flush=True)
                return False
            _age = time.time() - STATE.get(key, 0)
            if _age < 4 * 3600:
                STATS['last_reason'] = f'{m.group(1)} اتبعتت من {_age/60:.0f} دقيقة ولسه في حارس 4 ساعات'
                if kind == 'ENTRY': STATS.setdefault('candidate_fates', []).append(f"{m.group(1)} [{_extract_entry_strat(msg).replace(' - ENTRY', '')}] اتمنعت: حارس 4 ساعات ({_age/60:.0f} دقيقة)")
                print(f'[DEDUP-4H] {key}', flush=True)
                return False
            SENT.add(key)
    if not is_report and 'BTC/USDT' not in msg:
        msg = msg + f"\nBTC دلوقتي: {BTC_STATE[0]}"
    if not is_report and kind == 'ENTRY':
        if m and m.group(1) in VETOED_SYMS:
            STATS['last_reason'] = 'اتلغت بفلتر الشارت الأخير في نفس التشغيلة'
            return False
        rec = {'sym': _extract_entry_sym(msg), 'strat': _extract_entry_strat(msg), 'score': _extract_entry_score(msg), 'head': msg.splitlines()[0][:80] if msg.splitlines() else msg[:60], 'msg': msg, 'key': (m.group(1) + ':' + kind) if m else None}
        ENTRY_RECORDS.append(rec)
        print(f"[ENTRY-QUEUED] {rec['sym']} score={rec['score']} strat={rec['strat']}", flush=True)
        return True
    ok = _deliver_telegram(msg)
    if ok and not is_report and m:
        STATE[m.group(1) + ':' + kind] = time.time()
        save_state()
    return ok

def analyze(base, price, vol):
    try:
        c1 = get_klines(base + 'USDT', '60m', 80)
        c4 = get_klines(base + 'USDT', '4h', 60)
        if len(c1) < 55 or len(c4) < 40: return None
        cl1 = [c[3] for c in c1]; cl4 = [c[3] for c in c4]
        price = cl1[-1]
        r1 = rsi(cl1); r4 = rsi(cl4)
        v1 = [c[4] for c in c1]; avgv = sum(v1[-25:-1]) / 24 if len(v1) >= 25 else sum(v1) / len(v1)
        vr = v1[-1] / avgv if avgv else 0
        mom = (price / cl1[-4] - 1) * 100
        upc = sum(1 for i in range(1, 5) if cl1[-i] > cl1[-i - 1])
        e7 = ema(cl1, 7); e25 = ema(cl1, 25); e7_4 = ema(cl4, 7); e25_4 = ema(cl4, 25)
        hi72 = max(c[1] for c in c1[-72:]); dist = (hi72 / price - 1) * 100 if price else 99
        score = 0; reasons = []
        if 50 <= r1 <= 65: score += 2; reasons.append(f'RSI ساعة {r1} في منطقة الدفع')
        elif 45 <= r1 < 50: score += 1; reasons.append(f'RSI ساعة {r1} بيتحسن')
        if price > e7 > e25: score += 2; reasons.append('فوق EMA7/25 ساعة بترتيب صاعد')
        elif price > e25: score += 1; reasons.append('فوق EMA25 ساعة')
        if e7_4 > e25_4: score += 1; reasons.append('اتجاه 4 ساعات صاعد')
        if vr >= 1.8: score += 2; reasons.append(f'فوليوم {vr:.1f}x المتوسط')
        elif vr >= 1.3: score += 1; reasons.append(f'فوليوم {vr:.1f}x المتوسط')
        if 1.5 <= mom <= 7: score += 2; reasons.append(f'زخم 3 ساعات +{mom:.1f}%')
        elif 0.5 <= mom < 1.5: score += 1; reasons.append(f'زخم 3 ساعات +{mom:.1f}%')
        if upc >= 3: score += 1; reasons.append(f'{upc} من آخر 4 شموع ساعة خضرا')
        return {'base': base, 'price': price, 'vol': vol, 'score': score, 'reasons': reasons, 'r1': r1, 'r4': r4, 'vr': vr, 'mom': mom, 'dist_hi': dist}
    except Exception as e:
        print(f'analyze {base} {e}')
        return None

def danger_check(base, price):
    try:
        c1 = get_klines(base + 'USDT', '60m', 48)
        c4 = get_klines(base + 'USDT', '4h', 40)
        if len(c1) < 40 or len(c4) < 30: return None
        cl1 = [c[3] for c in c1]; cl4 = [c[3] for c in c4]; price = cl1[-1]
        r1 = rsi(cl1); r4 = rsi(cl4)
        v1 = [c[4] for c in c1]; avgv = sum(v1[-25:-1]) / 24 if len(v1) >= 25 else 1
        vr = v1[-1] / avgv if avgv else 0
        chg = UNI_CHG.get(base, 0.0)
        if r1 > 80 or r4 > 82: return f'RSI متشبع (ساعة {r1} / 4س {r4})'
        if chg > 35: return f'طالعة {chg:.0f}% في 24 ساعة - متأخرة'
        e7 = ema(cl1, 7)
        if e7 > 0 and price > e7 * 1.12: return f'ممتدة {((price/e7)-1)*100:.1f}% فوق EMA7 ساعة'
        reds = 0
        for c in reversed(c1[-4:]):
            if c[3] < c[0]: reds += 1
            else: break
        hi6 = max(c[1] for c in c1[-6:])
        if reds >= 3 and hi6 > 0 and (hi6 - price) / hi6 * 100 >= 1.5: return f'{reds} شموع ساعة حمرا ورا بعض وتراجع من القمة'
        return None
    except Exception as e:
        print(f'danger {base} {e}')
        return None

def run_reversal(top, uni):
    sent = 0; checked = 0
    for base, info in top[:50]:
        if is_bad(base) or base == 'BTC': continue
        try:
            c1 = get_klines(base + 'USDT', '60m', 80)
            if len(c1) < 60: continue
            checked += 1
            closes = [c[3] for c in c1]; price = closes[-1]
            r1 = rsi(closes)
            lo20 = min(c[2] for c in c1[-21:-1]); lo40 = min(c[2] for c in c1[-41:-1])
            swept = c1[-1][2] < lo20 and price > lo20
            spring = price > lo40 and c1[-1][2] <= lo40 * 1.01 and r1 < 45
            bull = price > c1[-1][0]
            v1 = [c[4] for c in c1]; avgv = sum(v1[-25:-1]) / 24 if len(v1) >= 25 else 1
            vr = v1[-1] / avgv if avgv else 0
            score = 0; reasons = []
            if swept: score += 3; reasons.append(f'سحب سيولة تحت قاع {fmt(lo20)} واسترجاع فوقه')
            if spring: score += 2; reasons.append(f'سبرينج عند قاع 40 ساعة {fmt(lo40)}')
            if r1 < 35: score += 2; reasons.append(f'RSI ساعة {r1} تشبع بيعي')
            elif r1 < 45: score += 1; reasons.append(f'RSI ساعة {r1} منخفض')
            if bull: score += 1; reasons.append('شمعة ساعة خضرا بعد السحب')
            if vr >= 1.5: score += 2; reasons.append(f'فوليوم {vr:.1f}x على الاسترجاع')
            if not (swept or spring) or score < 7: continue
            sl = min(c1[-1][2], lo40) * 0.995
            risk = price - sl
            if risk <= 0 or risk / price > 0.06: continue
            t1 = price + risk * 1.5; t2 = price + risk * 2.5; t3 = price + risk * 4
            msg = (f"🟢 [REVERSAL - ENTRY] {base}/USDT\nالتقييم: {min(10, score)}/10 | السعر: {fmt(price)}\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(sl)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول | بيع 25% عند هدف 2 | بيع 25% عند هدف 3\nسبب الدخول: " + ' + '.join(reasons) + f"\nحجم: {info['vol']:.0f} | 24h {info.get('chg', 0):+.1f}%")
            # ريفيرسال 8 بالظبط دخول حقيقي بسقف مفتوح، 7 و9 و10 ظل ومراقبة
            _att = STATS.setdefault('candidate_attempts', {}); _att['REVERSAL'] = _att.get('REVERSAL', 0) + 1
            if score == 8:
                if send(msg): sent += 1
            else:
                _why = 'أقل من 8' if score < 8 else 'فوق 8 انهيار، محتاج تأكيد'
                register_shadow(base, 'REVERSAL - ENTRY', min(10, score), msg)
                STATS.setdefault('candidate_fates', []).append(f"{base} [REVERSAL] تقييم {min(10, score)}/10 راحت ظل: {_why}")
                _wmsg = f"👀 [REVERSAL - WATCH] {base}/USDT | التقييم: {min(10, score)}/10 | السعر: {fmt(price)} | " + ' + '.join(reasons[:3]) + f' | {_why}، مراقبة بس'
                send(_wmsg)
            time.sleep(0.1)
        except Exception as e:
            print(f'reversal {base} {e}')
    print(f'REVERSAL checked={checked} sent={sent}', flush=True)
    return sent, checked

def run_early_trend(top, uni, analyzed):
    sent = 0; checked = 0
    cand = sorted([a for a in analyzed if a], key=lambda a: (-a['score'], a['base']))
    checked = len(cand)
    for a in cand:
        if a['score'] < 8 or a['base'] == 'BTC': continue
        if a['dist_hi'] < 2.0:
            STATS['last_reason'] = f"{a['base']} قريبة من قمة 3 أيام {a['dist_hi']:.1f}%"
            continue
        if a['r1'] > 70 or a['r4'] > 75: continue
        price = a['price']
        c1 = get_klines(a['base'] + 'USDT', '60m', 60)
        sl = min(c[2] for c in c1[-12:]) * 0.995 if len(c1) >= 12 else price * 0.97
        risk = price - sl
        if risk <= 0 or risk / price > 0.06: continue
        t1 = price + risk * 1.5; t2 = price + risk * 2.5; t3 = price + risk * 4
        msg = (f"🟢 [EARLY TREND - ENTRY] {a['base']}/USDT\nالتقييم: {min(10, a['score'])}/10 | السعر: {fmt(price)}\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(sl)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول | بيع 25% عند هدف 2 | بيع 25% عند هدف 3\nسبب الدخول: " + ' + '.join(a['reasons']) + f"\nحجم: {a['vol']:.0f} | 24h {uni.get(a['base'], {}).get('chg', 0):+.1f}%")
        if send(msg): sent += 1
    print(f'EARLY-TREND checked={checked} sent={sent}', flush=True)
    return sent, checked

def run_money_flow(top, uni):
    sent = 0; checked = 0; watch_sent = 0
    for base, info in top[:60]:
        if is_bad(base) or base == 'BTC': continue
        try:
            c5 = get_klines(base + 'USDT', '5m', 80)
            c15 = get_klines(base + 'USDT', '15m', 80)
            c1 = get_klines(base + 'USDT', '60m', 80)
            c4 = get_klines(base + 'USDT', '4h', 60)
            if len(c5) < 60 or len(c15) < 60 or len(c1) < 60 or len(c4) < 40: continue
            checked += 1
            price = c15[-1][3]
            def vwap(cs):
                tv = sum(c[4] for c in cs)
                return sum((c[1] + c[2] + c[3]) / 3 * c[4] for c in cs) / tv if tv else 0
            def obv_trend(cs):
                o = 0; vals = []
                for i in range(1, len(cs)):
                    o += cs[i][4] if cs[i][3] > cs[i-1][3] else -cs[i][4] if cs[i][3] < cs[i-1][3] else 0
                    vals.append(o)
                return vals[-1] > vals[-13] if len(vals) >= 13 else False
            def cvd(cs):
                return sum(c[4] if c[3] >= c[0] else -c[4] for c in cs)
            def mfi(cs, p=14):
                pos = 0; neg = 0
                for i in range(len(cs) - p, len(cs)):
                    tp = (cs[i][1] + cs[i][2] + cs[i][3]) / 3
                    ptp = (cs[i-1][1] + cs[i-1][2] + cs[i-1][3]) / 3
                    mf = tp * cs[i][4]
                    if tp > ptp: pos += mf
                    elif tp < ptp: neg += mf
                return 100.0 if neg == 0 else 100 - (100 / (1 + pos / neg))
            def cmf(cs, p=20):
                num = 0; den = 0
                for c in cs[-p:]:
                    if c[1] > c[2]:
                        num += ((c[3] - c[2]) - (c[1] - c[3])) / (c[1] - c[2]) * c[4]
                        den += c[4]
                return num / den if den else 0
            def stochrsi(cs):
                closes = [c[3] for c in cs]
                vals = [rsi(closes[:i + 1]) for i in range(len(closes) - 14, len(closes))]
                lo, hi = min(vals), max(vals)
                return (vals[-1] - lo) / (hi - lo) * 100 if hi > lo else 50
            def atr_pct(cs):
                trs = []
                for i in range(1, len(cs)):
                    trs.append(max(cs[i][1] - cs[i][2], abs(cs[i][1] - cs[i-1][3]), abs(cs[i][2] - cs[i-1][3])))
                a = sum(trs[-14:]) / 14
                return a / price * 100 if price else 0
            vw15 = vwap(c15[-48:]); vw1 = vwap(c1[-24:])
            score = 0; reasons = []; frames = 0
            for name, cs in (('5د', c5), ('15د', c15), ('ساعة', c1), ('4س', c4)):
                closes = [c[3] for c in cs]
                if price > ema(closes, 7) > ema(closes, 25) and 48 <= rsi(closes) <= 68:
                    frames += 1
            if frames >= 3: score += 2; reasons.append(f'محاذاة {frames} فريمات صاعدة')
            if price > vw15 and price > vw1: score += 2; reasons.append('فوق VWAP ربع ساعة وساعة')
            if obv_trend(c15): score += 1; reasons.append('OBV ربع ساعة صاعد')
            if cvd(c15[-12:]) > 0 and cvd(c5[-12:]) > 0: score += 1; reasons.append('CVD موجب 5 و15 دقيقة')
            _mfi = mfi(c15)
            if 55 <= _mfi <= 75: score += 1; reasons.append(f'MFI {_mfi:.0f} تدفق داخل')
            _cmf = cmf(c15)
            if _cmf > 0.05: score += 1; reasons.append(f'CMF {_cmf:.2f} تجميع')
            _sr = stochrsi(c15)
            if 20 <= _sr <= 80: score += 1; reasons.append(f'StochRSI {_sr:.0f} مش متشبع')
            _atr = atr_pct(c15)
            if 0.2 <= _atr <= 2.5: score += 1; reasons.append(f'ATR {_atr:.2f}% حركة قابلة للتداول')
            v15 = [c[4] for c in c15]; avgv = sum(v15[-25:-1]) / 24
            vr = v15[-1] / avgv if avgv else 0
            if vr >= 1.5: score += 1; reasons.append(f'فوليوم 15د {vr:.1f}x')
            hi72 = max(c[1] for c in c1[-72:]); dist = (hi72 / price - 1) * 100 if price else 99
            if _has_active_conflict(base): continue
            # ===== بوابة ZRO الصارمة: كل شرط إجباري، مفيش تعويض نقاط =====
            _chg = info.get('chg', 0)
            _r1h = rsi([c[3] for c in c1])
            _strict_frames = 0
            for _cs in (c15, c1, c4):
                _cl = [c[3] for c in _cs]
                if price > ema(_cl, 7) > ema(_cl, 25): _strict_frames += 1
            _sl0 = min(c[2] for c in c15[-16:]) * 0.995
            _risk0 = price - _sl0
            _boost = _boosters(base)
            _adx_m = re.search(r'ADX (\d+)', _boost)
            _adx = int(_adx_m.group(1)) if _adx_m else 0
            _has_boost = ('مثلث صاعد' in _boost) or (_adx > 35) or (price >= hi72 * 0.995)
            _rej = []
            if score < 9: _rej.append(f'التقييم {score}/10 أقل من 9')
            if not (-2 <= _chg <= 3.5): _rej.append(f'24h {_chg:+.1f}% خارج -2 لحد +3.5 (مطاردة)')
            if _strict_frames < 3: _rej.append(f'محاذاة {_strict_frames}/3 بس، لازم 15د+ساعة+4س')
            if not (price > vw15 and price > vw1): _rej.append('مش فوق VWAP ربع ساعة وساعة مع بعض')
            if not obv_trend(c15): _rej.append('OBV ربع ساعة مش صاعد')
            if not (cvd(c15[-12:]) > 0 and cvd(c5[-12:]) > 0): _rej.append('CVD مش موجب 5 و15 مع بعض')
            if not (55 <= _mfi <= 70): _rej.append(f'MFI {_mfi:.0f} خارج 55-70')
            if not (0.03 <= _cmf <= 0.25): _rej.append(f'CMF {_cmf:.2f} خارج 0.03-0.25')
            if not (60 <= _sr <= 85): _rej.append(f'StochRSI {_sr:.0f} خارج 60-85')
            if not (50 <= _r1h <= 72): _rej.append(f'RSI ساعة {_r1h} خارج 50-72')
            if not (0.50 <= _atr <= 1.50): _rej.append(f'ATR {_atr:.2f}% خارج 0.50-1.50')
            if dist < 2.0: _rej.append(f'قريبة من قمة 3 أيام {dist:.1f}%')
            if _risk0 <= 0 or _risk0 / price > 0.035: _rej.append(f'وقف {(_risk0/price*100 if price else 0):.1f}% أكبر من 3.5%')
            if not _has_boost: _rej.append('مفيش تقوية: لا مثلث صاعد ولا ADX فوق 35 ولا كسر قاعدة')
            _zro_ok = not _rej
            if score >= 9 and _zro_ok:
                sl = _sl0
                risk = _risk0
                t1 = price + risk * 1.5; t2 = price + risk * 2.5; t3 = price + risk * 4
                msg = (f"🟢 [MONEY FLOW - ENTRY] {base}/USDT\nالتقييم: {min(10, score)}/10 | السعر: {fmt(price)}\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(sl)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول | بيع 25% عند هدف 2 | بيع 25% عند هدف 3\nسبب الدخول: " + ' + '.join(reasons) + f"\nحجم: {info['vol']:.0f} | 24h {info.get('chg', 0):+.1f}%")
                msg = msg + '\nبوابة ZRO الصارمة: عدت كل الشروط' + (_boost if _boost else '')
                if send(msg): sent += 1
            elif score >= 7:
                msg = f"👀 [MONEY FLOW - WATCH] {base}/USDT | التقييم: {score}/10 | السعر: {fmt(price)} | " + ' + '.join(reasons[:4]) + ' | مرفوض ENTRY: ' + ' + '.join(_rej[:3])
                if send(msg): watch_sent += 1
            time.sleep(0.1)
        except Exception as e:
            print(f'money-flow {base} {e}')
    print(f'MONEY-FLOW checked={checked} entry={sent} watch={watch_sent}', flush=True)
    return sent, checked

def run_pre_pump(top, uni):
    sent = 0; checked = 0; watch_sent = 0
    for base, info in top[:60]:
        if is_bad(base) or base == 'BTC': continue
        try:
            frames = {}
            ok = True
            for tf, lim in (('5m', 80), ('15m', 80), ('60m', 80), ('4h', 60), ('1d', 60)):
                cs = get_klines(base + 'USDT', tf, lim)
                frames[tf] = cs
                if len(cs) < 40: ok = False
            if not ok: continue
            checked += 1
            c1 = frames['60m']; c15 = frames['15m']
            price = c15[-1][3]
            score = 0; reasons = []; aligned = 0
            for tf, cs in frames.items():
                closes = [c[3] for c in cs]
                if price > ema(closes, 7) and 45 <= rsi(closes) <= 68:
                    aligned += 1
            if aligned >= 4: score += 3; reasons.append(f'محاذاة {aligned} من 5 فريمات')
            elif aligned == 3: score += 2; reasons.append('محاذاة 3 من 5 فريمات')
            closes1 = [c[3] for c in c1]
            mom6 = (price / closes1[-7] - 1) * 100
            if 1 <= mom6 <= 8: score += 2; reasons.append(f'زخم 6 ساعات +{mom6:.1f}% تدريجي')
            v1 = [c[4] for c in c1]; avgv = sum(v1[-25:-1]) / 24
            vr = v1[-1] / avgv if avgv else 0
            if vr >= 1.8: score += 2; reasons.append(f'فوليوم ساعة {vr:.1f}x')
            elif vr >= 1.3: score += 1; reasons.append(f'فوليوم ساعة {vr:.1f}x')
            hi72 = max(c[1] for c in c1[-72:]); dist = (hi72 / price - 1) * 100 if price else 99
            if dist >= 4: score += 1; reasons.append(f'بعيدة {dist:.1f}% عن قمة 3 أيام')
            chg = info.get('chg', 0)
            if -2 <= chg <= 12: score += 1; reasons.append(f'24h {chg:+.1f}% لسه بدري')
            green = sum(1 for c in c1[-6:] if c[3] > c[0])
            if green >= 4: score += 1; reasons.append(f'{green} من 6 شموع ساعة خضرا')
            if dist < 2.0 or chg > 20: continue
            if score >= 9:
                sl = min(c[2] for c in c1[-12:]) * 0.995
                risk = price - sl
                if risk <= 0 or risk / price > 0.06: continue
                t1 = price + risk * 1.5; t2 = price + risk * 2.5; t3 = price + risk * 4
                msg = (f"🟢 [PRE-PUMP - ENTRY] {base}/USDT\nالتقييم: {min(10, score)}/10 | السعر: {fmt(price)}\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(sl)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول | بيع 25% عند هدف 2 | بيع 25% عند هدف 3\nسبب الدخول: " + ' + '.join(reasons) + f"\nحجم: {info['vol']:.0f} | 24h {chg:+.1f}%")
                if send(msg): sent += 1
            elif score >= 7:
                msg = f"👀 [PRE-PUMP - WATCH] {base}/USDT | التقييم: {score}/10 | السعر: {fmt(price)} | " + ' + '.join(reasons[:4])
                if send(msg): watch_sent += 1
            time.sleep(0.1)
        except Exception as e:
            print(f'pre-pump {base} {e}')
    print(f'PRE-PUMP checked={checked} entry={sent} watch={watch_sent}', flush=True)
    return sent, checked

def run_gainers(top, uni):
    sent = 0; checked = 0
    cand = sorted([(k, v) for k, v in uni.items() if not is_bad(k) and v['vol'] >= 300000], key=lambda x: -x[1].get('chg', 0))[:40]
    for base, info in cand:
        if base == 'BTC': continue
        try:
            c1 = get_klines(base + 'USDT', '60m', 96)
            c15 = get_klines(base + 'USDT', '15m', 80)
            if len(c1) < 72 or len(c15) < 40: continue
            checked += 1
            closes = [c[3] for c in c1]; price = closes[-1]
            r1 = rsi(closes)
            prior_hi = max(c[1] for c in c1[-72:-6])
            creep = price >= prior_hi * 0.97
            gradual = all(abs(closes[-i] / closes[-i - 1] - 1) <= 0.06 for i in range(1, 7))
            v1 = [c[4] for c in c1]; avgv = sum(v1[-25:-1]) / 24
            vr = v1[-1] / avgv if avgv else 0
            mom6 = (price / closes[-7] - 1) * 100
            score = 0; reasons = []
            if creep: score += 3; reasons.append(f'زحف عند قمة سابقة {fmt(prior_hi)}')
            if gradual: score += 2; reasons.append('صعود تدريجي شمعة شمعة')
            if 2 <= mom6 <= 15: score += 2; reasons.append(f'زخم 6 ساعات +{mom6:.1f}%')
            if vr >= 1.5: score += 2; reasons.append(f'فوليوم {vr:.1f}x')
            if 50 <= r1 <= 70: score += 1; reasons.append(f'RSI ساعة {r1}')
            if score < 9 or r1 > 75: continue
            sl = min(c[2] for c in c15[-16:]) * 0.995
            risk = price - sl
            if risk <= 0 or risk / price > 0.06: continue
            t1 = price + risk * 1.5; t2 = price + risk * 2.5; t3 = price + risk * 4
            msg = (f"🟢 [GAINERS زحف بدري - ENTRY] {base}/USDT\nالتقييم: {min(10, score)}/10 | السعر: {fmt(price)}\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(sl)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول | بيع 25% عند هدف 2 | بيع 25% عند هدف 3\nسبب الدخول: " + ' + '.join(reasons) + f"\nحجم: {info['vol']:.0f} | 24h {info.get('chg', 0):+.1f}%")
            if send(msg): sent += 1
            time.sleep(0.1)
        except Exception as e:
            print(f'gainers {base} {e}')
    print(f'GAINERS checked={checked} sent={sent}', flush=True)
    return sent, checked

def run_catalyst(top, uni):
    sent = 0; checked = 0
    for base, info in top[:60]:
        if is_bad(base) or base == 'BTC': continue
        try:
            c1 = get_klines(base + 'USDT', '60m', 96)
            c15 = get_klines(base + 'USDT', '15m', 80)
            if len(c1) < 72 or len(c15) < 40: continue
            checked += 1
            closes = [c[3] for c in c1]; price = closes[-1]
            prior_hi = max(c[1] for c in c1[-72:-3])
            broke = price > prior_hi
            v1 = [c[4] for c in c1]; avgv = sum(v1[-25:-1]) / 24
            vr = v1[-1] / avgv if avgv else 0
            r1 = rsi(closes)
            body = abs(c1[-1][3] - c1[-1][0]) / c1[-1][0] * 100 if c1[-1][0] else 0
            score = 0; reasons = []
            if broke: score += 4; reasons.append(f'كسر قمة 3 أيام {fmt(prior_hi)}')
            if vr >= 2.5: score += 3; reasons.append(f'فوليوم كسر {vr:.1f}x')
            elif vr >= 1.8: score += 2; reasons.append(f'فوليوم {vr:.1f}x')
            if body >= 1.5 and c1[-1][3] > c1[-1][0]: score += 2; reasons.append(f'جسم شمعة كسر {body:.1f}%')
            if 55 <= r1 <= 72: score += 1; reasons.append(f'RSI ساعة {r1}')
            if not broke or score < 9: continue
            sl = prior_hi * 0.99
            risk = price - sl
            if risk <= 0 or risk / price > 0.06: continue
            t1 = price + risk * 1.5; t2 = price + risk * 2.5; t3 = price + risk * 4
            msg = (f"🟢 [CATALYST - ENTRY] {base}/USDT\nالتقييم: {min(10, score)}/10 | السعر: {fmt(price)}\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(sl)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول | بيع 25% عند هدف 2 | بيع 25% عند هدف 3\nسبب الدخول: " + ' + '.join(reasons) + f"\nحجم: {info['vol']:.0f} | 24h {info.get('chg', 0):+.1f}%")
            if send(msg): sent += 1
            time.sleep(0.1)
        except Exception as e:
            print(f'catalyst {base} {e}')
    print(f'CATALYST checked={checked} sent={sent}', flush=True)
    return sent, checked

def run_base_breakout(top, uni):
    sent = 0; checked = 0
    for base, info in top[:60]:
        if is_bad(base) or base == 'BTC': continue
        try:
            c1 = get_klines(base + 'USDT', '60m', 96)
            c15 = get_klines(base + 'USDT', '15m', 80)
            if len(c1) < 72 or len(c15) < 40: continue
            checked += 1
            closes = [c[3] for c in c1]; price = closes[-1]
            base_seg = c1[-72:-6]
            bhi = max(c[1] for c in base_seg); blo = min(c[2] for c in base_seg)
            rng = (bhi - blo) / blo * 100 if blo else 99
            touches = sum(1 for c in base_seg if c[1] >= bhi * 0.995)
            v1 = [c[4] for c in c1]; avgv = sum(v1[-25:-1]) / 24
            vr = v1[-1] / avgv if avgv else 0
            r1 = rsi(closes)
            score = 0; reasons = []
            if price >= bhi * 0.995: score += 3; reasons.append(f'عند سقف قاعدة {fmt(bhi)}')
            if rng <= 12: score += 2; reasons.append(f'قاعدة ضيقة {rng:.1f}%')
            if touches >= 2: score += 2; reasons.append(f'السقف اتلمس {touches} مرات')
            if vr >= 1.8: score += 2; reasons.append(f'فوليوم {vr:.1f}x')
            elif vr >= 1.3: score += 1; reasons.append(f'فوليوم {vr:.1f}x')
            if 50 <= r1 <= 70: score += 1; reasons.append(f'RSI ساعة {r1}')
            if score < 9: continue
            sl = bhi * 0.985
            risk = price - sl
            if risk <= 0 or risk / price > 0.06: continue
            t1 = price + risk * 1.5; t2 = price + risk * 2.5; t3 = price + risk * 4
            msg = (f"🟢 [BASE BREAKOUT - ENTRY] {base}/USDT\nالتقييم: {min(10, score)}/10 | السعر: {fmt(price)}\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(sl)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول | بيع 25% عند هدف 2 | بيع 25% عند هدف 3\nسبب الدخول: " + ' + '.join(reasons) + f"\nحجم: {info['vol']:.0f} | 24h {info.get('chg', 0):+.1f}%")
            if send(msg): sent += 1
            time.sleep(0.1)
        except Exception as e:
            print(f'base {base} {e}')
    print(f'BASE checked={checked} sent={sent}', flush=True)
    return sent, checked

def register_shadow(sym, strat, score, msg):
    try:
        rec = _parse_entry_fields(msg)
        if not rec or not rec.get('entry'): return
        rec['strat'] = strat; rec['score'] = score
        rec['status'] = 'OPEN'; rec['mae_pct'] = 0.0; rec['mfe_pct'] = 0.0
        rec['last_check_ts'] = int(time.time())
        sh = TRACKER.setdefault('shadow', [])
        if any(x.get('sym') == sym and x.get('strat') == strat and x.get('status') in ('OPEN', 'TP1', 'TP2') for x in sh): return
        sh.append(rec)
        TRACKER['shadow'] = sh[-300:]
        save_tracker()
        print(f'[SHADOW] {sym} {strat} {score}', flush=True)
    except Exception as e:
        print('[SHADOW-REG]', e, flush=True)

def update_shadow(uni):
    try:
        sh = TRACKER.get('shadow', [])
        if not sh: return
        now = int(time.time()); changed = False
        for rec in sh:
            if rec.get('status') not in ('OPEN', 'TP1', 'TP2'): continue
            sym = rec.get('sym'); entry_px = float(rec.get('entry') or 0)
            if not sym or entry_px <= 0: continue
            _since = int(rec.get('last_check_ts') or rec.get('ts') or now)
            _n15 = min(672, max(5, (now - _since) // 900 + 2))
            cs = get_klines(str(sym) + 'USDT', '15m', int(_n15), mexc_first=True)
            rec['last_check_ts'] = now; changed = True
            tps = {1: rec.get('t1'), 2: rec.get('t2'), 3: rec.get('t3')}
            sl = rec.get('stop')
            for _i, _c in enumerate(cs):
                if rec.get('status') not in ('OPEN', 'TP1', 'TP2'): break
                _cts = now - (len(cs) - _i) * 900
                if _cts < int(rec.get('ts') or now): continue
                rec['mae_pct'] = min(float(rec.get('mae_pct') or 0), (_c[2] - entry_px) / entry_px * 100)
                rec['mfe_pct'] = max(float(rec.get('mfe_pct') or 0), (_c[1] - entry_px) / entry_px * 100)
                for _g in range(4):
                    _st = rec.get('status')
                    if _st not in ('OPEN', 'TP1', 'TP2'): break
                    _lvl = 0 if _st == 'OPEN' else int(_st[2:])
                    _nt = tps.get(_lvl + 1)
                    _tp = bool(_nt and _c[1] >= _nt)
                    _adv = (sl if _st == 'OPEN' and sl and 0 < sl < entry_px and _c[2] <= sl else entry_px if _st != 'OPEN' and _c[2] <= entry_px else None)
                    if not _tp and not _adv: break
                    if _tp and _adv:
                        if abs(_c[0] - _adv) <= abs(_c[0] - _nt): _tp = False
                        else: _adv = None
                    if _tp:
                        _nl = _lvl + 1
                        rec['status'] = 'DONE' if _nl == 3 else f'TP{_nl}'
                        rec['closed_ts'] = _cts + 900
                    elif _st == 'OPEN':
                        rec['status'] = 'SL'; rec['closed_ts'] = _cts + 900
                    else:
                        rec['status'] = 'DONE'; rec['final_tp'] = _lvl; rec['closed_ts'] = _cts + 900
        if changed: save_tracker()
    except Exception as e:
        print('[SHADOW-UPD]', e, flush=True)

def shadow_summary():
    try:
        sh = TRACKER.get('shadow', [])
        if not sh: return 'ظل: لا يوجد بعد'
        _g = {}
        for r in sh:
            _score = r.get('score')
            try:
                _sf = float(_score)
                _score = int(_sf) if _sf == int(_sf) else _sf
            except Exception:
                pass
            _k = f"{r.get('strat', 'غير معروف')} {_score}" if _score not in (None, '', '?') else f"{r.get('strat', 'غير معروف')} قديم"
            _s = _g.setdefault(_k, {'n': 0, 'open': 0, 'tp': 0, 'done': 0, 'sl': 0, 'other': 0, 'mae': [], 'mfe': []})
            _s['n'] += 1; _st = r.get('status', 'OPEN')
            if _st == 'OPEN': _s['open'] += 1
            elif _st in ('TP1', 'TP2'): _s['tp'] += 1
            elif _st == 'DONE': _s['done'] += 1
            elif _st == 'SL': _s['sl'] += 1
            else: _s['other'] += 1
            if _st in ('TP1', 'TP2', 'DONE', 'SL'):
                _s['mae'].append(float(r.get('mae_pct') or 0)); _s['mfe'].append(float(r.get('mfe_pct') or 0))
        parts = []
        for _k, _s in sorted(_g.items(), key=lambda kv: -kv[1]['n']):
            _res = _s['done'] + _s['sl']
            _wr = f"{_s['done'] / _res * 100:.0f}%" if _res else '—'
            _mae = f"{sum(_s['mae']) / len(_s['mae']):.1f}%" if _s['mae'] else '—'
            _mfe = f"+{sum(_s['mfe']) / len(_s['mfe']):.1f}%" if _s['mfe'] else '—'
            parts.append(f"{_k}: {_s['n']} (مفتوح {_s['open']} هدف نشط {_s['tp']} مقفول ناجح {_s['done']} وقف {_s['sl']} منتهي/أخرى {_s['other']} نجاح مقفول {_wr} ({_res}) MAE {_mae} MFE {_mfe})")
        return 'ظل: ' + ' | '.join(parts[:8])
    except Exception as e:
        return f'ظل: خطأ {e}'

def run_smc(top, uni):
    sent = 0; checked = 0
    for base, info in top[:50]:
        if is_bad(base) or base == 'BTC': continue
        try:
            c1 = get_klines(base + 'USDT', '60m', 96)
            c15 = get_klines(base + 'USDT', '15m', 80)
            if len(c1) < 72 or len(c15) < 40: continue
            checked += 1
            closes = [c[3] for c in c1]; price = closes[-1]
            swing_hi = max(c[1] for c in c1[-48:-6])
            bos = price > swing_hi
            lo = min(c[2] for c in c1[-24:])
            sweep = min(c[2] for c in c1[-6:]) < min(c[2] for c in c1[-24:-6]) and price > lo * 1.01
            v1 = [c[4] for c in c1]; avgv = sum(v1[-25:-1]) / 24
            vr = v1[-1] / avgv if avgv else 0
            r1 = rsi(closes)
            score = 0; reasons = []
            if bos: score += 4; reasons.append(f'كسر هيكل فوق {fmt(swing_hi)}')
            if sweep: score += 3; reasons.append('سحب سيولة واسترجاع')
            if vr >= 1.8: score += 2; reasons.append(f'فوليوم {vr:.1f}x')
            elif vr >= 1.3: score += 1; reasons.append(f'فوليوم {vr:.1f}x')
            if 50 <= r1 <= 70: score += 1; reasons.append(f'RSI ساعة {r1}')
            if score >= 7:
                msg = f"👀 [SMC - WATCH] {base}/USDT | التقييم: {min(10, score)}/10 | السعر: {fmt(price)} | " + ' + '.join(reasons)
                if send(msg): sent += 1
            time.sleep(0.1)
        except Exception as e:
            print(f'smc {base} {e}')
    print(f'SMC checked={checked} watch={sent}', flush=True)
    return sent, checked

def run_retest(top, uni):
    sent = 0; checked = 0
    for base, info in top[:60]:
        if is_bad(base) or base == 'BTC': continue
        try:
            c1 = get_klines(base + 'USDT', '60m', 120)
            c15 = get_klines(base + 'USDT', '15m', 80)
            if len(c1) < 96 or len(c15) < 40: continue
            checked += 1
            closes = [c[3] for c in c1]; price = closes[-1]
            level = max(c[1] for c in c1[-96:-24])
            broke = max(c[3] for c in c1[-24:-6]) > level
            retest = level * 0.99 <= price <= level * 1.02
            bounce = price > c15[-1][0] and rsi([c[3] for c in c15]) > 50
            v1 = [c[4] for c in c1]; avgv = sum(v1[-25:-1]) / 24
            vr = v1[-1] / avgv if avgv else 0
            score = 0; reasons = []
            if broke: score += 3; reasons.append(f'كسر سابق فوق {fmt(level)}')
            if retest: score += 3; reasons.append('إعادة اختبار المستوى المكسور')
            if bounce: score += 2; reasons.append('ارتداد 15د من المستوى')
            if vr >= 1.3: score += 1; reasons.append(f'فوليوم {vr:.1f}x')
            r1 = rsi(closes)
            if 48 <= r1 <= 68: score += 1; reasons.append(f'RSI ساعة {r1}')
            if not (broke and retest) or score < 9: continue
            sl = level * 0.985
            risk = price - sl
            if risk <= 0 or risk / price > 0.06: continue
            t1 = price + risk * 1.5; t2 = price + risk * 2.5; t3 = price + risk * 4
            msg = (f"🟢 [RETEST - ENTRY] {base}/USDT\nالتقييم: {min(10, score)}/10 | السعر: {fmt(price)}\nدخول: {fmt(price)}\nوقف: قفلة ساعة تحت {fmt(sl)}\nهدف 1: {fmt(t1)} | هدف 2: {fmt(t2)} | هدف 3: {fmt(t3)}\nإدارة: بيع 50% عند هدف 1 وانقل الوقف على الدخول | بيع 25% عند هدف 2 | بيع 25% عند هدف 3\nسبب الدخول: " + ' + '.join(reasons) + f"\nحجم: {info['vol']:.0f} | 24h {info.get('chg', 0):+.1f}%")
            if send(msg): sent += 1
            time.sleep(0.1)
        except Exception as e:
            print(f'retest {base} {e}')
    print(f'RETEST checked={checked} sent={sent}', flush=True)
    return sent, checked

def run_wyckoff(top, uni):
    sent = 0; checked = 0
    for base, info in top[:50]:
        if is_bad(base) or base == 'BTC': continue
        try:
            c1 = get_klines(base + 'USDT', '60m', 120)
            if len(c1) < 96: continue
            checked += 1
            closes = [c[3] for c in c1]; price = closes[-1]
            seg = c1[-96:-6]
            shi = max(c[1] for c in seg); slo = min(c[2] for c in seg)
            rng = (shi - slo) / slo * 100 if slo else 99
            spring = c1[-1][2] < slo and price > slo
            v1 = [c[4] for c in c1]; avgv = sum(v1[-25:-1]) / 24
            vr = v1[-1] / avgv if avgv else 0
            score = 0; reasons = []
            if spring: score += 4; reasons.append(f'سبرينج تحت قاع نطاق {fmt(slo)} واسترجاع')
            if rng <= 15: score += 2; reasons.append(f'نطاق تجميع {rng:.1f}%')
            if vr >= 1.8: score += 2; reasons.append(f'فوليوم {vr:.1f}x')
            elif vr >= 1.3: score += 1; reasons.append(f'فوليوم {vr:.1f}x')
            r1 = rsi(closes)
            if r1 < 50: score += 1; reasons.append(f'RSI ساعة {r1} لسه بدري')
            if score >= 7:
                msg = f"👀 [WYCKOFF SPRING - WATCH] {base}/USDT | التقييم: {min(10, score)}/10 | السعر: {fmt(price)} | " + ' + '.join(reasons)
                if send(msg): sent += 1
            time.sleep(0.1)
        except Exception as e:
            print(f'wyckoff {base} {e}')
    print(f'WYCKOFF checked={checked} watch={sent}', flush=True)
    return sent, checked

def get_macro():
    out = []
    try:
        d = requests.get('https://api.alternative.me/fng/', timeout=8).json()
        v = d['data'][0]
        out.append(f"Fear&Greed {v['value']} ({v['value_classification']})")
    except Exception as e:
        out.append('Fear&Greed غير متاح')
        print(f'[MACRO] fng {e}', flush=True)
    try:
        d = requests.get('https://api.coingecko.com/api/v3/global', timeout=8).json()['data']
        out.append(f"هيمنة BTC {d['market_cap_percentage']['btc']:.1f}%")
    except Exception as e:
        out.append('هيمنة BTC غير متاحة')
        print(f'[MACRO] dom {e}', flush=True)
    return ' | '.join(out)

def btc_analyze():
    try:
        c1 = get_klines('BTCUSDT', '60m', 80)
        c15 = get_klines('BTCUSDT', '15m', 80)
        c4 = get_klines('BTCUSDT', '4h', 60)
        cd = get_klines('BTCUSDT', '1d', 60)
        if len(c1) < 60 or len(c15) < 60 or len(c4) < 40 or len(cd) < 30:
            BTC_STATE[0] = 'غير معروف (بيانات ناقصة)'
            return BTC_STATE[0]
        price = PROOF['BTC'] if PROOF['BTC'] else c1[-1][3]
        r15 = rsi([c[3] for c in c15]); r1 = rsi([c[3] for c in c1])
        r4 = rsi([c[3] for c in c4]); rd = rsi([c[3] for c in cd])
        BTC_RSI15[0] = r15
        e7 = ema([c[3] for c in c1], 7); e25 = ema([c[3] for c in c1], 25)
        hi24 = max(c[1] for c in c1[-24:]); lo24 = min(c[2] for c in c1[-24:])
        chg24 = (price / c1[-25][3] - 1) * 100 if len(c1) >= 25 else 0
        trend = 'صاعد' if price > e7 > e25 else 'هابط' if price < e7 < e25 else 'عرضي'
        BTC_OK[0] = trend != 'هابط' or chg24 > -3
        BTC_STATE[0] = (f"{fmt(price)} | 24h {chg24:+.2f}% | اتجاه ساعة {trend} | RSI 15د {r15} ساعة {r1} 4س {r4} يومي {rd} | قمة 24س {fmt(hi24)} قاع {fmt(lo24)}")
        print(f'[BTC] {BTC_STATE[0]} ok={BTC_OK[0]}', flush=True)
        return BTC_STATE[0]
    except Exception as e:
        print(f'[BTC] {e}', flush=True)
        BTC_STATE[0] = 'غير معروف'
        return BTC_STATE[0]

def main():
    t0 = time.time()
    print('START SCAN', flush=True)
    load_tracker()
    fetch_proof_prices()
    uni = get_tickers()
    for k, v in uni.items():
        UNI_CHG[k] = v.get('chg', 0.0)
    btc_analyze()
    tracker_line = update_and_summarize_tracker(uni)
    top, skipped = ranked(uni, 300000, 80)
    print(f'TOP={len(top)} skipped={skipped}', flush=True)
    analyzed = []
    for base, info in top[:50]:
        a = analyze(base, info['price'], info['vol'])
        if a: analyzed.append(a)
        time.sleep(0.05)
    results = {}
    for name, fn in (('REVERSAL', lambda: run_reversal(top, uni)),
                     ('EARLY TREND', lambda: run_early_trend(top, uni, analyzed)),
                     ('MONEY FLOW', lambda: run_money_flow(top, uni)),
                     ('PRE-PUMP', lambda: run_pre_pump(top, uni)),
                     ('GAINERS', lambda: run_gainers(top, uni)),
                     ('CATALYST', lambda: run_catalyst(top, uni)),
                     ('BASE BREAKOUT', lambda: run_base_breakout(top, uni)),
                     ('SMC', lambda: run_smc(top, uni)),
                     ('RETEST', lambda: run_retest(top, uni)),
                     ('WYCKOFF', lambda: run_wyckoff(top, uni))):
        try:
            results[name] = fn()
        except Exception as e:
            print(f'[STRAT ERR] {name} {e}', flush=True)
            traceback.print_exc()
            results[name] = (0, 0)
    # ترتيب الدخولات: الأقوى تقييمًا الأول، وحد أقصى 3 في التشغيلة
    ENTRY_RECORDS.sort(key=lambda r: (-r.get('score', 0), r.get('sym', '')))
    sent_entries = []
    for rec in ENTRY_RECORDS:
        _is_rev8 = 'REVERSAL' in rec['strat'].upper() and rec['score'] == 8
        if _has_active_conflict(rec['sym']) or any(r['sym'] == rec['sym'] for r in sent_entries):
            register_shadow(rec['sym'], rec['strat'], rec['score'], rec['msg'])
            STATS.setdefault('candidate_fates', []).append(f"{rec['sym']} [{rec['strat'].replace(' - ENTRY', '')}] تقييم {rec['score']:.0f}/10 راحت ظل: عملة نشطة أصلاً")
            continue
        if not _is_rev8 and sum(1 for r in sent_entries if not ('REVERSAL' in r['strat'].upper() and r['score'] == 8)) >= 3:
            register_shadow(rec['sym'], rec['strat'], rec['score'], rec['msg'])
            STATS.setdefault('candidate_fates', []).append(f"{rec['sym']} [{rec['strat'].replace(' - ENTRY', '')}] تقييم {rec['score']:.0f}/10 راحت ظل: فوق حد 3 دخولات")
            print(f"[SHADOW-OVERFLOW] {rec['sym']} {rec['score']}", flush=True)
            continue
        if rec['score'] < 9 and not _is_rev8:
            register_shadow(rec['sym'], rec['strat'], rec['score'], rec['msg'])
            STATS.setdefault('candidate_fates', []).append(f"{rec['sym']} [{rec['strat'].replace(' - ENTRY', '')}] تقييم {rec['score']:.0f}/10 راحت ظل: أقل من حد الإرسال 9")
            continue
        if 'EARLY TREND' in rec['strat'].upper() and sum(1 for r in sent_entries if 'EARLY TREND' in r['strat'].upper()) >= 2:
            register_shadow(rec['sym'], rec['strat'], rec['score'], rec['msg'])
            STATS.setdefault('candidate_fates', []).append(f"{rec['sym']} [{rec['strat'].replace(' - ENTRY', '')}] تقييم {rec['score']:.0f}/10 راحت ظل: حد ترند بدري دخولين في التشغيلة")
            continue
        _dg = None if _is_rev8 else danger_check(rec['sym'], 0)
        if _dg:
            STATS['vetoed'].append(f"{rec['sym']}/USDT اتلغت [خطر]: {_dg}")
            STATS.setdefault('candidate_fates', []).append(f"{rec['sym']} [{rec['strat'].replace(' - ENTRY', '')}] تقييم {rec['score']:.0f}/10 اتلغت خطر: {_dg}")
            register_shadow(rec['sym'], rec['strat'], rec['score'], rec['msg'])
            continue
        ok = _deliver_telegram(rec['msg'], to_channel=True)
        if ok:
            sent_entries.append(rec)
            STATS['entries'].append(f"{rec['head']} | التقييم: {rec['score']:.0f}/10")
            record_tracked_signal('ENTRY', rec['msg'])
            if rec.get('key'):
                STATE[rec['key']] = time.time(); save_state()
            ENTRY_COUNT[0] += 1
            time.sleep(0.5)
    dur = time.time() - t0
    tracker_line = tracker_summary_line()
    macro = get_macro()
    strat_line = ' | '.join(f"{k}: فحص {v[1]} {'مراقبة' if k in ('SMC', 'WYCKOFF') else 'مرشح دخول'} {v[0] if k in ('SMC', 'WYCKOFF') else STATS.get('candidate_attempts', {}).get(k, v[0])}" for k, v in results.items())
    watch_line = '\n'.join(STATS['watchlist'][:15]) if STATS['watchlist'] else 'لا يوجد'
    veto_line = '\n'.join(STATS['vetoed'][:10]) if STATS['vetoed'] else 'لا يوجد'
    entry_line = '\n'.join(STATS['entries'][:10]) if STATS['entries'] else 'لا يوجد'
    fate_line = '\n'.join(STATS.get('candidate_fates', [])[:12]) if STATS.get('candidate_fates') else 'لا يوجد'
    report = (f"📊 تقرير تشخيص شموع OKX | v11.21 REV-8ONLY | مدة الفحص {dur:.0f} ثانية\n"
              f"BTC: {BTC_STATE[0]}\n"
              f"إثبات الأسعار: {PROOF['note']}\n"
              f"ماكرو: {macro}\n"
              f"مصادر الشموع: {KLINE_SRC}\n"
              f"استراتيجيات: {strat_line}\n"
              f"دخولات اتبعتت ({len(sent_entries)}):\n{entry_line}\n"
              f"مراقبة:\n{watch_line}\n"
              f"ملغاة بالفيتو:\n{veto_line}\n"
              f"مصير مرشحين ما اتبعتوش:\n{fate_line}\n"
              f"{tracker_line}\n"
              f"{shadow_summary()}\n"
              f"آخر سبب منع: {STATS['last_reason'] or 'لا يوجد'}")
    send(report, is_report=True)
    send_tracking_message(uni)
    print(f'DONE dur={dur:.0f}s entries={len(sent_entries)}', flush=True)

if __name__ == '__main__':
    main()
