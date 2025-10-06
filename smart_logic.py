# smart_logic.py — ULTRA FUSION v8 MAX+ — Binance SDK + CCXT Multi-Exchanges + Paper Demo + NewsPulse
# ====================================================================================================
import os, math, time, joblib, datetime, warnings, random, traceback, io, contextlib, sys, logging
from typing import Tuple, List, Dict, Any, Optional
import concurrent.futures as futures

import numpy as np
import pandas as pd

# ---- pandas_ta safe import (לא מפיל את המערכת אם חסר) ----
try:
    import pandas_ta as ta
except Exception:
    ta = None

import yfinance as yf
from zoneinfo import ZoneInfo

from index import users_collection, profits_collection

# === Alpaca הוסר/מנוטרל בבילד זה ===
tradeapi = None  # שמור None כדי למנוע ייבוא/תלות

# ---- Binance SDK (קיים אצלך; נשמר) ----
from binance.client import Client as BClient
from binance.exceptions import BinanceAPIException

# ---- CCXT (מולטי־בורסות; נטען בעדינות) ----
try:
    import ccxt
except Exception:
    ccxt = None  # נמשיך בלעדיו אם לא מותקן

# ---- requests (ל-NewsPulse; נטען בעדינות) ----
try:
    import requests  # שימוש רק אם יש API KEY; אחרת ניטרלי
except Exception:
    requests = None

# ---------- השתקת yfinance ----------
try:
    logging.getLogger("yfinance").setLevel(logging.CRITICAL)
    logging.getLogger("yf").setLevel(logging.CRITICAL)
except Exception:
    pass

log = logging.getLogger("smart_logic")
logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")

# --------- קבועים קיימים (נשמרו) ---------
ALPACA_BASE_URL = "https://paper-api.alpaca.markets"
FEED_STOCKS     = os.getenv("ALPACA_FEED", "sip").lower()

SLEEP_BETWEEN_CALLS = 0.30
EXEC_MAX_RETRIES    = 3
EXEC_RETRY_BACKOFF  = 0.6
QTY_REDUCE_FACTOR   = 0.88

COOLDOWN_SEC = int(os.getenv("COOLDOWN_SEC", "90"))
ML_MODEL_PATH = "ml_model.pkl"
ml_model = joblib.load(ML_MODEL_PATH) if os.path.exists(ML_MODEL_PATH) else None

# --------- פרמטרי שדרוג/בקרה (חדשים + קיימים) ---------
MAX_WORKERS       = int(os.getenv("SCAN_MAX_WORKERS", "8"))
ENTER_SCORE       = float(os.getenv("ENTER_SCORE", "2.5"))
FALLBACK_SCORE    = float(os.getenv("FALLBACK_SCORE", "2.1"))
MIN_ENTER_SCORE   = float(os.getenv("MIN_ENTER_SCORE", "1.35"))
NO_TRADE_GUARD_MIN= int(os.getenv("NO_TRADE_GUARD_MIN", "15"))
MAX_OPEN_POS_PER_USER = int(os.getenv("MAX_OPEN_POS", "6"))
ATR_SIZER_ON      = os.getenv("ATR_SIZER_ON", "1") == "1"
ATR_SIZER_BUDGET_PCT = float(os.getenv("ATR_SIZER_BUDGET_PCT", "0.02"))

# v7.6 — דגל דמו (קיים)
DEMO_TRADES_ON = os.getenv("DEMO_TRADES_ON", "1") == "1"
DEMO_FEE_BPS   = float(os.getenv("DEMO_FEE_BPS", "0"))
DEMO_EASY_MODE = os.getenv("DEMO_EASY_MODE", "0") == "1"
warnings.filterwarnings("ignore", message=".*Calling float on a single element Series is deprecated.*")

# ===== [ADD v8+] פרמטרי Voting/Filters/News =====
VOTING_MIN_HITS           = int(os.getenv("VOTING_MIN_HITS", "3"))          # מינימום אינדיקטורים פעילים
VOTING_MIN_WEIGHT         = float(os.getenv("VOTING_MIN_WEIGHT", "2.6"))    # משקל מצטבר מינימלי
VOLUME_MIN_RVOL           = float(os.getenv("VOLUME_MIN_RVOL", "1.15"))     # נפח יחסי מינימלי
BTC_TREND_FILTER_ON       = os.getenv("BTC_TREND_FILTER_ON", "1") == "1"    # פילטר מגמת שוק
BTC_TREND_SYMBOL          = os.getenv("BTC_TREND_SYMBOL", "BTCUSD")         # לקונסיסטנטיות
OVERTRADING_MIN_GAP_MIN   = int(os.getenv("OVERTRADING_MIN_GAP_MIN", "3"))  # מרחק זמן בין קניות עוקבות

KELLY_LITE_ON             = os.getenv("KELLY_LITE_ON", "0") == "1"          # גודל פוזיציה לפי Kelly-lite
KELLY_EDGE_P              = float(os.getenv("KELLY_EDGE_P", "0.56"))        # הסתברות הצלחה מוערכת
KELLY_RR                  = float(os.getenv("KELLY_RR", "1.4"))             # יחס רווח/הפסד

TRAIL_ATR_MULT_BASE       = float(os.getenv("TRAIL_ATR_MULT_BASE", "0.55")) # בסיס מרחק טרייל מול ATR
BREAKEVEN_ARM_ATR         = float(os.getenv("BREAKEVEN_ARM_ATR", "0.8"))    # מתי להעלות ל־BE
TIME_CAP_LOW_MED_HIGH_MIN = os.getenv("TIME_CAP_LOW_MED_HIGH_MIN", "30,40,55")

ADAPT_WEIGHTS_ON          = os.getenv("ADAPT_WEIGHTS_ON", "1") == "1"
ADAPT_DECAY               = float(os.getenv("ADAPT_DECAY", "0.985"))         # דעיכה קלה למשקלים
ADAPT_BONUS               = float(os.getenv("ADAPT_BONUS", "0.08"))          # בונוס משקל לאינדיקטור מצליח

# --- News/Sentiment Gate (אופציונלי; לא מפיל אם אין API) ---
NEWS_PULSE_ON             = os.getenv("NEWS_PULSE_ON", "0") == "1"
NEWS_MIN_SCORE            = float(os.getenv("NEWS_MIN_SCORE", "-0.15"))      # אפשר גם שלילי קל, כדי לא לחסום יותר מדי
NEWS_MAX_AGE_MIN          = int(os.getenv("NEWS_MAX_AGE_MIN", "240"))        # עד כמה אחורה להביא חדשות
NEWSAPI_KEY               = os.getenv("NEWSAPI_KEY", "").strip()
FINNHUB_KEY               = os.getenv("FINNHUB_KEY", "").strip()

# ===== גלובל =====
STOP_FLAGS: Dict[int, bool] = {}
MUTE_FLAGS: Dict[int, bool] = {}
SILENT_SCAN_ERRORS = True
PROGRESS_CB = None

_open_positions: Dict[Tuple[int, str], Dict[str, Any]] = {}
_last_action_ts: Dict[Tuple[int, str], float] = {}     # cooldown per user+symbol
_last_any_trade_ts: Dict[int, float] = {}
_last_buy_ts: Dict[int, float] = {}                    # אנטי Over-Trading

# ===== Yahoo cache =====
_YF_CACHE: Dict[Tuple[str, str, str], Tuple[float, pd.DataFrame]] = {}
_YF_TTL_SEC = 20
YF_MAP = {
    "BTCUSD": "BTC-USD", "ETHUSD": "ETH-USD",
    "SOLUSD": "SOL-USD", "LTCUSD": "LTC-USD", "BNBUSD": "BNB-USD",
    "DOGEUSD": "DOGE-USD", "ADAUSD": "ADA-USD", "XRPUSD": "XRP-USD",
    "AVAXUSD": "AVAX-USD", "DOTUSD": "DOT-USD", "LINKUSD": "LINK-USD",
    "MATICUSD": "MATIC-USD", "ATOMUSD": "ATOM-USD", "NEARUSD": "NEAR-USD",
    "APTUSD": "APT-USD", "BCHUSD": "BCH-USD"
}

BLOCKED_HOURS_START = 0
BLOCKED_HOURS_END   = 7

def _progress(msg: str):
    if PROGRESS_CB:
        try: PROGRESS_CB(msg)
        except Exception: pass

def mute_user(user_id: Any):     MUTE_FLAGS[int(str(user_id))] = True
def unmute_user(user_id: Any):   MUTE_FLAGS.pop(int(str(user_id)), None)

def _sleep_s(s: float):
    try: time.sleep(max(0.0, s))
    except Exception: pass

def _norm_uid(user_id: Any) -> Any:
    try: return int(str(user_id).strip())
    except Exception: return user_id

def _tz_from_user(user: dict) -> str:
    return (user.get("tz") or "Asia/Jerusalem").strip()

def _is_blocked_time(user: dict) -> bool:
    app = (user.get("app") or "Paper").strip()
    if app == "Paper":
        return False
    try:
        tz = ZoneInfo(_tz_from_user(user))
    except Exception:
        tz = ZoneInfo("Asia/Jerusalem")
    now_local = datetime.datetime.now(tz)
    return BLOCKED_HOURS_START <= now_local.hour < BLOCKED_HOURS_END

def _next_local_midnight_utc(tz_name: str) -> datetime.datetime:
    try: tz = ZoneInfo(tz_name)
    except Exception: tz = ZoneInfo("Asia/Jerusalem")
    now_local = datetime.datetime.now(tz)
    tomorrow = (now_local + datetime.timedelta(days=1)).date()
    midnight_local = datetime.datetime.combine(tomorrow, datetime.time(0,0,0), tzinfo=tz)
    return midnight_local.astimezone(datetime.timezone.utc)

def _is_transient_err(e: Exception) -> bool:
    msg = str(e).lower()
    return any(h in msg for h in ("timeout","timed out","connection","rate","429","temporar","try again","capacity","too many","service unavailable"))

def _today_utc_str():
    return str(datetime.datetime.now(datetime.timezone.utc).date())

def _user_doc(uid: int):
    try: return users_collection.find_one({"user_id": _norm_uid(uid)}, {"__v":0, "_id":0}) or {}
    except Exception: return {}

def _insert_trade(uid: int, symbol: str, typ: str, invested: float, profit: float, app: str, hits=None):
    try:
        profits_collection.insert_one({
            "user_id": _norm_uid(uid),
            "symbol": symbol,
            "type": typ,
            "date": _today_utc_str(),
            "invested": float(invested),
            "profit": float(profit),
            "app": app or "unknown",
            "strategy_hits": list(hits or [])
        })
    except Exception as e:
        _progress(f"⚠️ DB insert error: {e}")

def _pnl_today(uid: int):
    try:
        rows = list(profits_collection.find(
            {"user_id": _norm_uid(uid), "date": _today_utc_str()},
            {"_id": 0, "type": 1, "invested": 1, "profit": 1}
        ))
        pnl = sum(float(r.get("profit", 0.0)) for r in rows)
        inv = sum(float(r.get("invested", 0.0)) for r in rows)
        return pnl, inv, rows
    except Exception:
        return 0.0, 0.0, []

def _set_pending_eod(uid: int, text: str, rows_summary: dict, close_msgs: list,
                     demo_history: Optional[list] = None,
                     demo_totals: Optional[dict] = None):
    try:
        payload = {
            "date_utc": _today_utc_str(),
            "summary_text": text,
            "pnl_today": float(rows_summary.get("pnl", 0.0)),
            "invested_today": float(rows_summary.get("inv", 0.0)),
            "close_msgs": close_msgs[-8:],
            "created_at_utc": datetime.datetime.now(datetime.timezone.utc)
        }
        if demo_history:
            payload["demo_history"] = demo_history[-200:]
        if demo_totals:
            payload["demo_totals"] = {
                "amount_in": float(demo_totals.get("amount_in", 0.0)),
                "amount_out": float(demo_totals.get("amount_out", 0.0)),
            }
        users_collection.update_one(
            {"user_id": _norm_uid(uid)},
            {"$set": {"pending_eod": payload}},
            upsert=False
        )
    except Exception as e:
        _progress(f"⚠️ set pending_eod failed: {e}")
# ===================== Yahoo (Silent Guard + Fallbacks) =====================
def _yf_silent_download(*, symbol: str, period: str, interval: str, prepost: bool=False) -> pd.DataFrame:
    try:
        buf1, buf2 = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(buf1), contextlib.redirect_stderr(buf2):
            df = yf.download(
                symbol, period=period, interval=interval,
                auto_adjust=False, progress=False, threads=False, prepost=prepost,
            )
        if isinstance(df, pd.DataFrame):
            return df
    except Exception:
        pass
    return pd.DataFrame()

def _yf_download_cached(symbol: str, period: str, interval: str) -> pd.DataFrame:
    yf_sym = YF_MAP.get(symbol, symbol)
    key = (yf_sym, period, interval)
    now = time.time()

    if key in _YF_CACHE:
        ts, df = _YF_CACHE[key]
        if now - ts <= _YF_TTL_SEC:
            return df.copy()

    df = _yf_silent_download(symbol=yf_sym, period=period, interval=interval, prepost=False)
    if df is None or df.empty:
        df = _yf_silent_download(symbol=yf_sym, period=period, interval=interval, prepost=True)

    if (df is None or df.empty) and interval == "1m":
        df5 = _yf_silent_download(symbol=yf_sym, period="5d", interval="1m", prepost=True)
        if df5 is not None and not df5.empty:
            try:
                if not isinstance(df5.index, pd.DatetimeIndex):
                    df5.index = pd.to_datetime(df5.index, errors="coerce")
                last_day = df5.index.normalize().max()
                df = df5[df5.index.normalize() == last_day]
            except Exception:
                pass

    if (df is None or df.empty) and interval == "1m":
        df = _yf_silent_download(symbol=yf_sym, period=period, interval="5m", prepost=True)

    if df is None or df.empty:
        if key in _YF_CACHE:
            return _YF_CACHE[key][1].copy()
        return pd.DataFrame()

    _YF_CACHE[key] = (now, df.copy())
    return df

def _yf_last_price(symbol: str) -> Optional[float]:
    try:
        yf_sym = YF_MAP.get(symbol, symbol)
        df = _yf_download_cached(yf_sym, period="1d", interval="1m")
        if (df is None) or df.empty or ("Close" not in df.columns):
            df = _yf_silent_download(symbol=yf_sym, period="5d", interval="1m", prepost=True)
        if df is not None and not df.empty:
            close_col = "Close" if "Close" in df.columns else ("close" if "close" in df.columns else None)
            if close_col:
                return float(pd.to_numeric(df[close_col], errors="coerce").dropna().iloc[-1])
    except Exception:
        pass
    return None

# ===================== ברוקרים בסיס =====================
class ClockView:
    def __init__(self, is_open: bool, next_open: str, next_close: str):
        self.is_open = is_open; self.next_open = next_open; self.next_close = next_close

class BrokerBase:
    def get_clock(self) -> ClockView: ...
    def list_assets(self, limit: int = 120) -> List[str]: ...
    def get_latest_price(self, symbol: str) -> Optional[float]: ...
    def get_bars_minute(self, symbol: str, limit: int = 200) -> pd.DataFrame: ...
    def submit_bracket_buy(self, symbol: str, qty: float, tp_price: float, sl_price: float): ...
    def submit_market_sell(self, symbol: str, qty: float): ...

# ===================== Alpaca מושבת (שמירת תאימות) =====================
class AlpacaBroker(BrokerBase):
    def __init__(self, *a, **k):
        raise RuntimeError("Alpaca live/paper disabled in this build")

# ===================== Binance Broker (SDK) =====================
class BinanceBroker(BrokerBase):
    def __init__(self, api_key: str, api_secret: str):
        self.c = BClient(api_key, api_secret)

    def get_clock(self) -> ClockView:
        now = datetime.datetime.now(datetime.timezone.utc)
        return ClockView(True, str(now), str(now + datetime.timedelta(hours=1)))

    def list_assets(self, limit: int = 120) -> List[str]:
        core = ["BTCUSDT","ETHUSDT","BNBUSDT","SOLUSDT","XRPUSDT","ADAUSDT","DOGEUSDT","AVAXUSDT",
                "DOTUSDT","LINKUSDT","MATICUSDT","LTCUSDT","ATOMUSDT","NEARUSDT","APTUSDT"]
        return core[:limit] or PaperBroker().list_assets(limit)

    def get_latest_price(self, symbol: str) -> Optional[float]:
        try_syms = [symbol, symbol.replace("USD","USDT")]
        for s in try_syms:
            try:
                r = self.c.get_symbol_ticker(symbol=s)
                px = float(r["price"])
                if px > 0:
                    return px
            except Exception:
                continue
        yf_sym = symbol if symbol.endswith("USD") else symbol.replace("USDT","USD")
        return _yf_last_price(yf_sym)

    def get_bars_minute(self, symbol: str, limit: int = 200) -> pd.DataFrame:
        try:
            sym = symbol if symbol.endswith("USDT") else symbol.replace("USD","USDT")
            kl = self.c.get_klines(symbol=sym, interval="1m", limit=min(limit, 1000))
            if not kl:
                raise RuntimeError("no klines")
            df = pd.DataFrame(kl, columns=[
                "open_time","open","high","low","close","volume","close_time",
                "_","_","_","_","_","_"
            ])
            df["time"]   = pd.to_datetime(df["open_time"], unit="ms", utc=True)
            for col in ["open","high","low","close","volume"]:
                df[col] = pd.to_numeric(df[col], errors="coerce")
            return df.set_index("time")[["open","high","low","close","volume"]]
        except Exception:
            yf_sym = YF_MAP.get(symbol, symbol)
            return PaperBroker().get_bars_minute(yf_sym, limit)

    def _round_qty(self, symbol: str, qty: float) -> float:
        try:
            sym = symbol if symbol.endswith("USDT") else symbol.replace("USD","USDT")
            info = self.c.get_symbol_info(sym)
            step = 1.0
            min_q = 0.0
            for f in info.get("filters", []):
                if f.get("filterType") == "LOT_SIZE":
                    step = float(f.get("stepSize", "1"))
                    min_q = float(f.get("minQty", "0"))
                    break
            q = max(float(qty), float(min_q))
            stepped = math.floor(q / step) * step
            if stepped < min_q:
                stepped = math.ceil(min_q / step) * step
            try:
                prec = max(0, -int(round(math.log10(step))))
            except Exception:
                prec = 8
            return float(f"{stepped:.{prec}f}")
        except Exception:
            return float(qty)

    def submit_bracket_buy(self, symbol: str, qty: float, tp_price: float, sl_price: float):
        try:
            sym = symbol if symbol.endswith("USDT") else symbol.replace("USD","USDT")
            q = self._round_qty(sym, float(qty))
            order = self.c.create_order(symbol=sym, side="BUY", type="MARKET", quantity=q)
            return {"orderId": order.get("orderId"), "status": order.get("status","FILLED"),
                    "client_order_id": order.get("clientOrderId","")}
        except BinanceAPIException as e:
            raise RuntimeError(f"binance order error: {e.message}")
        except Exception as e:
            raise RuntimeError(f"binance order error: {e}")

    def submit_market_sell(self, symbol: str, qty: float):
        try:
            sym = symbol if symbol.endswith("USDT") else symbol.replace("USD","USDT")
            q = self._round_qty(sym, float(qty))
            order = self.c.create_order(symbol=sym, side="SELL", type="MARKET", quantity=q)
            return {"orderId": order.get("orderId"), "status": order.get("status","FILLED"),
                    "client_order_id": order.get("clientOrderId","")}
        except BinanceAPIException as e:
            raise RuntimeError(f"binance sell error: {e.message}")
        except Exception as e:
            raise RuntimeError(f"binance sell error: {e}")

# ===================== CCXT Broker (מולטי־בורסות) =====================
class CCXTBroker(BrokerBase):
    """
    עטיפה אחידה לספוט עבור בורסות: Bybit, Kraken, MEXC, Bitstamp, OKX, KuCoin, Gate/GateIO, Coinbase (Advanced).
    """
    def __init__(self, exchange_id: str, api_key: str, api_secret: str, extras: Optional[dict] = None):
        if ccxt is None:
            raise RuntimeError("ccxt is not installed on this environment")
        self.exchange_id = str(exchange_id).lower()
        cfg = {
            "apiKey": api_key or "",
            "secret": api_secret or "",
            "enableRateLimit": True,
            "options": {"defaultType": "spot"},
            "timeout": 20000,
        }
        extras = extras or {}
        if extras.get("passphrase"):   cfg["password"] = extras["passphrase"]
        if extras.get("password"):     cfg["password"] = extras["password"]
        if extras.get("api_passphrase"): cfg["password"] = extras["api_passphrase"]
        if extras.get("uid"):          cfg["uid"] = extras["uid"]
        if extras.get("subaccount"):   cfg["headers"] = {"FTX-SUBACCOUNT": extras["subaccount"]}
        if self.exchange_id in ("bybit","okx","kucoin","gate","gateio"):
            cfg["options"] = {**cfg.get("options", {}), "defaultType": "spot"}
        self.x = getattr(ccxt, self.exchange_id)(cfg)

        try:
            self.markets = self.x.load_markets()
        except Exception:
            self.markets = {}

    def get_clock(self) -> ClockView:
        now = datetime.datetime.now(datetime.timezone.utc)
        return ClockView(True, str(now), str(now + datetime.timedelta(hours=1)))

    def _pick_usd_markets(self, limit: int) -> List[str]:
        if not self.markets:
            return ["BTC/USDT","ETH/USDT","SOL/USDT","XRP/USDT","ADA/USDT","DOGE/USDT"][:limit]
        syms = []
        for m, info in self.markets.items():
            try:
                if info.get("spot") and ("/USDT" in m or "/USD" in m):
                    syms.append(m)
            except Exception:
                continue
        syms = [s for s in syms if ":" not in s and "PERP" not in s and "SWAP" not in s]
        return syms[:limit] or ["BTC/USDT","ETH/USDT"][:limit]

    def list_assets(self, limit: int = 120) -> List[str]:
        return self._pick_usd_markets(limit)

    def _to_ccxt_symbol(self, symbol: str) -> str:
        if "/" in symbol:
            return symbol
        if symbol.endswith("USDT"):
            return symbol[:-4] + "/USDT"
        if symbol.endswith("USD"):
            return symbol[:-3] + "/USD"
        return symbol + "/USDT"

    def get_latest_price(self, symbol: str) -> Optional[float]:
        try:
            s = self._to_ccxt_symbol(symbol)
            t = self.x.fetch_ticker(s)
            px = float(t.get("last") or t.get("close") or 0)
            if px > 0:
                return px
        except Exception:
            pass
        yf_sym = symbol if symbol.endswith("USD") else symbol.replace("USDT","USD")
        return _yf_last_price(yf_sym)

    def get_bars_minute(self, symbol: str, limit: int = 200) -> pd.DataFrame:
        try:
            s = self._to_ccxt_symbol(symbol)
            lim = int(min(max(10, limit or 200), 1000))
            ohlcv = self.x.fetch_ohlcv(s, timeframe="1m", limit=lim)
            if not ohlcv:
                raise RuntimeError("no ohlcv")
            df = pd.DataFrame(ohlcv, columns=["time","open","high","low","close","volume"])
            df["time"] = pd.to_datetime(df["time"], unit="ms", utc=True)
            for c in ["open","high","low","close","volume"]:
                df[c] = pd.to_numeric(df[c], errors="coerce")
            return df.set_index("time")[["open","high","low","close","volume"]]
        except Exception:
            yf_sym = YF_MAP.get(symbol, symbol)
            return PaperBroker().get_bars_minute(yf_sym, limit)

    def _round_qty(self, symbol: str, qty: float) -> float:
        try:
            s = self._to_ccxt_symbol(symbol)
            m = self.markets.get(s) or self.x.market(s)
            step = float(m.get("precision", {}).get("amount", 0))
            min_amt = float((m.get("limits", {}).get("amount", {}) or {}).get("min", 0)) or 0.0
            q = max(float(qty), min_amt or 0.0)
            if step and step > 0:
                prec = max(0, int(round(-math.log10(step))))
                return float(f"{q:.{prec}f}")
            return float(q)
        except Exception:
            return float(qty)

    def submit_bracket_buy(self, symbol: str, qty: float, tp_price: float, sl_price: float):
        try:
            s = self._to_ccxt_symbol(symbol)
            q = self._round_qty(s, float(qty))
            o = self.x.create_order(s, type="market", side="buy", amount=q)
            return {"id": o.get("id"), "status": o.get("status","closed"), "client_order_id": o.get("clientOrderId","")}
        except Exception as e:
            raise RuntimeError(f"{self.exchange_id} order error: {e}")

    def submit_market_sell(self, symbol: str, qty: float):
        try:
            s = self._to_ccxt_symbol(symbol)
            q = self._round_qty(s, float(qty))
            o = self.x.create_order(s, type="market", side="sell", amount=q)
            return {"id": o.get("id"), "status": o.get("status","closed"), "client_order_id": o.get("clientOrderId","")}
        except Exception as e:
            raise RuntimeError(f"{self.exchange_id} sell error: {e}")

# ========================= אינדיקטורים + הרחבות =========================
def _coerce_numeric(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return df
    for c in ("open","high","low","close","volume"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["open","high","low","close"])
    if "volume" in df.columns: df["volume"] = df["volume"].fillna(0)
    else: df["volume"] = 0
    return df

def _resample_5m(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    d = df.copy()
    try:
        if not isinstance(d.index, pd.DatetimeIndex):
            d.index = pd.to_datetime(d.index, utc=True, errors="coerce")
    except Exception:
        pass
    d = d.rename(columns={"open":"Open","high":"High","low":"Low","close":"Close","volume":"Volume"})
    g = d.resample("5T").agg({"Open":"first","High":"max","Low":"min","Close":"last","Volume":"sum"}).dropna()
    g = g.rename(columns={"Open":"open","High":"high","Low":"low","Close":"close","Volume":"volume"})
    return _coerce_numeric(g)

def _ema(series: pd.Series, span: int) -> pd.Series:
    try: return series.ewm(span=span, adjust=False).mean()
    except Exception: return pd.Series(index=series.index, dtype=float)

def _sma(series: pd.Series, window: int) -> pd.Series:
    try: return series.rolling(window).mean()
    except Exception: return pd.Series(index=series.index, dtype=float)

def _rsi(close: pd.Series, length: int = 14) -> pd.Series:
    try:
        delta = close.diff()
        gain = (delta.clip(lower=0)).rolling(length).mean()
        loss = (-delta.clip(upper=0)).rolling(length).mean()
        rs = gain / (loss.replace(0, np.nan))
        rsi = 100 - (100 / (1 + rs))
        return rsi.fillna(method="bfill").fillna(50.0)
    except Exception:
        return pd.Series(index=close.index, dtype=float)

def _bb(close: pd.Series, length: int = 20, n: float = 2.0) -> Tuple[pd.Series, pd.Series, pd.Series]:
    try:
        ma = close.rolling(length).mean()
        sd = close.rolling(length).std(ddof=0)
        up = ma + n*sd
        low = ma - n*sd
        width = (up - low) / (ma.replace(0, np.nan))
        return up, low, width
    except Exception:
        idx = close.index
        return pd.Series(index=idx), pd.Series(index=idx), pd.Series(index=idx)

def _atr(high: pd.Series, low: pd.Series, close: pd.Series, length: int = 14) -> pd.Series:
    try:
        prev_close = close.shift(1)
        tr = pd.concat([
            (high - low).abs(),
            (high - prev_close).abs(),
            (low - prev_close).abs()
        ], axis=1).max(axis=1)
        return tr.rolling(length).mean()
    except Exception:
        return pd.Series(index=close.index, dtype=float)

def _macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> Tuple[pd.Series, pd.Series, pd.Series]:
    try:
        ema_f = _ema(close, fast)
        ema_s = _ema(close, slow)
        macd = ema_f - ema_s
        macd_sig = _ema(macd, signal)
        hist = macd - macd_sig
        return macd, macd_sig, hist
    except Exception:
        idx = close.index
        z = pd.Series(index=idx, dtype=float)
        return z, z, z

def _vwap(df: pd.DataFrame) -> pd.Series:
    try:
        typical = (df["high"] + df["low"] + df["close"]) / 3.0
        cum_vol = df["volume"].cumsum().replace(0, np.nan)
        cum_tpv = (typical * df["volume"]).cumsum()
        return (cum_tpv / cum_vol)
    except Exception:
        return pd.Series(index=df.index, dtype=float)

def _di_adx(df: pd.DataFrame, length: int = 14) -> Tuple[pd.Series, pd.Series, pd.Series]:
    try:
        up_move = df["high"].diff()
        down_move = -df["low"].diff()
        plus_dm = up_move.where((up_move > down_move) & (up_move > 0), 0.0)
        minus_dm = down_move.where((down_move > up_move) & (down_move > 0), 0.0)
        tr = _atr(df["high"], df["low"], df["close"], length=1)
        tr_s = tr.rolling(length).sum().replace(0, np.nan)
        plus_di = 100 * (plus_dm.rolling(length).sum() / tr_s)
        minus_di = 100 * (minus_dm.rolling(length).sum() / tr_s)
        dx = 100 * (abs(plus_di - minus_di) / (plus_di + minus_di).replace(0, np.nan))
        adx = dx.rolling(length).mean()
        return plus_di, minus_di, adx
    except Exception:
        idx = df.index
        z = pd.Series(index=idx, dtype=float)
        return z, z, z

def _keltner(df: pd.DataFrame, ema_len: int = 20, atr_len: int = 10, mult: float = 1.5) -> Tuple[pd.Series, pd.Series]:
    try:
        mid = _ema(df["close"], ema_len)
        rng = _atr(df["high"], df["low"], df["close"], atr_len)
        up = mid + mult * rng
        low = mid - mult * rng
        return up, low
    except Exception:
        idx = df.index
        z = pd.Series(index=idx, dtype=float)
        return z, z

def _donchian(df: pd.DataFrame, length: int = 20) -> Tuple[pd.Series, pd.Series, pd.Series]:
    try:
        up = df["high"].rolling(length).max()
        low = df["low"].rolling(length).min()
        mid = (up + low) / 2.0
        return up, low, mid
    except Exception:
        idx = df.index
        z = pd.Series(index=idx, dtype=float)
        return z, z, z

def _psar(df: pd.DataFrame, af: float = 0.02, af_max: float = 0.2) -> pd.Series:
    try:
        high, low = df["high"].values, df["low"].values
        n = len(df)
        psar = np.zeros(n); bull = True
        ep = high[0]; sar = low[0]; afc = af
        psar[0] = sar
        for i in range(1, n):
            sar = sar + afc * (ep - sar)
            if bull:
                sar = min(sar, low[i-1])
                if high[i] > ep:
                    ep = high[i]; afc = min(afc + af, af_max)
                if low[i] < sar:
                    bull = False; sar = ep; ep = low[i]; afc = af
            else:
                sar = max(sar, high[i-1])
                if low[i] < ep:
                    ep = low[i]; afc = min(afc + af, af_max)
                if high[i] > sar:
                    bull = True; sar = ep; ep = high[i]; afc = af
            psar[i] = sar
        return pd.Series(psar, index=df.index, dtype="float64")
    except Exception:
        return pd.Series(index=df.index, dtype=float)

def _stc(close: pd.Series, fast: int = 23, slow: int = 50, signal: int = 10, cycle: int = 10) -> pd.Series:
    try:
        ema_f = _ema(close, fast)
        ema_s = _ema(close, slow)
        macd = ema_f - ema_s
        low = macd.rolling(cycle).min()
        high = macd.rolling(cycle).max()
        k = 100 * (macd - low) / (high - low).replace(0, np.nan)
        stc_val = _ema(k.fillna(0), signal)
        return stc_val
    except Exception:
        return pd.Series(index=close.index, dtype=float)

# ---------- עזרי הודעות/ולידציות לבינאנס ו-CCXT ----------
def _friendly_auth_msg(app: str, err_text: str) -> str:
    t = (err_text or "").lower()
    base = f"❌ {app}: "
    if any(k in t for k in ["invalid api-key", "api-key format", "-2015", "api-key or secret", "invalid signature"]):
        return base + "מפתח/סוד API שגויים. ודא שהמפתחות הוזנו נכון."
    if any(k in t for k in ["no such api key", "key not found", "api key not found"]):
        return base + "לא נמצא API Key בחשבון. צור מפתח חדש והפעל הרשאות מסחר."
    if any(k in t for k in ["permission", "insufficient privilege", "trading not enabled", "read-only"]):
        return base + "חסרות הרשאות מסחר למפתח. נא לאפשר SPOT TRADE/READ בהתאם."
    if any(k in t for k in ["ip", "ip address", "not whitelisted"]):
        return base + "ה־IP של השרת לא מאושר למפתח. הוסף לרשימת ההיתר בלוח הבקרה של הבורסה."
    if any(k in t for k in ["timestamp", "recvwindow", "nonce", "invalid time"]):
        return base + "בעיית סנכרון שעון/nonce. ודא שהשרת מסונכרן NTP ו־recvWindow תקין."
    return base + "שגיאת אימות/חיבור. בדוק מפתחות והרשאות בחשבון."

def _friendly_amount_msg(app: str, err_text: str) -> str:
    t = (err_text or "").lower()
    base = f"❌ {app}: "
    if any(k in t for k in ["insufficient", "not enough balance", "account has insufficient"]):
        return base + "יתרה לא מספקת לביצוע העסקה. בדוק יתרה או הקטן כמות."
    if any(k in t for k in ["min notional", "minnotional", "below minimum", "min amount"]):
        return base + "הכמות/שווי העסקה מתחת למינימום המותר. הגדל כמות או בחר נכס אחר."
    if any(k in t for k in ["lot_size", "step size", "precision", "invalid quantity", "quantity less than"]):
        return base + "כמות לא תואמת את גודל הצעד (lot/precision). התאם את הכמות למדרגת הסימבול."
    return base + "שגיאה בכמות/סכום. בדוק יתרה, מינימום מסחר ודיוק כמות."

def _validate_amount_or_notify(uid: int, daily_target: float, max_daily_loss: float, app: str) -> bool:
    ok = True
    if not isinstance(daily_target, (int, float)) or daily_target <= 0:
        _notify(uid, f"❌ {app}: יעד יומי לא חוקי (daily_target). יש לספק מספר חיובי.")
        ok = False
    if not isinstance(max_daily_loss, (int, float)) or max_daily_loss <= 0:
        _notify(uid, f"❌ {app}: הפסד יומי מקסימלי לא חוקי (max_daily_loss). יש לספק מספר חיובי.")
        ok = False
    return ok

def _preflight_broker_check(uid: int, user: dict, broker: "BrokerBase") -> bool:
    app = (user.get("app") or "Paper").strip()
    try:
        if isinstance(broker, BinanceBroker):
            try:
                broker.c.get_account()
            except Exception as e:
                _notify(uid, _friendly_auth_msg("Binance", str(e)))
                return False
        elif "CCXTBroker" in broker.__class__.__name__:
            try:
                if hasattr(broker, "x"):
                    broker.x.fetch_balance()
            except Exception as e:
                exch = getattr(broker, "exchange_id", "CCXT")
                name = exch.upper() if exch else "CCXT"
                _notify(uid, _friendly_auth_msg(name, str(e)))
                return False
        return True
    except Exception as e:
        _notify(uid, f"❌ בדיקת התחברות נכשלה: {e}")
        return False

def _maybe_notify_specific_order_error(uid: int, app_label: str, err_text: str):
    msg = _friendly_amount_msg(app_label, str(err_text or ""))
    _notify(uid, msg)

# ---------- Factory (מזהה אפליקציה מהמשתמש) ----------
_CCXT_APP_MAP = {
    "Bybit": "bybit",
    "Kraken": "kraken",
    "MEXC": "mexc",
    "Bitstamp": "bitstamp",
    "OKX": "okx",
    "KuCoin": "kucoin",
    "Gate": "gate",
    "GateIO": "gateio",
    "Coinbase": "coinbase",
    "CoinbasePro": "coinbasepro",
    "CoinbaseAdvanced": "coinbaseadvanced",
}

def broker_factory(user: dict) -> "BrokerBase":
    app = (user.get("app") or "").strip()
    if app == "Binance":
        return BinanceBroker(user.get("api_key",""), user.get("api_secret","") or "")
    if app in _CCXT_APP_MAP and ccxt is not None:
        ex_id = _CCXT_APP_MAP[app]
        extras = {
            "passphrase": user.get("passphrase") or user.get("api_passphrase") or user.get("password"),
            "password": user.get("password"),
            "api_passphrase": user.get("api_passphrase"),
            "subaccount": user.get("subaccount"),
            "uid": user.get("uid"),
        }
        return CCXTBroker(ex_id, user.get("api_key",""), user.get("api_secret","") or "", extras)
    return PaperBroker("CRYPTO+STOCKS")

# ========================= אינדיקטורים/פיצ'רים לנייר =========================
def get_indicators(broker: "BrokerBase", symbol: str, limit: int = 200) -> Tuple[pd.DataFrame, pd.DataFrame]:
    try:
        df1 = broker.get_bars_minute(symbol, limit=max(120, limit or 200))
        if df1 is None or df1.empty or "close" not in df1.columns:
            return pd.DataFrame(), pd.DataFrame()
        df1 = _coerce_numeric(df1.copy())

        # 1m
        df1["ema_fast"] = _ema(df1["close"], 12)
        df1["ema_slow"] = _ema(df1["close"], 26)
        df1["sma50"]    = _sma(df1["close"], 50)
        df1["sma200"]   = _sma(df1["close"], 200)
        df1["rsi"]      = _rsi(df1["close"], 14)
        macd, macd_sig, macd_hist = _macd(df1["close"], 12, 26, 9)
        df1["macd"] = macd; df1["macd_signal"] = macd_sig; df1["macd_hist"] = macd_hist
        up, low, width = _bb(df1["close"], 20, 2.0)
        df1["bb_up"] = up; df1["bb_low"] = low; df1["bb_width"] = width
        df1["atr"] = _atr(df1["high"], df1["low"], df1["close"], 14)
        df1["vwap"] = _vwap(df1)
        pdi, mdi, adx = _di_adx(df1, 14)
        df1["+di"] = pdi; df1["-di"] = mdi; df1["adx"] = adx
        kc_up, kc_low = _keltner(df1, 20, 10, 1.5)
        df1["kc_up"] = kc_up; df1["kc_low"] = kc_low
        d_up, d_low, d_mid = _donchian(df1, 20)
        df1["high20"] = d_up; df1["donch_up"] = d_up; df1["donch_low"] = d_low; df1["donch_mid"] = d_mid
        df1["psar"] = _psar(df1)
        df1["stc"]  = _stc(df1["close"])
        df1["roc3"] = df1["close"].pct_change(3) * 100.0

        # 5m
        df5 = _resample_5m(df1)
        if not df5.empty:
            df5["ema_fast"] = _ema(df5["close"], 12)
            df5["ema_slow"] = _ema(df5["close"], 26)
            macd5, macd5_sig, macd5_hist = _macd(df5["close"], 12, 26, 9)
            df5["macd"] = macd5; df5["macd_signal"] = macd5_sig; df5["macd_hist"] = macd5_hist
            df5["rsi"] = _rsi(df5["close"], 14)
        return df1, df5
    except Exception:
        return pd.DataFrame(), pd.DataFrame()

# ========================= פילטר מגמת שוק (BTC/ETH) =========================
def _market_bullish(broker: "BrokerBase") -> bool:
    if not BTC_TREND_FILTER_ON:
        return True
    try:
        ok = True
        for sym in (BTC_TREND_SYMBOL, "ETHUSD"):
            df = broker.get_bars_minute(sym, limit=120)
            if df is None or df.empty:
                continue
            df = _coerce_numeric(df)
            ema_f = _ema(df["close"], 12)
            ema_s = _ema(df["close"], 26)
            if len(df.index) < 30 or pd.isna(ema_f.iloc[-1]) or pd.isna(ema_s.iloc[-1]):
                continue
            d5 = _resample_5m(df)
            if not d5.empty:
                ef5 = _ema(d5["close"], 12); es5 = _ema(d5["close"], 26)
                ok = ok and (ef5.iloc[-1] > es5.iloc[-1])
            ok = ok and (ema_f.iloc[-1] > ema_s.iloc[-1])
        return bool(ok)
    except Exception:
        return True

# ========================= News & Sentiment Pulse (אופציונלי) =========================
class NewsPulse:
    """
    שואב כותרות טריות ונותן ציון סנטימנט פשוט [-1..+1].
    אם אין requests/מפתח — מחזיר 0 (ניטרלי) ולא חוסם כניסה.
    ENV:
      NEWS_PULSE_ON=1
      NEWSAPI_KEY / FINNHUB_KEY
      NEWS_MAX_AGE_MIN (ברירת מחדל 240 דק')
    """
    def __init__(self, newsapi_key: str, finnhub_key: str, max_age_min: int = 240):
        self.newsapi_key = (newsapi_key or "").strip()
        self.finnhub_key = (finnhub_key or "").strip()
        self.max_age_min = int(max_age_min)

    def _now_iso(self):
        return datetime.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"

    def _since_iso(self):
        return (datetime.datetime.utcnow() - datetime.timedelta(minutes=self.max_age_min)).replace(microsecond=0).isoformat() + "Z"

    def _base_symbol(self, sym: str) -> str:
        # BTCUSDT -> BTC, AAPL -> AAPL
        if "/" in sym: sym = sym.split("/")[0]
        if sym.endswith("USDT"): sym = sym[:-4]
        if sym.endswith("USD"): sym = sym[:-3]
        return sym.upper()

    def score(self, symbol: str) -> float:
        if not NEWS_PULSE_ON or requests is None:
            return 0.0
        base = self._base_symbol(symbol)
        scores = []
        try:
            # ---- NewsAPI ----
            if self.newsapi_key:
                url = "https://newsapi.org/v2/everything"
                params = {
                    "q": base,
                    "language": "en",
                    "from": self._since_iso(),
                    "sortBy": "publishedAt",
                    "apiKey": self.newsapi_key,
                    "pageSize": 25,
                }
                r = requests.get(url, params=params, timeout=7)
                if r.ok:
                    data = r.json()
                    for a in (data.get("articles") or []):
                        title = (a.get("title") or "") + " " + (a.get("description") or "")
                        title_l = title.lower()
                        pos = sum(1 for w in ("beat","surge","record","upgrade","strong","rally","growth","bull") if w in title_l)
                        neg = sum(1 for w in ("miss","downgrade","cut","lawsuit","fraud","weak","drop","bear") if w in title_l)
                        if pos or neg:
                            scores.append((pos - neg) / max(1.0, pos + neg))
            # ---- Finnhub (אלטרנטיבי) ----
            if self.finnhub_key and base.isalpha() and len(base) <= 5:
                url = f"https://finnhub.io/api/v1/company-news?symbol={base}&from={self._since_iso()[:10]}&to={self._now_iso()[:10]}&token={self.finnhub_key}"
                r = requests.get(url, timeout=7)
                if r.ok:
                    arr = r.json() or []
                    for a in arr[-30:]:
                        h = (a.get("headline") or "") + " " + (a.get("summary") or "")
                        h_l = h.lower()
                        pos = sum(1 for w in ("beat","surge","record","upgrade","strong","rally","growth","bull") if w in h_l)
                        neg = sum(1 for w in ("miss","downgrade","cut","lawsuit","fraud","weak","drop","bear") if w in h_l)
                        if pos or neg:
                            scores.append((pos - neg) / max(1.0, pos + neg))
        except Exception:
            return 0.0
        if not scores:
            return 0.0
        return float(np.median(scores))

NEWS = NewsPulse(NEWSAPI_KEY, FINNHUB_KEY, NEWS_MAX_AGE_MIN)

# ========================= Voting/Weights =========================
def _hit(name: str, cond: bool, weight: float = 1.0):
    return (name, bool(cond), float(weight))

def _len_ge(df: pd.DataFrame, n: int) -> bool:
    try: return (df is not None) and (len(df.index) >= n)
    except Exception: return False

def _slope(series: pd.Series, lookback: int = 6) -> float:
    try:
        if len(series) > lookback and pd.notna(series.iloc[-1]) and pd.notna(series.iloc[-lookback-1]):
            return float(series.iloc[-1] - series.iloc[-lookback-1])
    except Exception: pass
    return 0.0

def _load_indicator_weights(uid: int) -> Dict[str, float]:
    try:
        doc = users_collection.find_one({"user_id": _norm_uid(uid)}, {"indicator_weights": 1, "_id": 0}) or {}
        w = dict(doc.get("indicator_weights") or {})
        for k in list(w.keys()):
            w[k] = float(w[k]) * ADAPT_DECAY
        return w
    except Exception:
        return {}

def _save_indicator_weights(uid: int, weights: Dict[str, float]):
    try:
        users_collection.update_one({"user_id": _norm_uid(uid)},
                                    {"$set": {"indicator_weights": {k: float(v) for k, v in weights.items()}}},
                                    upsert=True)
    except Exception:
        pass

def evaluate_strategies(df1: pd.DataFrame, df5: pd.DataFrame, uid: Optional[int] = None):
    hits: List[Tuple[str, bool, float]] = []
    if df1.empty: return [], 0.0, 0.0  # החזר גם rvol

    # יחס נפח
    rvol = 1.0
    try:
        med_v = float(df1["volume"].iloc[-20:].median()); cur_v = float(df1["volume"].iloc[-1])
        if med_v > 0: rvol = cur_v / med_v
    except Exception:
        pass

    x = df1.iloc[-1]
    # אותות ליבה + הרחבות
    scalp = (pd.notna(x.get("ema_fast")) and pd.notna(x.get("ema_slow")) and x.ema_fast > x.ema_slow) and \
            (pd.notna(x.get("macd")) and pd.notna(x.get("macd_signal")) and x.macd > x.macd_signal)
    hits.append(_hit("scalp_trend", scalp, 1.0))

    breakout = (pd.notna(x.get("high20")) and x.close > x.high20) and (pd.isna(x.get("vwap")) or x.close > x.vwap)
    hits.append(_hit("breakout20_vwap", breakout, 1.2))

    vwap_reclaim = False
    if "vwap" in df1.columns and _len_ge(df1, 2) and df1["vwap"].notna().iloc[-1] and df1["vwap"].notna().iloc[-2]:
        vwap_reclaim = (x.close > x.vwap) and (df1["close"].iloc[-2] < df1["vwap"].iloc[-2])
    hits.append(_hit("vwap_reclaim", vwap_reclaim, 0.9))

    squeeze_break = False
    if "bb_width" in df1.columns and "bb_up" in df1.columns:
        recent_width = df1["bb_width"].iloc[-20:].median() if df1["bb_width"].notna().any() else None
        if (recent_width is not None) and pd.notna(recent_width) and df1["bb_width"].notna().iloc[-1]:
            if float(df1["bb_width"].iloc[-1]) < float(recent_width) * 0.6:
                squeeze_break = pd.notna(x.get("bb_up")) and (x.close > x.bb_up)
    hits.append(_hit("bb_squeeze_break", squeeze_break, 1.1))

    mean_rev = (pd.notna(x.get("rsi")) and x.rsi < 35) and (_len_ge(df1, 2) and x.close > df1["close"].iloc[-2])
    hits.append(_hit("mean_reversion_bounce", mean_rev, 0.8))

    momentum_spike = (pd.notna(x.get("roc3")) and x.roc3 is not None and x.roc3 > 0.6)
    hits.append(_hit("momentum_spike", momentum_spike, 0.8))

    golden = (pd.notna(x.get("sma50")) and pd.notna(x.get("sma200")) and x.sma50 > x.sma200)
    hits.append(_hit("golden_cross", golden, 0.6))

    mfta = False
    if not df5.empty and "ema_fast" in df5.columns and "ema_slow" in df5.columns:
        m5 = df5.iloc[-1]
        mfta = (pd.notna(m5.ema_fast) and pd.notna(m5.ema_slow) and m5.ema_fast > m5.ema_slow) and \
               (pd.notna(x.ema_fast) and pd.notna(x.ema_slow) and x.ema_fast > x.ema_slow)
    hits.append(_hit("mtf_align_5m_1m", mfta, 1.0))

    adx_trend = (pd.notna(x.get("adx")) and x.adx >= 20) and (pd.notna(x.get("+di")) and pd.notna(x.get("-di")) and x["+di"] > x["-di"])
    hits.append(_hit("adx_trend", adx_trend, 0.9))

    keltner_bo = (pd.notna(x.get("kc_up")) and x.close > x.kc_up)
    hits.append(_hit("keltner_breakout", keltner_bo, 0.9))

    ema_pullback = (pd.notna(x.get("ema_fast")) and pd.notna(x.get("ema_slow")) and x.ema_fast > x.ema_slow) and \
                   (df1["low"].iloc[-1] <= x.ema_fast) and (_len_ge(df1, 1) and x.close > df1["open"].iloc[-1])
    hits.append(_hit("ema_pullback_cont", ema_pullback, 0.8))

    macd_uptick = False
    if "macd_hist" in df1.columns and _len_ge(df1, 2) and df1["macd_hist"].notna().iloc[-1] and df1["macd_hist"].notna().iloc[-2]:
        macd_uptick = df1["macd_hist"].iloc[-1] > df1["macd_hist"].iloc[-2] >= 0
    hits.append(_hit("macd_hist_uptick", macd_uptick, 0.7))

    vol_spike = False; rvol_ok = False
    try:
        med_v = float(df1["volume"].iloc[-20:].median()); cur_v = float(df1["volume"].iloc[-1])
        if med_v > 0:
            vol_spike = cur_v > med_v * 1.6
            rvol_ok   = (cur_v / med_v) > 1.3
    except Exception: pass
    hits.append(_hit("volume_spike", vol_spike, 0.6))
    hits.append(_hit("relative_volume>1.3", rvol_ok, 0.6))

    ema_vwap_stack = (pd.notna(x.get("ema_fast")) and pd.notna(x.get("ema_slow")) and pd.notna(x.get("vwap")) and
                      x.ema_fast > x.ema_slow and x.close > x.vwap and x.ema_fast > x.vwap)
    hits.append(_hit("ema_vwap_stack", ema_vwap_stack, 0.8))

    slope_ok = _slope(df1["ema_slow"], 6) > 0
    hits.append(_hit("ema21_slope_up", slope_ok, 0.6))

    lower_wick = False
    try:
        high = float(df1["high"].iloc[-1]); low = float(df1["low"].iloc[-1])
        open_ = float(df1["open"].iloc[-1]); close_ = float(df1["close"].iloc[-1])
        rng = max(1e-9, high - low)
        wick_lower = abs(min(open_, close_) - low)
        lower_wick = (wick_lower / rng) > 0.45 and (close_ >= open_)
    except Exception: pass
    hits.append(_hit("lower_wick_rejection", lower_wick, 0.5))

    rsi50_align = False
    if not df5.empty and "rsi" in df5.columns and pd.notna(df5["rsi"].iloc[-1]) and pd.notna(x.get("ema_fast")):
        rsi50_align = (df5["rsi"].iloc[-1] > 50) and (x.close > x.ema_fast)
    hits.append(_hit("rsi50_align_5m", rsi50_align, 0.7))

    # מורחבות
    donch_break = (pd.notna(x.get("donch_up")) and x.close > x.donch_up) and (pd.notna(x.get("adx")) and x.adx >= 20)
    hits.append(_hit("donchian_break_adx", donch_break, 1.15))
    stc_trend = (pd.notna(x.get("stc")) and x.stc > 50) and (pd.notna(x.get("rsi")) and x.rsi >= 50)
    hits.append(_hit("stc_rsi_trend", stc_trend, 0.95))
    macd_zero_ma = (pd.notna(x.get("macd")) and x.macd > 0) and \
                   (pd.notna(x.get("ema_fast")) and pd.notna(x.get("ema_slow")) and x.ema_fast > x.ema_slow)
    hits.append(_hit("macd_zero_ma_trend", macd_zero_ma, 0.9))
    psar_conf = (pd.notna(x.get("psar")) and x.close > x.psar) and \
                (pd.notna(x.get("ema_fast")) and pd.notna(x.get("ema_slow")) and x.ema_fast > x.ema_slow)
    hits.append(_hit("psar_confluence", psar_conf, 0.9))

    # ML
    ml_hit = False
    try:
        if ml_model is not None and not df1.empty:
            xrow = df1.iloc[-1]
            feat = pd.DataFrame([{
                "close": float(xrow.close),
                "rsi": float(xrow.rsi) if pd.notna(xrow.rsi) else 50.0,
                "ema_fast": float(xrow.ema_fast) if pd.notna(xrow.ema_fast) else float(xrow.close),
                "ema_slow": float(xrow.ema_slow) if pd.notna(xrow.ema_slow) else float(xrow.close),
                "macd_minus_signal": (float(xrow.macd) - float(xrow.macd_signal)) if (pd.notna(xrow.macd) and pd.notna(xrow.macd_signal)) else 0.0,
                "bb_width": (float(xrow.bb_up) - float(xrow.bb_low)) if (pd.notna(xrow.get("bb_up")) and pd.notna(xrow.get("bb_low"))) else 0.0,
                "atr": float(xrow.atr) if pd.notna(xrow.atr) else 0.0,
                "roc3": float(xrow.roc3) if pd.notna(xrow.roc3) else 0.0,
            }])
            p = float(ml_model.predict_proba(feat)[0, 1]) if hasattr(ml_model, "predict_proba") else float(ml_model.predict(feat)[0])
            ml_hit = p >= 0.55
    except Exception:
        ml_hit = False
    hits.append(_hit("ml_signal", ml_hit, 0.9))

    # התאמת משקלים אדפטיבית לפי משתמש
    if ADAPT_WEIGHTS_ON and uid is not None:
        w = _load_indicator_weights(uid)
        boosted = []
        for name, ok, base_w in hits:
            mul = float(w.get(name, 1.0))
            boosted.append((name, ok, base_w * max(0.5, min(2.5, mul))))
        hits = boosted

    score = sum(w for (_, ok, w) in hits if ok)
    return hits, float(score), float(rvol)
# =============================== SELL rules (v8) ===============================
def want_to_sell(df: pd.DataFrame, df5: pd.DataFrame, entry_price: float, trail: float, max_price: float,
                 opened_ts: float, tp_pct: float, risk_bias: str = "בינונית"):
    if df.empty: return False, trail, max_price, "no_df"
    x = df.iloc[-1]
    last_close = float(x.close)
    new_max = max(max_price, last_close)
    atr = float(x.atr) if pd.notna(x.get("atr")) else 0.0
    atr = atr if atr > 0 else max(0.0025 * last_close, 0.01)

    # מרחק טרייל דינמי
    min_gap = max(0.0001, TRAIL_ATR_MULT_BASE * atr)
    gain = max(0.0, new_max - float(entry_price))
    dyn_part = gain * 0.45
    new_trail = new_max - max(min_gap, dyn_part)

    # Break-even חכם
    be_trigger_by_atr = gain >= BREAKEVEN_ARM_ATR * atr
    be_trigger_by_pct = last_close >= float(entry_price) * (1.0 + tp_pct * 0.33)
    if be_trigger_by_atr or be_trigger_by_pct:
        new_trail = max(new_trail, float(entry_price) * 1.0008)

    # תנאי יציאה
    take_profit = last_close >= float(entry_price) * (1.0 + tp_pct)
    vwap_fail = (pd.notna(x.get("vwap")) and last_close < float(x.vwap) and float(entry_price) > float(x.vwap))
    macd_down = (pd.notna(x.get("macd")) and pd.notna(x.get("macd_signal")) and x.macd < x.macd_signal)
    rsi_over  = (pd.notna(x.get("rsi")) and x.rsi > 72)
    ema_flip  = (pd.notna(x.get("ema_fast")) and pd.notna(x.get("ema_slow")) and x.ema_fast < x.ema_slow)
    m5_fade = False
    if (df5 is not None) and (not df5.empty) and ("macd_hist" in df5.columns) and len(df5.index) >= 2 \
       and pd.notna(df5["macd_hist"].iloc[-1]) and pd.notna(df5["macd_hist"].iloc[-2]):
        m5_fade = (df5["macd_hist"].iloc[-1] < df5["macd_hist"].iloc[-2] < 0)

    # Time-Cap לפי סיכון
    low, med, high = [int(x.strip()) for x in TIME_CAP_LOW_MED_HIGH_MIN.split(",")]
    time_caps = {"נמוכה": low, "בינונית": med, "גבוהה": high}
    time_exit = (time.time() - float(opened_ts)) > (time_caps.get(risk_bias, med) * 60)

    trail_hit = last_close < new_trail
    reason = "keep"
    should = False
    for cond, tag in [
        (take_profit, "tp"),
        (trail_hit,   "trail"),
        (ema_flip,    "ema_flip"),
        (macd_down and rsi_over, "macd_rsi"),
        (vwap_fail,   "vwap_fail"),
        (m5_fade,     "m5_fade"),
        (time_exit,   "time_exit"),
    ]:
        if cond:
            should = True; reason = tag; break
    return should, new_trail, new_max, reason

# ========== יקום נכסים ==========
def build_universe(broker: "BrokerBase", risk_level: str) -> List[str]:
    try:
        base = broker.list_assets(limit=120) or []
    except Exception:
        base = []
    if not base:
        base = ["AAPL","MSFT","NVDA","TSLA","META","AMZN","SPY","QQQ","BTCUSD","ETHUSD"]

    scored = []
    for s in base:
        try:
            df = broker.get_bars_minute(s, limit=160)
            if df is None or df.empty or "close" not in df.columns:
                continue
            df = df.copy()
            df["ret"] = df["close"].pct_change(fill_method=None).fillna(0)
            vol = float(df["ret"].std()) * (60 ** 0.5)
            med_v = float(df["volume"].iloc[-60:].median()) if "volume" in df.columns and len(df) >= 60 else 0.0
            rvol = (float(df["volume"].iloc[-1]) / med_v) if med_v > 0 else 1.0
            slope = 0.0
            try:
                from sklearn.linear_model import LinearRegression
                X = np.arange(len(df.tail(30))).reshape(-1,1)
                y = df["close"].tail(30).values
                slope = float(LinearRegression().fit(X,y).coef_[0])
            except Exception:
                pass
            score = 0.55*vol + 0.30*rvol + 0.15*(1 if slope>0 else 0)
            scored.append((s, score))
        except Exception:
            continue
    scored.sort(key=lambda x: x[1], reverse=True)
    cap = {"נמוכה": 30, "בינונית": 45, "גבוהה": 60}.get(risk_level, 45)
    universe = [s for s, _ in scored[:cap]]

    # החזר את הסימבולים הפתוחים תמיד למעלה
    open_syms = {sym for (_, sym) in _open_positions.keys()}
    for sym in open_syms:
        if sym not in universe:
            universe.insert(0, sym)

    # רשת ביטחון: אם אין כלום, תחזיר בסיס סביר מה־base
    if not universe:
        fallback = ["AAPL","MSFT","NVDA","TSLA","QQQ","SPY","BTCUSD","ETHUSD","SOLUSD"]
        base_set = set(base)
        universe = [s for s in fallback if s in base_set][:cap] or base[:min(cap, 10)]

    return universe

# ========== עצירות ==========
def request_stop(uid: int, report: Optional[list] = None):
    STOP_FLAGS[_norm_uid(uid)] = True
    if report is not None: report.append("⏹️ הופעל Stop Flag למשתמש.")

def clear_stop(uid: int, report: Optional[list] = None):
    STOP_FLAGS.pop(_norm_uid(uid), None)
    if report is not None: report.append("▶️ הופעל Clear Stop למשתמש.")

# ========== PnL פתוח (אומדן) ==========
def _approx_open_pnl(uid: int, broker: "BrokerBase") -> float:
    est = 0.0
    for (kuid, sym), pos in list(_open_positions.items()):
        if kuid != _norm_uid(uid): continue
        try:
            last = broker.get_latest_price(sym)
            if last is None: continue
            qty = float(pos.get("qty", 0.0))
            entry = float(pos.get("entry", last))
            est += (last - entry) * qty
        except Exception:
            continue
    return est

# ========================= Paper Broker + Demo Wallet =========================
class PaperBroker(BrokerBase):
    def __init__(self, label: str = "PAPER"):
        self.label = label

    def get_clock(self) -> ClockView:
        now = datetime.datetime.now(datetime.timezone.utc)
        return ClockView(True, str(now), str(now + datetime.timedelta(hours=1)))

    def list_assets(self, limit: int = 120) -> List[str]:
        li = ["BTCUSD","ETHUSD","SOLUSD","AAPL","MSFT","NVDA","TSLA","QQQ","SPY","META","AMZN","AMD","NFLX","LTCUSD","BNBUSD"]
        return li[:limit]

    def get_latest_price(self, symbol: str) -> Optional[float]:
        return _yf_last_price(YF_MAP.get(symbol, symbol))

    def get_bars_minute(self, symbol: str, limit: int = 200) -> pd.DataFrame:
        yf_sym = YF_MAP.get(symbol, symbol)
        df = _yf_download_cached(yf_sym, period="5d", interval="1m")
        if df is None or df.empty:
            df = _yf_silent_download(symbol=yf_sym, period="1d", interval="1m", prepost=True)
        if df is None or df.empty:
            return pd.DataFrame()
        cols = {c.lower(): c for c in df.columns}
        out = pd.DataFrame({
            "open":  pd.to_numeric(df[cols.get("open","Open")], errors="coerce"),
            "high":  pd.to_numeric(df[cols.get("high","High")], errors="coerce"),
            "low":   pd.to_numeric(df[cols.get("low","Low")], errors="coerce"),
            "close": pd.to_numeric(df[cols.get("close","Close")], errors="coerce"),
            "volume":pd.to_numeric(df[cols.get("volume","Volume")], errors="coerce") if "Volume" in df.columns or "volume" in df.columns else 0
        }, index=pd.to_datetime(df.index, utc=True, errors="coerce"))
        out = out.dropna()
        return out.tail(int(min(max(20, limit or 200), 1200)))

class _DemoWallet:
    """
    ארנק דמו מצטבר:
    - סופר סכום כניסה (amount_in) וסכום יציאה (amount_out).
    - מנהל מלאי לכל סימבול (qty+avg) כדי לחשב PnL במכירה.
    - שומר היסטוריה ליום עבור הדוח.
    """
    def __init__(self):
        self.hist = []
        self.fees = DEMO_FEE_BPS / 10000.0
        self.total_in = 0.0
        self.total_out = 0.0
        # מצב פוזיציות לפי סימבול
        self.pos = {}  # { "BTCUSD": {"qty": float, "avg": float} }

    def buy(self, uid: int, sym: str, qty: float, price: float):
        qty = float(qty); price = float(price)
        cost = qty * price * (1 + self.fees)
        self.total_in += cost
        # עדכון מלאי ממוצע
        p = self.pos.get(sym, {"qty": 0.0, "avg": 0.0})
        new_qty = p["qty"] + qty
        new_avg = ((p["avg"] * p["qty"]) + (price * qty)) / new_qty if new_qty > 0 else price
        self.pos[sym] = {"qty": new_qty, "avg": new_avg}
        self.hist.append({
            "t": "BUY", "uid": _norm_uid(uid), "sym": sym,
            "qty": qty, "px": price, "amount_in": cost, "ts": time.time()
        })
        return True

    def sell(self, uid: int, sym: str, qty: float, price: float) -> float:
        qty = float(qty); price = float(price)
        proceeds = qty * price * (1 - self.fees)
        self.total_out += proceeds

        # חישוב רווח לפי ממוצע קניה
        pnl = 0.0
        p = self.pos.get(sym)
        if p and p["qty"] > 0:
            sell_qty = min(qty, p["qty"])
            pnl = (price - p["avg"]) * sell_qty
            # עדכון מלאי לאחר מכירה
            rem = p["qty"] - sell_qty
            if rem > 0:
                self.pos[sym] = {"qty": rem, "avg": p["avg"]}
            else:
                self.pos.pop(sym, None)

        self.hist.append({
            "t": "SELL", "uid": _norm_uid(uid), "sym": sym,
            "qty": qty, "px": price, "amount_out": proceeds,
            "pnl": pnl, "ts": time.time()
        })
        return float(pnl)

    def flush_history(self) -> list:
        h = self.hist[:]
        self.hist = []
        return h

    def snapshot_totals(self, reset: bool = True) -> tuple:
        """מחזיר (total_in, total_out); אם reset=True מאפס לאיפוס יומי."""
        t = (float(self.total_in), float(self.total_out))
        if reset:
            self.total_in = 0.0
            self.total_out = 0.0
        return t

_DEMO_WALLET = _DemoWallet()
# ========================= ביצוע הזמנות בטוחות =========================
def _notify(uid: int, text: str):
    try:
        log.info(f"[uid={_norm_uid(uid)}] {text}")
    except Exception:
        pass

def _place_bracket_buy_safely(broker: "BrokerBase", sym: str, qty: float, tp: float, sl: float, noisy: bool=True):
    q = float(qty)
    for i in range(EXEC_MAX_RETRIES):
        try:
            resp = broker.submit_bracket_buy(sym, q, tp, sl)
            status = str(resp.get("status","")).lower()
            if "rejected" in status:
                raise RuntimeError(f"order rejected: {resp}")
            return True, resp, q
        except Exception as e:
            if noisy: log.warning(f"BUY retry {i+1}/{EXEC_MAX_RETRIES} {sym}: {e}")
            if not _is_transient_err(e) and i >= 0:
                return False, str(e), 0.0
            time.sleep(EXEC_RETRY_BACKOFF * (i+1))
            q *= QTY_REDUCE_FACTOR
            q = max(q, 0.0)
    return False, "max retries exceeded", 0.0

def _place_market_sell_safely(broker: "BrokerBase", sym: str, qty: float, noisy: bool=True):
    q = float(qty)
    for i in range(EXEC_MAX_RETRIES):
        try:
            resp = broker.submit_market_sell(sym, q)
            status = str(resp.get("status","")).lower()
            if "rejected" in status:
                raise RuntimeError(f"order rejected: {resp}")
            return True, resp, q
        except Exception as e:
            if noisy: log.warning(f"SELL retry {i+1}/{EXEC_MAX_RETRIES} {sym}: {e}")
            if not _is_transient_err(e) and i >= 0:
                return False, str(e), 0.0
            time.sleep(EXEC_RETRY_BACKOFF * (i+1))
            q *= QTY_REDUCE_FACTOR
            q = max(q, 0.0)
    return False, "max retries exceeded", 0.0

# =========================== Over-Trading Guard ===========================
def _recent_action(uid: int, sym: str) -> bool:
    key = (_norm_uid(uid), sym)
    ts = _last_action_ts.get(key, 0.0)
    return (time.time() - ts) < COOLDOWN_SEC

def _touch_action(uid: int, sym: str):
    _last_action_ts[(_norm_uid(uid), sym)] = time.time()

# ========== חישוב כמות — ATR/Kelly-lite ==========
def _kelly_position(cash_target: float, last_price: float) -> float:
    try:
        p = max(0.50, min(0.75, KELLY_EDGE_P))
        rr = max(0.8, min(2.5, KELLY_RR))
        q = 1 - p
        b = rr
        f = max(0.0, min(0.25, (b*p - q) / max(1e-9, b)))
        dollars = cash_target * f
        return max(1.0, dollars / max(1e-9, last_price))
    except Exception:
        return max(1.0, (cash_target * 0.01) / max(1e-9, last_price))

def _calc_qty(broker: "BrokerBase", symbol: str, cash_target: float, last_price: float, df1: Optional[pd.DataFrame] = None) -> float:
    if KELLY_LITE_ON:
        base_qty = _kelly_position(cash_target, last_price)
    else:
        base_qty = max(1.0, (cash_target * ATR_SIZER_BUDGET_PCT) / max(1e-9, last_price))

    if ATR_SIZER_ON and df1 is not None and not df1.empty:
        atr = float(df1["atr"].iloc[-1]) if "atr" in df1.columns and pd.notna(df1["atr"].iloc[-1]) else None
        if atr and atr > 0:
            risk_dollars = max(1.0, cash_target * 0.01)
            atr_qty = risk_dollars / atr
            base_qty = max(base_qty, atr_qty * 0.35)

    if isinstance(broker, (BinanceBroker, CCXTBroker)):
        return max(0.000001, float(base_qty))
    return max(1.0, float(int(base_qty)))

def _adaptive_enter_threshold(universe_len: int, minutes_since_trade: float) -> float:
    if DEMO_EASY_MODE:
        return MIN_ENTER_SCORE  # בדמו קל – סף מינימלי
    raw = ENTER_SCORE if minutes_since_trade < NO_TRADE_GUARD_MIN else FALLBACK_SCORE
    adj = 0.05 if universe_len >= 40 else (-0.05 if universe_len <= 15 else 0.0)
    return max(MIN_ENTER_SCORE, raw + adj)

# =========================== סריקת נייר בודד ===========================
def _scan_symbol_once(uid: int, broker: "BrokerBase", sym: str, enter_score: float) -> Optional[Dict[str, Any]]:
    try:
        if _recent_action(uid, sym):
            return None
        df1, df5 = get_indicators(broker, sym)
        if df1.empty: return None

        # Voting + rVol + Trend filter
        hits, score, rvol = evaluate_strategies(df1, df5, uid=_norm_uid(uid))
        last_close = float(df1["close"].iloc[-1])

        # SELL?
        if (uid, sym) in _open_positions:
            pos = _open_positions[(uid, sym)]
            should, new_trail, new_max, reason = want_to_sell(
                df1, df5, pos["entry"], pos.get("trail", 0.0), pos.get("max_price", 0.0),
                pos.get("opened_ts", time.time()), tp_pct=0.02
            )
            pos["trail"] = new_trail; pos["max_price"] = new_max
            if should:
                _touch_action(uid, sym)
                return {"type": "SELL", "symbol": sym, "qty": pos["qty"], "price": last_close,
                        "reason": reason, "entry": pos["entry"], "hits": pos.get("hits", [])}

        # BUY?
        votes_on = [(n, w) for (n, ok, w) in hits if ok]
        hits_count = len(votes_on)
        weight_sum = sum(w for (_, w) in votes_on)
        # ספי כניסה קלים בדמו
        min_hits   = 1 if DEMO_EASY_MODE else VOTING_MIN_HITS
        min_weight = 0.6 if DEMO_EASY_MODE else VOTING_MIN_WEIGHT
        min_rvol   = 0.8 if DEMO_EASY_MODE else VOLUME_MIN_RVOL
        if (uid, sym) not in _open_positions and score >= enter_score:
            if hits_count >= min_hits and weight_sum >= min_weight and rvol >= min_rvol:
                if DEMO_EASY_MODE or _market_bullish(broker):
                    news_score = 0.0 if DEMO_EASY_MODE else NEWS.score(sym)
                    if DEMO_EASY_MODE or news_score >= NEWS_MIN_SCORE:
                        last_buy = _last_buy_ts.get(_norm_uid(uid), 0.0)
                        if (time.time() - last_buy) / 60.0 < OVERTRADING_MIN_GAP_MIN:
                            return None
                        _touch_action(uid, sym)
                        return {"type": "BUY", "symbol": sym, "score": score, "price": last_close, "hits": hits, "news": news_score}

                    # אנטי Over-Trading (פר-משתמש)
                    last_buy = _last_buy_ts.get(_norm_uid(uid), 0.0)
                    if (time.time() - last_buy) / 60.0 < OVERTRADING_MIN_GAP_MIN:
                        return None
                    _touch_action(uid, sym)
                    return {"type": "BUY", "symbol": sym, "score": score, "price": last_close, "hits": hits, "news": news_score}
    except Exception as e:
        if not SILENT_SCAN_ERRORS:
            _notify(uid, f"⚠️ שגיאה בסריקה {sym}: {e}")
    return None

# =========================== סגירה כפויה ===========================
def stop_all_and_report(uid: int, broker: "BrokerBase", reason: str = "STOP ALL"):
    uid = _norm_uid(uid)
    closed_msgs = []; total_realized = 0.0
    try:
        for (kuid, sym), pos in list(_open_positions.items()):
            if kuid != uid: continue
            qty = float(pos.get("qty", 0.0)); entry = float(pos.get("entry", 0.0))
            if qty <= 0: continue
            # DEMO
            if isinstance(broker, PaperBroker) and DEMO_TRADES_ON:
                last = broker.get_latest_price(sym) or entry
                pnl = _DEMO_WALLET.sell(uid, sym, qty, last)
                total_realized += pnl
                closed_msgs.append(f"✅ (DEMO) סגירה | {sym} | qty={qty} | pnl={pnl:.2f}")
                _insert_trade(uid, sym, "SELL_DEMO", entry * qty, pnl, "DemoWallet")
            else:
                ok, resp, qexec = _place_market_sell_safely(broker, sym, qty, False)
                if ok:
                    last = broker.get_latest_price(sym) or entry
                    pnl = (last - entry) * qexec
                    total_realized += pnl
                    closed_msgs.append(f"✅ סגירה | {sym} | qty={qexec} | pnl={pnl:.2f}")
                    _insert_trade(uid, sym, "SELL", entry * qexec, pnl, broker.__class__.__name__)
                else:
                    closed_msgs.append(f"❌ כשלון סגירה {sym}: {resp}")
            _open_positions.pop((uid, sym), None)
    except Exception as e:
        closed_msgs.append(f"⚠️ שגיאת stop_all: {e}")
    summary = f"⏹️ STOP ALL בוצע | רווח/הפסד כולל={total_realized:.2f} | סיבה={reason}"
    STOP_FLAGS[uid] = True
    return summary, closed_msgs

# ====== API ציבורי מהיר ======
def stop_and_liquidate(uid: int):
    user = _user_doc(uid)
    broker = broker_factory(user or {})
    summ, closes = stop_all_and_report(uid, broker, "AdminStop")
    _notify(uid, "🛑 עצירה ומימוש כל הפתוחות (Per-User)…")
    for m in closes[-6:]: _notify(uid, m)
    return summ

def force_close_user(uid: int):
    return stop_and_liquidate(uid)

def stop_and_liquidate_all():
    for user in users_collection.find({}, {"user_id":1, "_id":0}):
        try:
            uid = int(user["user_id"])
        except Exception:
            continue
        stop_and_liquidate(uid)

# =========================== לולאת ההשקעות הראשית ===========================
def start_investing(uid: int, amount_or_broker, risk_level: Optional[str] = None, *args, **kwargs):
    stop_event = kwargs.pop("stop_event", None)
    report: List[str] = kwargs.pop("report", [])
    user = _user_doc(uid)

    if hasattr(amount_or_broker, "get_bars_minute"):
        broker: "BrokerBase" = amount_or_broker
        daily_target = float(kwargs.pop("daily_target", user.get("amount", 500) or 500))
        max_daily_loss = float(kwargs.pop("max_daily_loss", max(25.0, daily_target * 0.5)))
        risk_level = risk_level or user.get("risk_level", "בינונית")
    else:
        amount = float(amount_or_broker or user.get("amount", 500) or 500)
        broker = broker_factory(user or {})
        daily_target = amount
        max_daily_loss = float(kwargs.pop("max_daily_loss", max(25.0, amount * 0.5)))
        risk_level = risk_level or user.get("risk_level", "בינונית")

    app_label = (user.get("app") or "Paper").strip()
    if not _validate_amount_or_notify(uid, daily_target, max_daily_loss, app_label):
        report.append("⛔ הופסק עקב ערכי יעד/הפסד לא חוקיים.")
        return "\n".join(report[-40:]) if report else "INVALID_AMOUNTS"

    tzname = _tz_from_user(user)
    end_time = _next_local_midnight_utc(tzname)

    is_demo_user = bool(user.get("demo")) or DEMO_TRADES_ON
    report.append(f"🚀 התחלת השקעות | יעד={daily_target}$ | הפסד יומי מקס'={max_daily_loss}$ | TZ={tzname} | DEMO={is_demo_user} | app={user.get('app','Paper')}")
    _notify(uid, "✅ התחלה — סורק שוק במקביל…")

    # Preflight
    if not isinstance(broker, PaperBroker):
        ok_pre = _preflight_broker_check(uid, user, broker)
        if not ok_pre:
            report.append("⛔ הופסק עקב כשל אימות/הרשאות מול הברוקר.")
            return "\n".join(report[-40:]) if report else "AUTH_FAIL"

    if uid not in _last_any_trade_ts:
        _last_any_trade_ts[uid] = time.time()

    close_msgs: List[str] = []
    try:
        while datetime.datetime.now(datetime.timezone.utc) < end_time:
            if STOP_FLAGS.get(_norm_uid(uid)):
                report.append("⏹️ נעצר לפי בקשה ידנית."); break
            if stop_event is not None and getattr(stop_event, "is_set", lambda: False)():
                report.append("⏹️ נעצר לפי stop_event."); break

            if _is_blocked_time(user):
                report.append("🌙 שעות חסומות (00:00–07:00 מקומית). מחכה…"); _sleep_s(60); continue

            universe = build_universe(broker, risk_level)
            if not universe:
                report.append("⚠️ אין נכסים ביקום. מחכה…"); _sleep_s(30); continue

            minutes_since_trade = (time.time() - _last_any_trade_ts.get(uid, 0)) / 60.0
            enter_score = _adaptive_enter_threshold(len(universe), minutes_since_trade)

            cand: List[Dict[str, Any]] = []
            with futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
                tasks = {ex.submit(_scan_symbol_once, uid, broker, sym, enter_score): sym for sym in universe}
                for f in futures.as_completed(tasks):
                    res = f.result()
                    if res: cand.append(res)

            # SELLs
            for c in [x for x in cand if x["type"] == "SELL"]:
                sym = c["symbol"]; qty = float(c["qty"]); last_price = float(c["price"])
                entry = float(c.get("entry", last_price))
                pos_hits = c.get("hits") or []

                if is_demo_user and isinstance(broker, PaperBroker):
                    pnl = _DEMO_WALLET.sell(uid, sym, qty, last_price)
                    _insert_trade(uid, sym, "SELL_DEMO", entry * qty, pnl, "DemoWallet")
                    _open_positions.pop((uid, sym), None)
                    _last_any_trade_ts[uid] = time.time()
                    msg = f"🔻 (DEMO) SELL | {sym} | qty={qty} | pnl={pnl:.2f} | סיבה={c['reason']}"
                    close_msgs.append(msg); _notify(uid, msg)

                    # עדכון משקלי אינדיקטורים
                    if ADAPT_WEIGHTS_ON and pos_hits:
                        w = _load_indicator_weights(uid)
                        for name, ok, base_w in pos_hits:
                            if ok and pnl > 0:
                                w[name] = float(w.get(name, 1.0)) * (1.0 + ADAPT_BONUS)
                        _save_indicator_weights(uid, w)
                else:
                    ok, resp, qexec = _place_market_sell_safely(broker, sym, qty, False)
                    if ok:
                        pnl = (last_price - entry) * qexec
                        _insert_trade(uid, sym, "SELL", entry * qexec, pnl, broker.__class__.__name__)
                        _open_positions.pop((uid, sym), None)
                        _last_any_trade_ts[uid] = time.time()
                        msg = f"🔻 SELL | {sym} | qty={qexec} | pnl={pnl:.2f} | סיבה={c['reason']}"
                        close_msgs.append(msg); _notify(uid, msg)

                        if ADAPT_WEIGHTS_ON and pos_hits:
                            w = _load_indicator_weights(uid)
                            for name, ok, base_w in pos_hits:
                                if ok and pnl > 0:
                                    w[name] = float(w.get(name, 1.0)) * (1.0 + ADAPT_BONUS)
                            _save_indicator_weights(uid, w)
                    else:
                        if not SILENT_SCAN_ERRORS:
                            _notify(uid, f"❌ כשלון מכירה {sym}: {resp}")
                        if isinstance(broker, BinanceBroker):
                            _maybe_notify_specific_order_error(uid, "Binance", str(resp))
                        elif "CCXTBroker" in broker.__class__.__name__:
                            exch = getattr(broker, "exchange_id", "CCXT")
                            _maybe_notify_specific_order_error(uid, exch.upper(), str(resp))

            # BUYs
            open_cnt = sum(1 for (k,s) in _open_positions.keys() if k == _norm_uid(uid))
            buy_candidates = [x for x in cand if x["type"] == "BUY"]
            buy_candidates.sort(key=lambda x: x.get("score", 0.0), reverse=True)

            for c in buy_candidates:
                if open_cnt >= MAX_OPEN_POS_PER_USER: break
                sym = c["symbol"]
                df1, _df5 = get_indicators(broker, sym, limit=240)
                if df1.empty: continue
                last_close = float(df1["close"].iloc[-1])
                qty = _calc_qty(broker, sym, daily_target, last_close, df1)

                if is_demo_user and isinstance(broker, PaperBroker):
                    _DEMO_WALLET.buy(uid, sym, qty, last_close)
                    _open_positions[(_norm_uid(uid), sym)] = {
                        "qty": qty, "entry": last_close, "opened_ts": time.time(),
                        "trail": 0.0, "max_price": last_close, "hits": c.get("hits", [])
                    }
                    _insert_trade(uid, sym, "BUY_DEMO", last_close * qty, 0.0, "DemoWallet", c.get("hits"))
                    _last_any_trade_ts[uid] = time.time()
                    _last_buy_ts[_norm_uid(uid)] = time.time()
                    open_cnt += 1
                    _notify(uid, f"✅ (DEMO) BUY | {sym} | qty={qty} | price={last_close:.4f} | news={c.get('news',0):+.2f}")
                else:
                    tp_price = last_close * 1.01
                    sl_price = last_close * 0.99
                    ok, resp, qexec = _place_bracket_buy_safely(broker, sym, qty, tp_price, sl_price, False)
                    if ok and qexec > 0:
                        _open_positions[(_norm_uid(uid), sym)] = {
                            "qty": qexec, "entry": last_close, "opened_ts": time.time(),
                            "trail": 0.0, "max_price": last_close, "hits": c.get("hits", [])
                        }
                        _insert_trade(uid, sym, "BUY", last_close * qexec, 0.0, broker.__class__.__name__, c.get("hits"))
                        _last_any_trade_ts[uid] = time.time()
                        _last_buy_ts[_norm_uid(uid)] = time.time()
                        open_cnt += 1
                        _notify(uid, f"✅ BUY | {sym} | qty={qexec} | price={last_close:.4f} | news={c.get('news',0):+.2f}")
                    else:
                        if not SILENT_SCAN_ERRORS:
                            _notify(uid, f"❌ כשלון קניה {sym}: {resp}")
                        if isinstance(broker, BinanceBroker):
                            _maybe_notify_specific_order_error(uid, "Binance", str(resp))
                        elif "CCXTBroker" in broker.__class__.__name__:
                            exch = getattr(broker, "exchange_id", "CCXT")
                            _maybe_notify_specific_order_error(uid, exch.upper(), str(resp))

            # Risk constraints
            closed, inv, _ = _pnl_today(uid)
            open_est = _approx_open_pnl(uid, broker)
            total_est = closed + open_est
            if total_est <= -abs(max_daily_loss):
                summ, closes = stop_all_and_report(uid, broker, "MaxDailyLoss")
                report.append(summ); [report.append(m) for m in closes]; close_msgs += closes; break
            if total_est >= daily_target:
                summ, closes = stop_all_and_report(uid, broker, "DailyTarget")
                report.append(summ); [report.append(m) for m in closes]; close_msgs += closes; break

            if datetime.datetime.now(datetime.timezone.utc) >= end_time:
                summ, closes = stop_all_and_report(uid, broker, "EndOfDay")
                report.append(summ); [report.append(m) for m in closes]; close_msgs += closes; break

            _sleep_s(10)

    finally:
        try:
            pnl, inv, _rows = _pnl_today(uid)
            text = "🏁 סיכום: " + (report[-1] if report else "הפסקת הרצה.")

            demo_hist = _DEMO_WALLET.flush_history() if DEMO_TRADES_ON else None
            demo_totals = None
            if DEMO_TRADES_ON:
                total_in, total_out = _DEMO_WALLET.snapshot_totals(reset=True)
                demo_totals = {
                    "amount_in": float(total_in),
                    "amount_out": float(total_out),
                    "net": float(total_out - total_in)  # NEW
                }

            _set_pending_eod(uid, text, {"pnl": pnl, "inv": inv}, close_msgs, demo_hist, demo_totals) 
        except Exception:
            pass
    report.append("🏁 סיום לולאת השקעות.")
    try:
        return "\n".join(report[-40:])
    except Exception:
        return "DONE"

# ======================= בדיקת חיבורים מהירה (/check) =======================
def get_alpaca_api(api_key: str, api_secret: str):
    raise RuntimeError("Alpaca API is disabled in this build")

def binance_account_overview(api_key: str, api_secret: str) -> Tuple[bool, Any]:
    try:
        c = BClient(api_key, api_secret)
        info = c.get_account()
        balances = {}
        for b in info.get("balances", []):
            free = float(b.get("free", "0") or 0)
            locked = float(b.get("locked", "0") or 0)
            q = free + locked
            if q > 0:
                balances[b["asset"]] = round(q, 8)
        perms = list(info.get("permissions", [])) or []
        return True, (balances, perms)
    except Exception as e:
        return False, str(e)

def ccxt_account_overview(app: str, api_key: str, api_secret: str, extras: Optional[dict] = None) -> Tuple[bool, Any]:
    if ccxt is None:
        return False, "ccxt not installed"
    try:
        ex_id = _CCXT_APP_MAP.get(app)
        if not ex_id:
            return False, f"unsupported app for ccxt: {app}"
        x = getattr(ccxt, ex_id)({
            "apiKey": api_key or "",
            "secret": api_secret or "",
            "enableRateLimit": True,
            "options": {"defaultType": "spot"},
            "timeout": 20000,
        })
        extras = extras or {}
        if extras.get("passphrase"): x.password = extras["passphrase"]
        if extras.get("password"):   x.password = extras["password"]
        if extras.get("api_passphrase"): x.password = extras["api_passphrase"]
        if extras.get("uid"):        x.uid = extras["uid"]
        bal = x.fetch_balance()
        total = bal.get("total") or {}
        clean = {k: float(v) for k, v in total.items() if (isinstance(v, (int,float)) and v)}
        return True, (clean, [])
    except Exception as e:
        return False, str(e)

def quick_check_brokers(user: dict) -> str:
    lines = []
    try:
        broker = broker_factory(user or {})
        app = (user.get("app") or "Paper").strip()
        is_demo = bool(user.get("demo")) or DEMO_TRADES_ON
        lines.append(f"🔌 Broker selected: {broker.__class__.__name__} (app={app}) | DEMO={is_demo}")

        if app in _CCXT_APP_MAP and ccxt is not None:
            ok, info = ccxt_account_overview(app, user.get("api_key",""), user.get("api_secret","") or "", {
                "passphrase": user.get("passphrase") or user.get("api_passphrase") or user.get("password"),
                "password": user.get("password"),
                "api_passphrase": user.get("api_passphrase"),
                "uid": user.get("uid"),
            })
            if ok and isinstance(info, tuple):
                bal = info[0]
                if bal:
                    show = list(bal.items())[:8]
                    lines.append("🏦 Balances: " + ", ".join(f"{a}:{q}" for a,q in show) + (" ..." if len(bal)>8 else ""))
            else:
                lines.append(f"ℹ️ account overview: {info}")

        universe = []
        try:
            universe = broker.list_assets(limit=10) or []
        except Exception as e:
            lines.append(f"⚠️ list_assets error: {e}")

        if not universe:
            lines.append("❌ לא התקבלו נכסים מהברוקר.")
            return "\n".join(lines)

        test_sym = universe[0]
        lines.append(f"🧪 בדיקה על {test_sym}")

        df = broker.get_bars_minute(test_sym, limit=60)
        if df is None or df.empty:
            lines.append("❌ get_bars_minute החזיר ריק.")
        else:
            lines.append(f"✅ קיבלנו {len(df)} נרות אחרונים.")

        lp = broker.get_latest_price(test_sym)
        if lp is None:
            lines.append("❌ get_latest_price=None (Fallback Yahoo פעיל).")
        else:
            lines.append(f"✅ מחיר אחרון: {lp}")

        if isinstance(broker, PaperBroker):
            uid = int(user.get("user_id", 0) or 0)
            _DEMO_WALLET.buy(uid, test_sym, 1.0, lp or 1.0)
            pnl = _DEMO_WALLET.sell(uid, test_sym, 1.0, (lp or 1.0) * 1.002)
            lines.append(f"✅ סימולציית BUY/SELL (DemoWallet) עברה. pnl≈{pnl:.4f}")
        else:
            lines.append("ℹ️ לא מבצע עסקה אמיתית על חשבון חי.")

        lines.append(f"ℹ️ ENTER_SCORE={ENTER_SCORE}, FALLBACK_SCORE={FALLBACK_SCORE}, MIN_ENTER_SCORE={MIN_ENTER_SCORE}, NO_TRADE_GUARD_MIN={NO_TRADE_GUARD_MIN}.")
        lines.append(f"ℹ️ Voting: VOTING_MIN_HITS={VOTING_MIN_HITS}, VOTING_MIN_WEIGHT={VOTING_MIN_WEIGHT}, RVOL≥{VOLUME_MIN_RVOL}, BTC_TREND_FILTER={BTC_TREND_FILTER_ON}.")
        lines.append(f"ℹ️ NewsPulse: ON={NEWS_PULSE_ON} MIN_SCORE={NEWS_MIN_SCORE}.")
        lines.append("✅ Brainstorm אדפטיבי + Voting + NewsPulse (אם מופעל) — פעילים.")
    except Exception as e:
        lines.append(f"❌ quick_check_brokers fatal: {e}")
    return "\n".join(lines)

# ======================= Admin Hooks קטנים =======================
def admin_status(uid: int) -> str:
    uid = _norm_uid(uid)
    open_syms = [(s, d.get("qty", 0.0), d.get("entry", 0.0)) for (k,s), d in _open_positions.items() if k==uid]
    lines = [f"👤 uid={uid} | פתוחות={len(open_syms)}"]
    for s, q, e in open_syms:
        lines.append(f"- {s}: qty={q}, entry={e}")
    return "\n".join(lines) if lines else "אין מצב פתוח."

def toggle_mute(uid: int, on: bool) -> str:
    if on:
        mute_user(uid); return "🔕 הושתק."
    else:
        unmute_user(uid); return "🔔 בוטל השתקה."