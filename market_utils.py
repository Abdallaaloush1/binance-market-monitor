"""Shared, conservative market-data helpers for the modular scanner."""
from __future__ import annotations
from datetime import datetime, timezone
import json, os, tempfile

STABLE_BASES = {"USDT","USDC","USDE","DAI","FDUSD","TUSD","USDG","USDGO","USDO","USDD","USDP","GUSD","FRAX","LUSD","SUSDE","USDS","PYUSD","EUR","EURI","EURC","EURT","XUSD","USD1"}

# Known tokenized equities / ETFs / stock-linked RWA assets.
# This is a deny-list supplement; exchange market metadata checks below are the primary signal.
TOKENIZED_STOCK_BASES = {
    "RBRKB", "RBRK", "RNVDA", "RAAPL", "RMSFT", "RTSLA", "RGOOG", "RGOOGL",
    "RAMZN", "RMETA", "RCOIN", "RHOOD", "RPLTR", "RAMD", "RINTC", "RABNB",
    "RJPM", "RSPY", "RQQQ", "RSPX", "RNDX", "RDJI", "RTSM", "RARM", "RUAL",
    "RDAL", "RBA", "RCAT", "RHD", "RMA", "RVISA", "RMAST", "RPYPL", "RCRM",
    "RADBE", "RORCL", "RUNH", "RGDX", "RAVGO", "RIWM", "RTTWO", "RCRWD", "RTGT",
    "XNVDA", "XAAPL", "XTSLA", "XSPY", "XQQQ", "XMSFT", "XAMZN", "XGOOGL",
}

# Genuine crypto assets with X/R prefixes that must not be rejected by prefix rules.
X_CRYPTO = {"XRP","XLM","XMR","XTZ","XCH","XEC","XRD","XDC","XPR","XAI","XNO","XEM","XCN","XEN","XAVA","XAUT","XBT","XVS","XVG","XFT","XPLA","XPRT","XNY","XEP","XCAD","XDEFI","XDB","XKI","XMD","XNL","XRT"}
R_CRYPTO = {"RENDER","RUNE","ROSE","RAY","RLC","RNDR","RSR","RVN","RPL","REQ","RIF","RAD","RARE","RBN","RARI","RDNT","RATS","RNS","RBX","RNT","RING","RIDE","RND","RACA","RMRK","RWA","RHEA"}


def _market_text(market):
    """Collect descriptive metadata fields without serializing the full raw payload."""
    parts = []
    for key in ("type", "category", "name", "baseName", "quoteName", "description", "underlying", "instrumentType", "productType"):
        value = market.get(key)
        if isinstance(value, (str, int, float)):
            parts.append(str(value))
    info = market.get("info")
    if isinstance(info, dict):
        for key in ("symbolName", "displayName", "productName", "category", "type", "instType", "underlying", "assetType", "description", "baseName"):
            value = info.get(key)
            if isinstance(value, (str, int, float)):
                parts.append(str(value))
    return " ".join(parts).lower()


def is_crypto_usdt_market(symbol, market=None):
    if not isinstance(symbol, str) or "/USDT" not in symbol:
        return False
    market = market or {}
    base = symbol.split("/")[0].split(":")[0].upper()
    exchange_id = str(market.get("exchangeId") or "").lower()

    if base in STABLE_BASES or base.startswith("USD"):
        return False
    if base in TOKENIZED_STOCK_BASES:
        return False

    # Reject instruments whose exchange metadata identifies stocks, equities, ETFs,
    # tokenized securities, or RWA representations of listed shares.
    metadata = _market_text(market)
    blocked_terms = ("tokenized stock", "tokenised stock", "equity token", "stock token", "share token",
                     "tokenized equity", "tokenised equity", "etf token", "stock-linked", "rwa stock",
                     "equity", "shares", "stock")
    if any(term in metadata for term in blocked_terms):
        return False

    # On Bitget, its r-prefixed stock/RWA products share a naming convention.
    # Keep a conservative allowlist of known genuine R-prefix crypto assets.
    if exchange_id == "bitget" and base.startswith("R") and base not in R_CRYPTO:
        return False
    # X-prefixed tokenized equities are seen on several venues; preserve known crypto.
    if exchange_id in ("okx", "gate", "bitget") and base.startswith("X") and base not in X_CRYPTO:
        return False

    if market.get("active") is False:
        return False
    if market.get("spot") is False and market.get("swap") is False:
        return False
    if base.endswith(("3L", "3S", "5L", "5S", "UP", "DOWN", "BULL", "BEAR")):
        return False
    return True


def top_liquid_markets(exchange, tickers=None, limit=150, min_quote_volume=2_000_000):
    """Top N distinct base assets by quote volume, retaining the best market per base."""
    tickers = tickers if tickers is not None else exchange.fetch_tickers()
    markets = getattr(exchange, "markets", {}) or {}
    best = {}
    for symbol, ticker in tickers.items():
        market = dict(markets.get(symbol, {}))
        market["exchangeId"] = getattr(exchange, "id", "")
        if not is_crypto_usdt_market(symbol, market):
            continue
        volume = ticker.get("quoteVolume")
        try:
            volume = float(volume or 0)
        except (TypeError, ValueError):
            continue
        if volume < min_quote_volume:
            continue
        base = symbol.split("/")[0].split(":")[0].upper()
        # Prefer swap market when volumes tie; otherwise highest reported quote volume.
        candidate = (volume, bool(market.get("swap")), symbol, ticker)
        if base not in best or candidate[:2] > best[base][:2]:
            best[base] = candidate
    ordered = sorted(best.values(), key=lambda x: x[0], reverse=True)[:limit]
    return [(sym, vol, ticker) for vol, _, sym, ticker in ordered]


def closed_ohlcv(exchange, symbol, timeframe="1h", limit=220, now_ms=None):
    """Return only candles whose close time is not in the future/current interval."""
    rows = exchange.fetch_ohlcv(symbol, timeframe, limit=limit)
    if not rows:
        return []
    duration = exchange.parse_timeframe(timeframe) * 1000
    now_ms = now_ms or exchange.milliseconds()
    return [r for r in rows if len(r) >= 6 and int(r[0]) + duration <= now_ms]


def atomic_json_write(path, data):
    directory = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(prefix=".tmp_state_", dir=directory, text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def ema(values, period):
    if len(values) < period:
        return None
    value = sum(values[:period]) / period
    alpha = 2 / (period + 1)
    for item in values[period:]:
        value = item * alpha + value * (1-alpha)
    return value


def rsi(values, period=14):
    if len(values) < period + 1:
        return None
    changes = [values[i] - values[i-1] for i in range(1, len(values))]
    gains = [max(x, 0) for x in changes]
    losses = [max(-x, 0) for x in changes]
    avg_g = sum(gains[:period]) / period
    avg_l = sum(losses[:period]) / period
    for i in range(period, len(changes)):
        avg_g = (avg_g*(period-1)+gains[i])/period
        avg_l = (avg_l*(period-1)+losses[i])/period
    if avg_l == 0:
        return 100.0
    return 100 - 100/(1+avg_g/avg_l)


def aggregate_ohlcv(rows, factor=4):
    """Aggregate already-closed 1h candles into true 4h OHLCV buckets."""
    out=[]
    for i in range(0, len(rows)-factor+1, factor):
        chunk=rows[i:i+factor]
        if len(chunk) != factor:
            continue
        out.append([chunk[0][0], chunk[0][1], max(x[2] for x in chunk), min(x[3] for x in chunk), chunk[-1][4], sum(x[5] for x in chunk)])
    return out

def collect_global_universe(exchange_names, min_quote_volume=2_000_000, limit=150):
    """Build one global top-150 base-asset universe across exchanges, then map markets."""
    import ccxt
    instances={}
    rows=[]
    for name in exchange_names:
        try:
            ex=getattr(ccxt, name)({"enableRateLimit": True, "timeout": 20000})
            ex.load_markets()
            tickers=ex.fetch_tickers()
            instances[name]=ex
            for symbol, volume, ticker in top_liquid_markets(ex, tickers, limit=10000, min_quote_volume=min_quote_volume):
                base=symbol.split("/")[0].split(":")[0].upper()
                rows.append((volume, base, name, symbol, ticker))
        except Exception as exc:
            print(f"Universe {name} error: {exc}")
    best={}
    for row in rows:
        volume,base,*_=row
        if base not in best or volume>best[base][0]:
            best[base]=row
    selected=set(x[1] for x in sorted(best.values(), key=lambda x:x[0], reverse=True)[:limit])
    mapped={name:[] for name in instances}
    for volume,base,name,symbol,ticker in rows:
        if base in selected:
            mapped[name].append((symbol,volume,ticker))
    for name in mapped:
        # A base can have spot and swap markets. Prefer highest quote volume market per base.
        per_base={}
        for item in mapped[name]:
            base=item[0].split("/")[0].split(":")[0].upper()
            if base not in per_base or item[1]>per_base[base][1]:
                per_base[base]=item
        mapped[name]=sorted(per_base.values(), key=lambda x:x[1], reverse=True)
    return instances, mapped, len(selected)
