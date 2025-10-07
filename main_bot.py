# main_bot.py — ULTRA FINAL PRO++ (Quiet Scans, CCXT multi-app, Stop-All, Auto-Midnight Stop, EOD relay, Singleton, Hardened)
# =========================================================================================================================

import os, sys, importlib.util, telebot, json, datetime, threading, time, traceback, logging, socket, inspect
from pprint import pformat
from telebot.apihelper import ApiTelegramException
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery, BotCommand

from index import users_collection, profits_collection

# ===== טעינת smart_logic מהקובץ המקומי (עם fallback למודול) =====
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
SMART_PATH = os.path.join(BASE_DIR, "smart_logic.py")

def _load_smart_logic():
    mod = None
    if os.path.exists(SMART_PATH):
        try:
            spec = importlib.util.spec_from_file_location("smart_logic_local", SMART_PATH)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            sys.modules["smart_logic"] = mod
        except Exception:
            mod = None
    if mod is None:
        import importlib
        mod = importlib.import_module("smart_logic")
    return mod

smart_logic = _load_smart_logic()

# ===== לוגים =====
logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("scalpbot")
try:
    log.info(f"smart_logic loaded from: {getattr(smart_logic, '__file__', '<?>')}")
except Exception:
    pass

# ===== רמות לוג לבוט (quiet | trades | all) =====
BOT_LOG_LEVEL = os.getenv("BOT_LOG_LEVEL", "trades").lower()
def _log_allows(kind: str) -> bool:
    k = (kind or "info").lower()
    if BOT_LOG_LEVEL == "quiet":   return k in ("trade","critical")
    if BOT_LOG_LEVEL == "trades":  return k in ("trade","critical","status")
    return True

# ===== Bot =====
TOKEN = os.getenv('TELEGRAM_TOKEN', '7049799927:AAEcRvTadwjnlch7V6NRIaLJg4WyXjXlApk')
PARSE_MODE = os.getenv('TELEGRAM_PARSE_MODE', 'MarkdownV2')  # Escape-safe
SUPPORT_HANDLE = os.getenv('SUPPORT_HANDLE', '@helpforprobot')

bot = telebot.TeleBot(TOKEN, parse_mode=None, threaded=True, num_threads=4, skip_pending=True)
try: bot.remove_webhook()
except Exception: pass

try:
    bot.set_my_commands([
        BotCommand("start","התחלה / הרשמה"),
        BotCommand("help","עזרה ו-FAQ + הגדרות"),
        BotCommand("change","שינוי פרטים"),
        BotCommand("status","סטטוס משתמש"),
        BotCommand("account","פרטי חשבון (ברוקר)"),
        BotCommand("pnl","P&L יומי"),
        BotCommand("invest","התחל הרצה"),
        BotCommand("stop","עצור הרצה + סיכום"),
        BotCommand("check","בדיקת חיבורים"),
        BotCommand("admin","תפריט אדמין"),
    ])
except Exception:
    pass

# ===== MarkdownV2 בטוח =====
MD2_SPECIALS = ('_','*','[',']','(',')','~','`','>','#','+','-','=', '|','{','}','.','!',)
def _md2_escape(text: str) -> str:
    s = (text or "").replace('\r\n','\n'); out=[]
    specials=set(MD2_SPECIALS)
    for i,ch in enumerate(s):
        out.append('\\'+ch if ch in specials and not (i>0 and s[i-1]=='\\') else ch)
    return ''.join(out)

def _safe_chunks(s: str, limit: int = 3900):
    if not s: return ["‎"]
    chunks=[]; start=0
    while start < len(s):
        end=min(len(s), start+limit); cut=end
        if end < len(s):
            nl=s.rfind('\n', start, end); sp=s.rfind(' ', start, end)
            cut=max(nl, sp, start)
            if cut <= start: cut=end
        chunks.append(s[start:cut]); start=cut
    return [c if c.strip() else "‎" for c in chunks]

# ===== עזרי מזהים + שליחה בטוחה =====
def _norm_uid(user_id):
    try: return int(str(user_id).strip())
    except Exception: return user_id

def _uid_from_doc(doc: dict):
    for k in ("user_id","UserId","_id"):
        if k in doc and doc[k] is not None:
            try: return int(str(doc[k]).strip())
            except Exception: return doc[k]
    return None

_BLOCKED_UIDS=set()
def _is_block_err(e: Exception) -> bool:
    try:
        if isinstance(e, ApiTelegramException):
            code = getattr(e, "error_code", None)
            desc = (getattr(e, "result_json", {}) or {}).get("description") or str(e)
            return (code == 403) or ("blocked by the user" in str(desc).lower()) or ("forbidden" in str(desc).lower())
    except Exception:
        pass
    return False

def send_md(uid: int, text: str):
    """שליחה עם Escape ו־fallback, חיתוך בטוח ודילוג על חסומים."""
    uidn=_norm_uid(uid)
    if uidn in _BLOCKED_UIDS:
        return
    parts=_safe_chunks(text or "", 3900)
    for part in parts:
        try:
            if PARSE_MODE == 'MarkdownV2':
                bot.send_message(uidn, _md2_escape(part), parse_mode='MarkdownV2', disable_web_page_preview=True)
            else:
                bot.send_message(uidn, part, disable_web_page_preview=True)
        except ApiTelegramException as e:
            desc = (getattr(e, "result_json", {}) or {}).get("description") or str(e)
            low  = str(desc).lower()
            if _is_block_err(e) or ("chat not found" in low):
                _BLOCKED_UIDS.add(uidn); return
            if "can't parse entities" in low or "bad request" in low:
                try:
                    bot.send_message(uidn, part, disable_web_page_preview=True)
                    continue
                except Exception as e2:
                    if _is_block_err(e2) or "chat not found" in str(e2).lower():
                        _BLOCKED_UIDS.add(uidn); return
            try:
                bot.send_message(uidn, part, disable_web_page_preview=True)
            except Exception as e2:
                if _is_block_err(e2) or "chat not found" in str(e2).lower():
                    _BLOCKED_UIDS.add(uidn); return
        except Exception:
            pass
        time.sleep(0.07)

# ===== אדמינים =====
ADMINS=[]
try:
    with open('admins.json','r',encoding='utf-8') as f:
        ADMINS=[int(x) for x in json.load(f).get('admins',[])]
except Exception:
    ADMINS=[]
def is_admin(uid: int) -> bool:
    try: return int(_norm_uid(uid)) in ADMINS
    except Exception: return False

# ===== אפליקציות נתמכות + דרישות =====
SUPPORTED_APPS = [
    'Binance','Bybit','Kraken','MEXC','Bitstamp','OKX','KuCoin','Gate','GateIO',
    'Coinbase','CoinbasePro','CoinbaseAdvanced'
]

# --- נרמול שמות אפליקציה (aliases) — חדש ---
APP_ALIASES = {
    "binance": "Binance",
    "bybit": "Bybit",
    "kraken": "Kraken",
    "mexc": "MEXC",
    "bitstamp": "Bitstamp",
    "okx": "OKX",
    "kucoin": "KuCoin",
    "gate": "Gate",
    "gateio": "GateIO",
    "gate io": "GateIO",
    "coinbase": "Coinbase",
    "coinbasepro": "CoinbasePro",
    "coinbase pro": "CoinbasePro",
    "coinbaseadvanced": "CoinbaseAdvanced",
    "coinbase advanced": "CoinbaseAdvanced",
}
def normalize_app_name(s: str) -> str | None:
    if not s: return None
    key = " ".join(str(s).strip().split()).lower()
    # אם המשתמש נתן כבר שם רשמי – נחזיר אותו; אחרת נחפש alias
    return APP_ALIASES.get(key, s if s in SUPPORTED_APPS else None)

APP_REQUIRED_FIELDS = {
    "Paper": [],
    "Binance": ["api_key","api_secret"],
    "Bybit": ["api_key","api_secret"],
    "Kraken": ["api_key","api_secret"],
    "MEXC": ["api_key","api_secret"],
    "Bitstamp": ["api_key","api_secret","uid"],
    "OKX": ["api_key","api_secret","passphrase"],
    "KuCoin": ["api_key","api_secret","passphrase"],
    "Gate": ["api_key","api_secret"],
    "GateIO": ["api_key","api_secret"],
    "Coinbase": ["api_key","api_secret"],
    "CoinbasePro": ["api_key","api_secret","passphrase"],
    "CoinbaseAdvanced": ["api_key","api_secret","passphrase"],
}

APP_OPTIONAL_FIELDS = {
    "Paper": [],
    "Binance": [],
    "Bybit": ["subaccount"],
    "Kraken": [],
    "MEXC": [],
    "Bitstamp": ["subaccount"],
    "OKX": ["password","subaccount"],
    "KuCoin": ["password","subaccount"],
    "Gate": ["subaccount"],
    "GateIO": ["subaccount"],
    "Coinbase": [],
    "CoinbasePro": ["password","subaccount","api_passphrase"],
    "CoinbaseAdvanced": ["password","subaccount","api_passphrase"],
}

FIELD_PROMPTS = {
    "api_key":"🔑 מה ה־API Key שלך?",
    "api_secret":"🔐 הקלד את ה־Secret שלך (אם לא נדרש כתוב: אין צורך)",
    "passphrase":"🧩 מה ה־Passphrase (או Password) של ה־API?",
    "password":"🧩 Password (אם הבורסה דורשת)",
    "api_passphrase":"🧩 API Passphrase (אם רלוונטי)",
    "uid":"🪪 Bitstamp UID (מספר מזהה חשבון)",
    "subaccount":"🏷 שם Subaccount (אם יש)",
}

# ===== מצב בוט =====
user_data={}           # { uid:int : {...} }
RUNNERS={}             # { uid:int : {"thread":Thread,"stop":Event} }

# ===== Mongo =====
def save_user_to_mongo(user_id, data):
    uid=_norm_uid(user_id); data=dict(data or {}); data['user_id']=uid
    users_collection.update_one({'user_id':uid},{'$set':data}, upsert=True)
def get_user_from_mongo(user_id):
    uid=_norm_uid(user_id); return users_collection.find_one({'user_id':uid})

# ===== שעות "פתיחת שוק" לוגיות בצד הבוט (Paper מותר 24/7) =====
MARKET_START_HOUR=6
MARKET_END_HOUR=24
def is_market_open(dt: datetime.datetime | None = None) -> bool:
    now=dt or datetime.datetime.now()
    return MARKET_START_HOUR <= now.hour < MARKET_END_HOUR

# ===== תפריטים =====
def build_admin_kb() -> InlineKeyboardMarkup:
    kb=InlineKeyboardMarkup(row_width=2)
    kb.add(
        InlineKeyboardButton("👥 users",   callback_data="admin:users"),
        InlineKeyboardButton("🏃 runners", callback_data="admin:runners"),
        InlineKeyboardButton("🔁 resend",  callback_data="admin:resend"),
        InlineKeyboardButton("🪪 whoami",  callback_data="admin:whoami"),
    )
    kb.add(
        InlineKeyboardButton("🔍 user <id>", callback_data="admin:ask_user"),
        InlineKeyboardButton("⏹ stop_all",   callback_data="admin:stop_all"),
    )
    kb.add(
        InlineKeyboardButton("📊 /status",  callback_data="cmd:/status"),
        InlineKeyboardButton("🏦 /account", callback_data="cmd:/account"),
        InlineKeyboardButton("💰 /pnl",     callback_data="cmd:/pnl"),
        InlineKeyboardButton("▶️ /invest",  callback_data="cmd:/invest"),
        InlineKeyboardButton("⏹ /stop",     callback_data="cmd:/stop"),
    )
    kb.add(InlineKeyboardButton("🆘 /help", callback_data="cmd:/help"))
    return kb



# ===== דוחות יומיים (UTC) =====
def _user_daily_report(uid: int):
    today=str(datetime.datetime.now(datetime.timezone.utc).date())
    uidn=_norm_uid(uid)
    rows_today=list(profits_collection.find(
        {"user_id":uidn,"date":today},{"_id":0,"profit":1,"invested":1}
    ))
    pnl_today=sum(float(r.get("profit",0.0)) for r in rows_today)
    inv_today=sum(float(r.get("invested",0.0)) for r in rows_today)
    rows_life=list(profits_collection.find({"user_id":uidn},{"_id":0,"profit":1,"invested":1}))
    pnl_life=sum(float(r.get("profit",0.0)) for r in rows_life)
    inv_life=sum(float(r.get("invested",0.0)) for r in rows_life)
    sign_today="✅" if pnl_today>=0 else "🔻"
    sign_life ="✅" if pnl_life >=0 else "🔻"
    msg_user=(f"{sign_today} סיכום יום ({today} UTC)\n"
              f"סה\"כ השקעות (notional): ${round(inv_today,2)}\n"
              f"P&L יומי נטו: ${round(pnl_today,2)}\n\n"
              f"{sign_life} מצטבר (Lifetime)\n"
              f"סה\"כ השקעות (notional): ${round(inv_life,2)}\n"
              f"P&L מצטבר נטו: ${round(pnl_life,2)}")
    send_md(uidn, msg_user)

def _purge_today_for_user(uid: int):
    today=str(datetime.datetime.now(datetime.timezone.utc).date())
    profits_collection.delete_many({"user_id":_norm_uid(uid),"date":today})
def _purge_today_all():
    today=str(datetime.datetime.now(datetime.timezone.utc).date())
    profits_collection.delete_many({"date":today})

def _send_daily_reports():
    today=str(datetime.datetime.now(datetime.timezone.utc).date())
    # למשתמשים
    for user in users_collection.find({}, {'user_id':1,'UserId':1,'_id':1,'full_name':1}):
        uid=_uid_from_doc(user)
        if uid is None: continue
        try:
            rows_today=list(profits_collection.find(
                {"user_id":_norm_uid(uid),"date":today},{"_id":0,"profit":1,"invested":1}
            ))
            pnl_today=sum(float(r.get("profit",0.0)) for r in rows_today)
            inv_today=sum(float(r.get("invested",0.0)) for r in rows_today)
            rows_life=list(profits_collection.find({"user_id":_norm_uid(uid)},{"_id":0,"profit":1,"invested":1}))
            pnl_life=sum(float(r.get("profit",0.0)) for r in rows_life)
            inv_life=sum(float(r.get("invested",0.0)) for r in rows_life)
            sign_today="✅" if pnl_today>=0 else "🔻"
            sign_life ="✅" if pnl_life >=0 else "🔻"
            msg_user=(f"{sign_today} סיכום יום ({today} UTC)\n"
                      f"סה\"כ השקעות (notional): ${round(inv_today,2)}\n"
                      f"P&L יומי נטו: ${round(pnl_today,2)}\n\n"
                      f"{sign_life} מצטבר (Lifetime)\n"
                      f"סה\"כ השקעות (notional): ${round(inv_life,2)}\n"
                      f"P&L מצטבר נטו: ${round(pnl_life,2)}")
            send_md(uid, msg_user)
        except Exception as e:
            log.error(f"send daily to user {uid} failed: {e}")

    # לאדמינים
    try:
        agg=list(profits_collection.aggregate([
            {"$match":{"date":today}},
            {"$group":{"_id":None,"invested":{"$sum":"$invested"},"profit":{"$sum":"$profit"}}}
        ]))
        total_inv=round(float(agg[0]["invested"]),2) if agg else 0.0
        total_pnl=round(float(agg[0]["profit"]),2)   if agg else 0.0
        sign_sys="✅" if total_pnl>=0 else "🔻"
        top=list(profits_collection.aggregate([
            {"$match":{"date":today}},
            {"$group":{"_id":"$user_id","pnl":{"$sum":"$profit"}}},
            {"$sort":{"pnl":-1}},{"$limit":5}
        ]))
        top_lines=[]
        for i,row in enumerate(top,1):
            mark="✅" if float(row["pnl"])>=0 else "🔻"
            top_lines.append(f"{i}. user_id {row['_id']}: {mark} ${round(float(row['pnl']),2)}")
        top_block=("\n\nTop 5 יומי:\n"+"\n".join(top_lines)) if top_lines else ""
        admin_msg=(f"{sign_sys} סיכום מערכת יומי ({today} UTC)\n"
                   f"סה\"כ השקעות (notional): ${total_inv}\n"
                   f"סה\"כ P&L נטו: ${total_pnl}{top_block}")
        for admin_id in ADMINS:
            try: send_md(admin_id, admin_msg)
            except Exception as e: log.error(f"admin daily send fail to {admin_id}: {e}")
    except Exception as e:
        log.error(f"daily admin summary error: {e}")

# ===== pending EOD מהלוגיקה =====
def _dispatch_pending_eod_once():
    try:
        cursor=users_collection.find({"pending_eod":{"$exists":True}}, {"user_id":1,"UserId":1,"_id":1,"pending_eod":1})
        for doc in cursor:
            uid=_uid_from_doc(doc)
            if uid is None: continue
            msg=doc.get("pending_eod")
            if not msg:
                users_collection.update_one({"user_id":_norm_uid(uid)}, {"$unset":{"pending_eod":""}})
                continue
            try:
                if isinstance(msg, dict) and "summary_text" in msg:
                    send_md(uid, str(msg["summary_text"]))
                    if msg.get("close_msgs"):
                        for line in msg["close_msgs"][-6:]:
                            send_md(uid, str(line))
                else:
                    send_md(uid, str(msg))
            finally:
                users_collection.update_one({"user_id":_norm_uid(uid)}, {"$unset":{"pending_eod":""}})
    except Exception as e:
        log.error(f"dispatch_pending_eod error: {e}")

# ===== מתזמנים =====
def schedule_daily_message():
    def job():
        while True:
            try:
                now=datetime.datetime.now()
                if now.hour==6 and now.minute==0:
                    for user in users_collection.find({}, {'user_id':1,'UserId':1,'_id':1,'full_name':1,'amount':1,'risk_level':1}):
                        uid=_uid_from_doc(user)
                        if uid is None: continue
                        msg=(f"בוקר טוב {user.get('full_name','משתמש')}! 💸\n"
                             f"הסכום היומי שלך להשקעה היום הוא ${user.get('amount','500')}.\n"
                             f"רמת הסיכון: {user.get('risk_level','בינונית')}.\n"
                             "הקלד 'יאללה תשקיע' או /invest כדי להתחיל ⬇️")
                        try: send_md(uid, msg)
                        except Exception: pass
                    time.sleep(60)
                time.sleep(30)
            except Exception as e:
                log.error(f"schedule_daily_message error: {e}"); time.sleep(5)
    threading.Thread(target=job, daemon=True).start()

def schedule_daily_pnl_report():
    def job():
        last_sent_key=None
        while True:
            try:
                now=datetime.datetime.now()
                key=(now.date(), now.hour, now.minute)
                if now.hour==23 and now.minute==0:
                    if key != last_sent_key:
                        _send_daily_reports()
                        last_sent_key=key
                    time.sleep(60)
                time.sleep(15)
            except Exception as e:
                log.error(f"schedule_daily_pnl_report error: {e}"); time.sleep(5)
    threading.Thread(target=job, daemon=True).start()

def schedule_daily_purge():
    def job():
        last_key=None
        while True:
            try:
                now=datetime.datetime.now()
                key=(now.date(), now.hour, now.minute)
                if now.hour==0 and now.minute==10:
                    if key != last_key:
                        _purge_today_all(); last_key=key
                    time.sleep(60)
                time.sleep(15)
            except Exception as e:
                log.error(f"schedule_daily_purge error: {e}"); time.sleep(5)
    threading.Thread(target=job, daemon=True).start()

def schedule_pending_eod_dispatch():
    def job():
        while True:
            try:
                _dispatch_pending_eod_once()
                time.sleep(30)
            except Exception as e:
                log.error(f"schedule_pending_eod_dispatch loop error: {e}"); time.sleep(5)
    threading.Thread(target=job, daemon=True).start()

def schedule_midnight_stop_all():
    def job():
        last_date = None
        while True:
            try:
                now = datetime.datetime.now()
                if now.hour == 0 and now.minute == 0:
                    if last_date != now.date():
                        _system_stop_all(reason="midnight")
                        last_date = now.date()
                    time.sleep(60)
                time.sleep(15)
            except Exception as e:
                log.error(f"schedule_midnight_stop_all error: {e}"); time.sleep(5)
    threading.Thread(target=job, daemon=True).start()

# ===== בניית קונפיג ברוקר + ולידציה לפני ריצה (NEW) =====
def _build_broker_config(d: dict) -> dict:
    app = d.get('app')
    cfg = {
        "app": app,
        "api_key": d.get("api_key"),
        "api_secret": d.get("api_secret"),
        "passphrase": d.get("passphrase") or d.get("api_passphrase") or d.get("password"),
        "password": d.get("password"),
        "api_passphrase": d.get("api_passphrase"),
        "uid": d.get("uid"),
        "subaccount": d.get("subaccount"),
    }
    return {k:v for k,v in cfg.items() if v not in (None, "", "אין צורך")}

def _validate_user_config(uid: int, d: dict) -> tuple[bool, str]:
    if not d:
        return False, "🛑 עליך להירשם קודם עם /start"
    app_raw = d.get('app')
    app = normalize_app_name(app_raw) if app_raw else None
    if not app:
        return False, "ℹ️ לא הוגדרה אפליקציה. השתמש ב-/change."
    d['app'] = app  # מנרמל פנימה
    need = APP_REQUIRED_FIELDS.get(app, [])
    missing = [f for f in need if not d.get(f) and d.get(f) != 'אין צורך']
    if missing:
        return False, f"⚠️ חסרים שדות חובה עבור {app}: {', '.join(missing)}. השתמש ב-/change."
    if app != 'Paper' and not is_market_open():
        return False, "⏰ השוק כרגע סגור. ניתן להפעיל הרצה בין 06:00 ל-24:00."
    try:
        amt = int(d.get('amount', 0))
        if amt <= 0:
            return False, "⚠️ סכום יומי חייב להיות מספר חיובי. הפעל /change."
    except Exception:
        return False, "⚠️ סכום יומי לא תקין. הפעל /change."
    level = d.get('risk_level')
    if level not in ['נמוכה','בינונית','גבוהה']:
        return False, "⚠️ רמת סיכון לא תקינה. הפעל /change."
    return True, ""

# ===== Stop-All =====
def _stop_runner(uid: int):
    runner = RUNNERS.get(uid)
    if runner and runner.get("thread") and runner["thread"].is_alive():
        runner["stop"].set()
        try: runner["thread"].join(timeout=3)
        except Exception: pass
        RUNNERS.pop(uid, None)

def _system_stop_all(reason: str = "admin"):
    # 1) עצירת ת׳רדים ובקשת עצירה מהלוגיקה
    for uid in list(RUNNERS.keys()):
        _stop_runner(uid)
        try: smart_logic.request_stop(uid)
        except Exception: pass

    # 2) נסיון סגירה גורפת דרך הלוגיקה (אם קיימת)
    closed_users = 0
    stop_all_fn = getattr(smart_logic, "stop_and_liquidate_all", None)
    if callable(stop_all_fn):
        try:
            stop_all_fn()
            closed_users = -1  # בוצע גלובלית
        except Exception as e:
            log.error(f"stop_and_liquidate_all error: {e}")

    # 3) סגירה פר-משתמש אם אין פונקציה גלובלית
    for user in users_collection.find({}, {'user_id': 1, 'UserId': 1, '_id': 1, 'full_name': 1}):
        uid = _uid_from_doc(user)
        if uid is None: continue
        try: smart_logic.request_stop(uid)
        except Exception: pass

        if closed_users != -1:
            per_user = getattr(smart_logic, "stop_and_liquidate", None)
            force_close = getattr(smart_logic, "force_close_user", None)
            try:
                if callable(per_user): per_user(uid); closed_users += 1
                elif callable(force_close): force_close(uid); closed_users += 1
            except Exception as e:
                log.error(f"stop/close user {uid} error: {e}")

        try:
            send_md(uid, "⏹ עצירה מערכתית: סוגר פוזיציות, שולח סיכום ומנקה עסקאות היום…")
            _user_daily_report(uid)
        except Exception as e:
            log.error(f"notify/report user {uid} failed: {e}")

    # 4) סיכומים וניקוי
    _send_daily_reports(); _purge_today_all()
    note = ("✅ Stop-All בוצע גלובלית." if closed_users == -1
            else f"✅ Stop-All בוצע. נסגרו פוזיציות עבור ~{closed_users} משתמשים.")
    for admin_id in ADMINS:
        try: send_md(admin_id, note)
        except Exception: pass

# ===== Progress Callback (quiet filter) =====
def _progress_for(uid: int):
    def cb(text: str):
        try:
            if not text: return
            t = str(text).strip(); low = t.lower()
            # העלמת "רעש סריקה"
            if ("heartbeat" in low) or ("סריקה" in t) or ("scan" in low): return
            kind = "status"
            if t.startswith(("✅ BUY","🧪 BUY","🔻 SELL","🕙 Close-out","🛑 Circuit Breaker","🎯 יעד")):
                kind = "trade"
            elif t.startswith(("❌","⚠️")) or "error" in low or "שגיאה" in t:
                kind = "critical"
            if not _log_allows(kind): return
            send_md(uid, t)
        except Exception:
            try: send_md(uid, text)
            except Exception: pass
    return cb

# ===== הרצה למשתמש (עם העברה מלאה ל-smart_logic) =====
def _start_run_for_user(uid: int):
    uid = _norm_uid(uid)
    d = get_user_from_mongo(uid)

    ok, why = _validate_user_config(uid, d)
    if not ok:
        send_md(uid, why); return

    # אל תרוץ כפול
    runner = RUNNERS.get(uid)
    if runner and runner.get("thread") and runner["thread"].is_alive():
        send_md(uid, "⚙️ הרצה כבר פעילה. /change או /stop לעצירה."); return

    # נקה דגלי עצירה בלוגיקה
    try: smart_logic.clear_stop(uid)
    except Exception: pass

    stop_event = threading.Event()
    send_md(uid, "⏳ מתחיל לסרוק את השוק ולהשקיע לפי ההגדרות שלך...")

    amount = int(d.get('amount'))
    risk_level = d.get('risk_level')
    app = d.get('app')
    broker_config = _build_broker_config(d)

    def run():
        prev_cb = getattr(smart_logic, "PROGRESS_CB", None)
        try:
            smart_logic.PROGRESS_CB = _progress_for(uid)

            # ===== קריאה חכמה ללוגיקה: תומך בחתימות שונות =====
            res = None
            try:
                sig = inspect.signature(smart_logic.start_investing)
                params = sig.parameters
                kwargs = {}
                if "app" in params: kwargs["app"] = app
                if "broker_config" in params: kwargs["broker_config"] = broker_config
                if "stop_event" in params: kwargs["stop_event"] = stop_event
                if "progress_cb" in params: kwargs["progress_cb"] = smart_logic.PROGRESS_CB
                # תמיד uid, amount, risk_level
                res = smart_logic.start_investing(uid, amount, risk_level, **kwargs)
            except Exception:
                # fallback ישן
                res = smart_logic.start_investing(uid, amount, risk_level, stop_event=stop_event)

            send_md(uid, res[:3900] if isinstance(res, str) else "ℹ️ הסתיים.")
        except Exception as e:
            traceback.print_exc()
            send_md(uid, f"❌ שגיאת הרצה: {e}")
        finally:
            try: smart_logic.PROGRESS_CB = prev_cb
            except Exception: pass
            RUNNERS.pop(uid, None)

    t = threading.Thread(target=run, daemon=True)
    RUNNERS[uid] = {"thread": t, "stop": stop_event}
    t.start()
# ===== Handlers עיקריים + טריגרים מהירים =====
@bot.message_handler(commands=['invest','run','go'])
def invest_cmd(message): _start_run_for_user(message.from_user.id)

@bot.message_handler(func=lambda m: (m.text or "").strip().lower() in {"יאללה תשקיע","יאללה, תשקיע","יאללה","תשקיע","go","start","invest"})
def invest_text(message): _start_run_for_user(message.from_user.id)


@bot.message_handler(commands=['status'])
def status_cmd(message):
    uid = _norm_uid(message.from_user.id)
    d = get_user_from_mongo(uid) or {}
    # נרמול להצגה עקבית גם אם נשמר קלט לא מנורמל
    if d.get('app'):
        d['app'] = normalize_app_name(d['app']) or d['app']
    runner = RUNNERS.get(uid)
    running = (runner and runner.get("thread") and runner["thread"].is_alive())
    app = d.get('app')
    need = APP_REQUIRED_FIELDS.get(app, [])
    have = [f for f in need if d.get(f) not in (None, "", "אין צורך")]
    missing = [f for f in need if f not in have]
    mask = lambda v: (v[:4] + "..." + v[-4:]) if v and isinstance(v, str) and len(v) > 8 else (v or "(לא)")
    api_key_masked = mask(d.get('api_key'))
    lines = [
        "📊 סטטוס משתמש",
        f"שם: {d.get('full_name','לא מוגדר')}",
        f"מייל: {d.get('email','לא מוגדר')}",
        f"אפליקציה: {app or 'לא מוגדר'}",
        f"API Key: {api_key_masked}",
        f"סכום יומי: ${d.get('amount','לא')}",
        f"רמת סיכון: {d.get('risk_level','לא')}",
        f"אסטרטגיה: {d.get('strategy','hybrid')}",
        f"מצב הרצה: {'רץ ⏱' if running else 'כבוי ⏹'}",
    ]
    if app:
        lines.append(f"🔌 שדות נדרשים: {', '.join(need) or '-'}")
        lines.append("✅ כל שדות החיבור קיימים" if not missing else f"⚠️ חסר: {', '.join(missing)}")
    send_md(uid, "\n".join(lines))

@bot.message_handler(commands=['account'])
def account_cmd(message):
    uid = _norm_uid(message.from_user.id)
    d = get_user_from_mongo(uid)
    if not d or not d.get('app'):
        send_md(uid, "ℹ️ לא נמצאה אפליקציה מוגדרת. השתמש ב-/change."); return
    d['app'] = normalize_app_name(d['app']) or d['app']
    app = d['app']
    need = APP_REQUIRED_FIELDS.get(app, [])
    for f in need:
        if not d.get(f) and d.get(f) != 'אין צורך':
            send_md(uid, f"⚠️ חסר שדה חיבור: {f}. השתמש ב-/change."); return

    if app == "Binance":
        ok, info_or_err = smart_logic.binance_account_overview(d.get('api_key',''), d.get('api_secret') or "")
        if ok:
            bal, perms = info_or_err
            lines = ["🏦 Binance Spot"]
            if perms: lines.append("Permissions: " + ", ".join([str(p) for p in perms]))
            if bal:
                items = list(bal.items())
                top = [f"{str(a)}:{str(q)}" for a, q in items[:8]]
                lines.append("Balances: " + ", ".join(top) + (" ..." if len(items) > 8 else ""))
            else:
                lines.append("Balances: (ריק)")
            send_md(uid, "\n".join(lines))
        else:
            send_md(uid, f"❌ שגיאת התחברות ל-Binance: {info_or_err}")
        return

    if app in ['Bybit','Kraken','MEXC','Bitstamp','OKX','KuCoin','Gate','GateIO','Coinbase','CoinbasePro','CoinbaseAdvanced']:
        extras = {
            "passphrase": d.get("passphrase") or d.get("api_passphrase") or d.get("password"),
            "password": d.get("password"),
            "api_passphrase": d.get("api_passphrase"),
            "uid": d.get("uid"),
            "subaccount": d.get("subaccount"),
        }
        ok, info_or_err = smart_logic.ccxt_account_overview(app, d.get('api_key',''), d.get('api_secret') or "", extras)
        if ok and isinstance(info_or_err, tuple):
            bal = info_or_err[0] or {}
            lines = [f"🏦 {app} Spot"]
            if bal:
                show = list(bal.items())[:8]
                lines.append("Balances: " + ", ".join(f"{a}:{q}" for a,q in show) + (" ..." if len(bal)>8 else ""))
            else:
                lines.append("Balances: (ריק)")
            send_md(uid, "\n".join(lines))
        else:
            send_md(uid, f"❌ שגיאת התחברות ל-{app}: {info_or_err}")
        return

    send_md(uid, "🧪 Paper: מחובר לסימולציה עם נתוני שוק חיים Yahoo.")

@bot.message_handler(commands=['pnl'])
def pnl_cmd(message):
    uid = _norm_uid(message.from_user.id)
    today = str(datetime.datetime.now(datetime.timezone.utc).date())
    cur = profits_collection.find({"user_id": uid, "date": today},{"_id": 0, "profit": 1, "invested": 1, "type": 1, "symbol": 1})
    rows = list(cur)
    if not rows:
        send_md(uid, f"ℹ️ אין עסקאות מתועדות להיום {today}."); return
    pnl = sum(float(r.get("profit", 0.0)) for r in rows)
    invested = sum(float(r.get("invested", 0.0)) for r in rows)
    lines = [f"📅 P&L ליום {today} UTC"]
    for r in rows[-10:]:
        sym = r.get("symbol", "?")
        typ = str(r.get("type", "?")).upper()
        pr = float(r.get("profit", 0.0))
        inv = float(r.get("invested", 0.0))
        lines.append(f"• {typ} {sym} | invested=${inv} | profit=${round(pr, 2)}")
    lines.append(f"\nסה\"כ invested (notional): ${round(invested, 2)}")
    lines.append(f"סה\"כ P&L נטו: ${round(pnl, 2)}")
    send_md(uid, "\n".join(lines))

@bot.message_handler(commands=['stop'])
def stop_cmd(message):
    uid = _norm_uid(message.from_user.id)
    runner = RUNNERS.get(uid)
    if runner and runner.get("thread") and runner["thread"].is_alive():
        runner["stop"].set()
        try: runner["thread"].join(timeout=3)
        except Exception: pass
        RUNNERS.pop(uid, None)
        try: smart_logic.request_stop(uid)
        except Exception: pass
        send_md(uid, "⏹ עצרתי את ההרצה. שולח סיכום יום ומנקה עסקאות היום…")
        try: _user_daily_report(uid)
        finally: _purge_today_for_user(uid)
        send_md(uid, "✅ נשלח הסיכום ונוקו עסקאות היום עבורך.")
    else:
        send_md(uid, "ℹ️ אין הרצה פעילה כרגע.")

@bot.message_handler(commands=['check'])
def check_cmd(message):
    uid = _norm_uid(message.from_user.id)
    d = get_user_from_mongo(uid) or {}
    res = smart_logic.quick_check_brokers(d)
    send_md(uid, res)

# ===== Admin helpers =====
def _admin_users(uid: int):
    try:
        cnt = users_collection.count_documents({})
        any_user = users_collection.find_one({}, {'_id': 0})
        sample = pformat(any_user, width=70) if any_user else "(אין)"
        send_md(uid, f"👥 Users count: {cnt}\n\nדוגמה למסמך משתמש:\n{sample}")
    except Exception as e:
        send_md(uid, f"❌ שגיאה בקריאת משתמשים: {e}")

def _admin_runners(uid: int):
    try:
        lines = []
        for k, v in RUNNERS.items():
            th = v.get('thread'); alive = th.is_alive() if th else False
            lines.append(f"user {k}: {'RUNNING' if alive else 'stopped'}")
        send_md(uid, "🏃‍♂️ ריצות פעילות:\n" + ("\n".join(lines) or "אין ריצות פעילות."))
    except Exception as e:
        send_md(uid, f"❌ שגיאה: {e}")

def _admin_resend(uid: int):
    try:
        for user in users_collection.find({}, {'user_id': 1, 'UserId': 1, '_id': 1, 'full_name': 1, 'amount': 1, 'risk_level': 1}):
            to_uid = _uid_from_doc(user)
            if to_uid is None: continue
            msg=(f"בוקר טוב {user.get('full_name','משתמש')}! 💸\n"
                 f"הסכום היומי שלך להשקעה היום הוא ${user.get('amount','500')}.\n"
                 f"רמת הסיכון: {user.get('risk_level','בינונית')}.\n"
                 "הקלד 'יאללה תשקיע' או /invest כדי להתחיל ⬇️")
            try: send_md(to_uid, msg)
            except Exception: pass
        send_md(uid, "✅ נשלחו הודעות בוקר כעת.")
    except Exception as e:
        send_md(uid, f"❌ שגיאה בשליחה: {e}")

def _admin_whoami(uid: int):
    send_md(uid, f"🪪 user\\_id שלך: `{_md2_escape(str(_norm_uid(uid)))}`")

def _admin_user(uid: int, target_id: int):
    try:
        doc = users_collection.find_one({'user_id': _norm_uid(target_id)}, {'_id': 0})
        send_md(uid, "לא נמצא משתמש עם id כזה." if not doc else f"מסמך משתמש:\n{pformat(doc, width=70)}")
    except Exception as e:
        send_md(uid, f"❌ שגיאה: {e}")

def _admin_pnl_now(uid: int):
    _send_daily_reports(); send_md(uid, "✅ נשלחו עכשיו סיכומי P&L יומיים + סיכום אדמין.")

def _admin_stop_all(uid: int):
    if not is_admin(uid):
        send_md(uid, "⛔️ אין הרשאת מנהל."); return
    _system_stop_all(reason="admin"); send_md(uid, "✅ Stop-All הושלם (עצירת כל ההרצות, מכירת פתוחות, דוחות וניקוי).")

# ===== Admin entry + תפריט בלחיצה =====
@bot.message_handler(commands=['admin'])
def admin_root(message):
    uid = _norm_uid(message.from_user.id)
    args = (message.text or "").split(maxsplit=2)
    if not is_admin(uid):
        send_md(uid, "⛔️ אין הרשאת מנהל."); return

    if len(args) >= 2:
        sub = args[1].lower()
        if sub == "users":   _admin_users(uid);  return
        if sub == "runners": _admin_runners(uid); return
        if sub == "resend":  _admin_resend(uid); return
        if sub == "whoami":  _admin_whoami(uid); return
        if sub == "user":
            if len(args) < 3: send_md(uid, "שימוש: /admin user <telegram_id>"); return
            try: _admin_user(uid, int(args[2]))
            except ValueError: send_md(uid, "❌ מזהה לא תקין.")
            return
        if sub == "pnl_now": _admin_pnl_now(uid); return
        if sub == "stop_all": _admin_stop_all(uid); return
        send_md(uid, "❓ פקודה לא מוכרת. שלח /admin לקבלת התפריט."); return

    menu = (
        "🛠 *Admin Menu*\n"
        "בחר פעולה בלחיצה או הקלד:\n"
        "• `/admin users` – כמות משתמשים + דוגמה.\n"
        "• `/admin runners` – ת׳רדים פעילים.\n"
        "• `/admin resend` – שליחת הודעת בוקר.\n"
        "• `/admin whoami` – הצגת ה־user_id.\n"
        "• `/admin user <id>` – מסמך משתמש.\n"
        "• `/admin stop_all` – עצירת כל ההרצות + מכירת פתוחות + דוחות וניקוי.\n"
        "• `/admin pnl_now` – שליחת סיכומי P&L עכשיו.\n"
        "\nפקודות רגילות: `/status` `/account` `/pnl` `/invest` `/stop` `/change` `/help` "
    )
    try:
        bot.send_message(uid, _md2_escape(menu), parse_mode='MarkdownV2',
                         reply_markup=build_admin_kb(), disable_web_page_preview=True)
    except ApiTelegramException:
        bot.send_message(uid, menu, reply_markup=build_admin_kb(), disable_web_page_preview=True)

# ===== CallbackQuery – תגובה מיידית ותיווך לכל הכפתורים =====
@bot.callback_query_handler(func=lambda c: True)
def on_inline_button(c: CallbackQuery):
    try:
        bot.answer_callback_query(c.id, text="✅", cache_time=1)
    except Exception:
        pass
    data = (c.data or "").strip()
    uid = _norm_uid(c.from_user.id)
    msg = c.message
    if data.startswith("cmd:/"):
        cmd = data[4:]
        if   cmd == "/status":  status_cmd(msg)
        elif cmd == "/account": account_cmd(msg)
        elif cmd == "/pnl":     pnl_cmd(msg)
        elif cmd == "/invest":  invest_cmd(msg)
        elif cmd == "/stop":    stop_cmd(msg)
        elif cmd == "/change":  change_flow(msg)
        elif cmd == "/check":   check_cmd(msg)
        elif cmd == "/help":    help_command(msg)
        else: send_md(uid, "❓ פעולה לא מוכרת.")
        return
    if data.startswith("admin:"):
        sub = data.split(":",1)[1]
        if not is_admin(uid): send_md(uid, "⛔️ אין הרשאת מנהל."); return
        if   sub == "users":    _admin_users(uid)
        elif sub == "runners":  _admin_runners(uid)
        elif sub == "resend":   _admin_resend(uid)
        elif sub == "whoami":   _admin_whoami(uid)
        elif sub == "ask_user": send_md(uid, "הקלד: `/admin user <telegram_id>`")
        elif sub == "stop_all": _admin_stop_all(uid)
        else: send_md(uid, "❓ פעולה לא מוכרת בתפריט אדמין.")

# ===== /start =====
@bot.message_handler(commands=['start'])
def start(message):
    uid = _norm_uid(message.from_user.id)
    existing = get_user_from_mongo(uid)
    if existing:
        send_md(uid, "🔁 כבר נרשמת בעבר. /change לשינוי פרטים או /invest להתחלה.")
        return
    user_data[uid] = {}
    send_md(uid, "👋 ברוך הבא! ✏️ איך קוראים לך שם מלא?")

# ===== /help =====
@bot.message_handler(commands=['help'])
def help_command(message):
    lines = [
        "🛟 *מרכז עזרה – שאלות נפוצות*",
        "",
        "• Paper = סימולציה. אין צורך ב־API.",
        "• יתר האפליקציות דרך CCXT/SDK למסחר Spot.",
        "• /change להגדרת פרטים, /invest להתחלה, /stop לעצירה וסיכום.",
        "• 23:00 UTC: דוח יומי אוטומטי; בחצות Stop-All.",
        "",
        "🔑 *חובה לפי אפליקציה*:",
        "• Paper — (ללא מפתחות)",
        "• Binance/Bybit/Kraken/MEXC/Gate/GateIO/Coinbase — api_key, api_secret",
        "• Bitstamp — api_key, api_secret, uid",
        "• OKX/KuCoin/CoinbasePro/CoinbaseAdvanced — api_key, api_secret, passphrase",
        "",
        "🧩 *אופציונלי*: password / api_passphrase / subaccount (אם רלוונטי בבורסה)",
        "",
        "🧩 *פקודות שימושיות*",
        " /start /change /status /account /pnl /invest /stop /check /help",
        "",
        f"👩‍💻 *תמיכה*: {SUPPORT_HANDLE}",
    ]
    text = "\n".join(lines)
    try:
        bot.send_message(message.chat.id, _md2_escape(text), parse_mode='MarkdownV2', disable_web_page_preview=True)
    except ApiTelegramException:
        send_md(message.chat.id, text)

# ===== /change — הרשמה/עדכון (שדות לפי אפליקציה) =====
@bot.message_handler(commands=['change'])
def change_flow(message):
    uid = _norm_uid(message.from_user.id)
    runner = RUNNERS.get(uid)
    if runner and runner.get("thread") and runner["thread"].is_alive():
        runner["stop"].set()
        try: runner["thread"].join(timeout=3)
        except Exception: pass
        RUNNERS.pop(uid, None)
        try: smart_logic.request_stop(uid)
        except Exception: pass
        send_md(uid, "⛔️ עצרתי את ההרצה. אפשר לעדכן פרטים עכשיו.")
    user_data[uid] = {}
    send_md(uid, "✏️ איך קוראים לך שם מלא?")

# שלב 1: שם מלא
@bot.message_handler(func=lambda m: _norm_uid(m.from_user.id) in user_data and 'full_name' not in user_data[_norm_uid(m.from_user.id)])
def get_name(message):
    uid = _norm_uid(message.from_user.id)
    user_data[uid]['full_name'] = (message.text or "").strip()
    send_md(uid, "📧 מה כתובת המייל שלך?")

# שלב 2: אימייל
@bot.message_handler(func=lambda m: _norm_uid(m.from_user.id) in user_data and 'email' not in user_data[_norm_uid(m.from_user.id)])
def get_email(message):
    uid = _norm_uid(message.from_user.id)
    user_data[uid]['email'] = (message.text or "").strip()
    apps_list = ', '.join(SUPPORTED_APPS)
    send_md(uid, f"איזו אפליקציית מסחר אתה משתמש? ({apps_list})")

# שלב 3: אפליקציה (עם נרמול Aliases)
@bot.message_handler(func=lambda m: _norm_uid(m.from_user.id) in user_data and 'app' not in user_data[_norm_uid(m.from_user.id)])
def get_app(message):
    uid = _norm_uid(message.from_user.id)
    app_raw = (message.text or "").strip()
    app = normalize_app_name(app_raw)
    if not app:
        send_md(uid, "❌ אפליקציה לא נתמכת. נסה שוב (Binance / Paper / Bybit / Kraken / MEXC / Bitstamp / OKX / KuCoin / Gate / GateIO / Coinbase / CoinbasePro / CoinbaseAdvanced).")
        return
    user_data[uid]['app'] = app

    required = APP_REQUIRED_FIELDS.get(app, [])
    optional = APP_OPTIONAL_FIELDS.get(app, [])

    user_data[uid]['expected_required'] = required[:]
    user_data[uid]['expected_optional'] = optional[:]
    user_data[uid]['await_field'] = required[0] if required else (optional[0] if optional and app!="Paper" else None)
    user_data[uid]['creds'] = {}

    # Paper — דילוג ישיר לכסף/סיכון
    if app == "Paper":
        user_data[uid]['await_field'] = None
        send_md(uid, "💵][MIN=20] כמה כסף להשקיע בכל יום? (בדולרים)")
        return

    if user_data[uid]['await_field']:
        prompt = FIELD_PROMPTS.get(user_data[uid]['await_field'], f"הזן {user_data[uid]['await_field']}:")
        send_md(uid, prompt)
    else:
        send_md(uid, "[MIN=20]💵 כמה כסף להשקיע בכל יום? (בדולרים)")

# שלב 4: אסיפת שדות דינמית (חובה → אופציונלי)
@bot.message_handler(func=lambda m: _norm_uid(m.from_user.id) in user_data and user_data[_norm_uid(m.from_user.id)].get('await_field') is not None)
def collect_dynamic_creds(message):
    uid = _norm_uid(message.from_user.id)
    field = user_data[uid]['await_field']
    val = (message.text or "").strip()

    if field in user_data[uid].get('expected_optional', []) and val.lower() in {"דלג", "skip", "ללא", "אין"}:
        val = None
    if field == "api_secret" and val == "אין צורך":
        val = None

    user_data[uid]['creds'][field] = val

    required = user_data[uid].get('expected_required', [])
    optional = user_data[uid].get('expected_optional', [])

    if field in required:
        idx = required.index(field)
        if idx + 1 < len(required):
            nf = required[idx + 1]
            user_data[uid]['await_field'] = nf
            send_md(uid, FIELD_PROMPTS.get(nf, f"הזן {nf}:"))
            return
        if optional:
            user_data[uid]['await_field'] = optional[0]
            send_md(uid, FIELD_PROMPTS.get(optional[0], f"הזן {optional[0]} (לא חובה, כתוב 'דלג' כדי לדלג):"))
            return
        user_data[uid]['await_field'] = None
        for k,v in user_data[uid]['creds'].items(): user_data[uid][k]=v
        for k in ('creds','expected_required','expected_optional'): user_data[uid].pop(k, None)
        send_md(uid, "[MIN=20]💵 כמה כסף להשקיע בכל יום? (בדולרים)")
        return

    if field in optional:
        idx = optional.index(field)
        if idx + 1 < len(optional):
            nf = optional[idx + 1]
            user_data[uid]['await_field'] = nf
            send_md(uid, FIELD_PROMPTS.get(nf, f"הזן {nf} (לא חובה, כתוב 'דלג' כדי לדלג):"))
            return
        user_data[uid]['await_field'] = None
        for k,v in user_data[uid]['creds'].items(): user_data[uid][k]=v
        for k in ('creds','expected_required','expected_optional'): user_data[uid].pop(k, None)
        send_md(uid, "[MIN=20]💵 כמה כסף להשקיע בכל יום? (בדולרים)")
        return

# שלב 5: סכום יומי
@bot.message_handler(func=lambda m: _norm_uid(m.from_user.id) in user_data and 'amount' not in user_data[_norm_uid(m.from_user.id)])
def get_amount(message):
    uid = _norm_uid(message.from_user.id)
    try:
        amount = int((message.text or "").strip())
        user_data[uid]['amount'] = amount
        send_md(uid, "⚖️ רמת סיכון? נמוכה / בינונית / גבוהה")
    except Exception:
        send_md(uid, "❌ סכום לא תקין. נא להזין מספר בלבד.")

# שלב 6: רמת סיכון + שמירה (עם הגנות)
@bot.message_handler(func=lambda m: _norm_uid(m.from_user.id) in user_data and 'risk_level' not in user_data[_norm_uid(m.from_user.id)])
def get_risk_level(message):
    uid = _norm_uid(message.from_user.id)
    level = (message.text or "").strip()
    if level not in ['נמוכה', 'בינונית', 'גבוהה']:
        send_md(uid, "❌ רמת סיכון לא תקינה. נסה שוב: נמוכה / בינונית / גבוהה")
        return
    user_data[uid]['risk_level'] = level
    user_data[uid]['strategy'] = 'hybrid'
    user_data[uid]['user_id'] = uid

    # אם משום מה אין app (מניעת KeyError) – נבקש מהמשתמש להגדיר לפני שמירה
    if not user_data[uid].get('app'):
        send_md(uid, "⚠️ לא הוגדרה אפליקציה. כתוב /change והכנס שם אפליקציה תקף (למשל: Binance / Paper).")
        return

    save_user_to_mongo(uid, user_data[uid])

    mask = lambda v: (v[:4] + "..." + v[-4:]) if v and isinstance(v, str) and len(v) > 8 else (v or "(לא)")
    app = user_data[uid].get('app', '(לא מוגדר)')
    summary_lines = [
        "✅ עודכן בהצלחה!",
        f"אפליקציה: {app}",
        f"API Key: {mask(user_data[uid].get('api_key'))}",
        f"סכום יומי: ${user_data[uid]['amount']}",
        f"רמת סיכון: {user_data[uid]['risk_level']}",
        f"אסטרטגיה: {user_data[uid]['strategy']}",
    ]
    if user_data[uid].get('api_secret') is not None: summary_lines.append(f"Secret: {mask(user_data[uid].get('api_secret'))}")
    if user_data[uid].get('passphrase'): summary_lines.append(f"Passphrase: {mask(user_data[uid].get('passphrase'))}")
    if user_data[uid].get('password'): summary_lines.append(f"Password: {mask(user_data[uid].get('password'))}")
    if user_data[uid].get('api_passphrase'): summary_lines.append(f"API Passphrase: {mask(user_data[uid].get('api_passphrase'))}")
    if user_data[uid].get('uid'): summary_lines.append(f"UID: {mask(str(user_data[uid].get('uid')))}")
    if user_data[uid].get('subaccount'): summary_lines.append(f"Subaccount: {mask(user_data[uid].get('subaccount'))}")

    send_md(uid, "\n".join(summary_lines))
    user_data.pop(uid, None)
    send_md(uid, "כדי להתחיל השקעה: שלח 'יאללה תשקיע' או /invest")

# ========= Singleton Lock =========
_LOCK_SOCK = None
def _acquire_singleton_lock(port: int = 57631):
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", port))
        s.listen(1)
        global _LOCK_SOCK
        _LOCK_SOCK = s
        log.info(f"Singleton lock acquired on 127.0.0.1:{port}")
        return True
    except Exception as e:
        log.error(f"Another instance detected (singleton lock failed): {e}")
        return False

# ========= Polling =========
def run_bot():
    backoff = 3
    while True:
        try:
            log.info("Starting polling…")
            bot.polling(none_stop=True, skip_pending=True, timeout=20, long_polling_timeout=20)
        except KeyboardInterrupt:
            log.info("KeyboardInterrupt — exiting.")
            break
        except Exception as e:
            log.error(f"Polling crashed: {e}\n{traceback.format_exc()}")
            time.sleep(backoff)
            backoff = min(backoff * 2, 60)

# ===== סקדולרים =====
schedule_daily_message()
schedule_daily_pnl_report()
schedule_daily_purge()
schedule_pending_eod_dispatch()
schedule_midnight_stop_all()

# ===== main =====
if __name__ == "__main__":
    if not _acquire_singleton_lock():
        print("Another main_bot instance is already running. Exiting.")
        sys.exit(0)

    run_bot()
