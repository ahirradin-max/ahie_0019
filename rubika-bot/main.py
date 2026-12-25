import os
import re
import sqlite3
import time
import threading
import logging
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from collections import defaultdict, deque

from rubka import Robot, Message

# Ahir Bot — practical group moderation toolkit
TOKEN = os.getenv("RUBKA_BOT_TOKEN", "").strip()
ADMIN_IDS = {value.strip() for value in os.getenv("ADMIN_IDS", "").split(",") if value.strip()}
DB_PATH = os.getenv("DB_PATH", "ahirbot.sqlite3")
WARN_LIMIT_DEFAULT = 3
WARN_MUTE_SECONDS_DEFAULT = 3600
FLOOD_COUNT_DEFAULT = 5
FLOOD_WINDOW_DEFAULT = 8

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("ahirbot")

# Render health check endpoint
class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"Ahir Bot is running")
    def log_message(self, *args):
        return

def serve_health():
    try:
        HTTPServer(("0.0.0.0", int(os.getenv("PORT", "10000"))), HealthHandler).serve_forever()
    except Exception as exc:
        log.warning("Health server stopped: %s", exc)

threading.Thread(target=serve_health, daemon=True).start()
bot = Robot(token=TOKEN, retries=3, retry_delay=1, timeout=25, safeSendMode=True) if TOKEN else None

def connection():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=15000")
    return conn

with connection() as conn:
    conn.execute("""CREATE TABLE IF NOT EXISTS group_settings(
        chat_id TEXT PRIMARY KEY, links INTEGER NOT NULL DEFAULT 0,
        spam INTEGER NOT NULL DEFAULT 1, welcome INTEGER NOT NULL DEFAULT 0,
        welcome_text TEXT NOT NULL DEFAULT 'به گروه خوش آمدی!',
        rules TEXT NOT NULL DEFAULT 'قوانین گروه هنوز ثبت نشده.',
        warn_limit INTEGER NOT NULL DEFAULT 3,
        warn_mute_seconds INTEGER NOT NULL DEFAULT 3600,
        flood_count INTEGER NOT NULL DEFAULT 5,
        flood_window INTEGER NOT NULL DEFAULT 8,
        allowed_domains TEXT NOT NULL DEFAULT ''
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS warnings(
        chat_id TEXT NOT NULL, user_id TEXT NOT NULL, count INTEGER NOT NULL DEFAULT 0,
        updated_at INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(chat_id,user_id))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS moderation_log(
        id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT NOT NULL,
        actor_id TEXT NOT NULL, target_id TEXT, action TEXT NOT NULL,
        details TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL)""")

flood_cache = defaultdict(lambda: deque(maxlen=12))

def get_settings(chat_id):
    with connection() as conn:
        conn.execute("INSERT OR IGNORE INTO group_settings(chat_id) VALUES(?)", (str(chat_id),))
        row = conn.execute("SELECT links,spam,welcome,welcome_text,rules,warn_limit,warn_mute_seconds,flood_count,flood_window,allowed_domains FROM group_settings WHERE chat_id=?", (str(chat_id),)).fetchone()
    keys = ("links","spam","welcome","welcome_text","rules","warn_limit","warn_mute_seconds","flood_count","flood_window","allowed_domains")
    return dict(zip(keys, row))

def update_setting(chat_id, key, value):
    allowed = {"links","spam","welcome","welcome_text","rules","warn_limit","warn_mute_seconds","flood_count","flood_window","allowed_domains"}
    if key not in allowed:
        raise ValueError("Unsupported setting")
    with connection() as conn:
        conn.execute("INSERT OR IGNORE INTO group_settings(chat_id) VALUES(?)", (str(chat_id),))
        conn.execute(f"UPDATE group_settings SET {key}=? WHERE chat_id=?", (value, str(chat_id)))

def log_action(chat_id, actor, target, action, details=""):
    with connection() as conn:
        conn.execute("INSERT INTO moderation_log(chat_id,actor_id,target_id,action,details,created_at) VALUES(?,?,?,?,?,?)",
                     (str(chat_id), str(actor or ""), str(target or ""), action, details[:500], int(time.time())))

def is_owner(user_id):
    return str(user_id or "") in ADMIN_IDS

def extract_admin_ids(payload):
    found = set()
    def walk(value):
        if isinstance(value, dict):
            for key in ("user_id", "sender_id", "member_guid", "user_guid", "guid"):
                candidate = value.get(key)
                if candidate and isinstance(candidate, (str, int)):
                    found.add(str(candidate))
            for child in value.values():
                if isinstance(child, (dict, list)):
                    walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)
    walk(payload)
    return found

async def group_admin_ids(chat_id):
    try:
        result = await bot.get_admin_chat(str(chat_id))
        return extract_admin_ids(result)
    except Exception as exc:
        log.info("Could not retrieve group admins: %s", exc)
        return set()

async def is_group_admin(message):
    uid = str(getattr(message, "sender_id", "") or getattr(message, "author_guid", "") or "")
    if is_owner(uid):
        return True
    return uid in await group_admin_ids(message.chat_id)

async def admin_guard(message):
    if not getattr(message, "is_group", False):
        await message.reply("این فرمان فقط داخل گروه قابل استفاده است.")
        return False
    if not await is_group_admin(message):
        await message.reply("⛔ این فرمان مخصوص مدیران گروه است.")
        return False
    return True

async def replied_user(message):
    reply_id = getattr(message, "reply_to_message_id", None)
    if not reply_id:
        return None
    try:
        data = await bot.get_message(str(message.chat_id), str(reply_id))
        if isinstance(data, dict):
            data = data.get("data", data)
            return str(data.get("sender_id") or data.get("author_guid") or "") or None
        return str(getattr(data, "sender_id", "") or "") or None
    except Exception as exc:
        log.info("Could not resolve replied user: %s", exc)
        return None

async def moderate_call(method_name, chat_id, user_id, *args, **kwargs):
    method = getattr(bot, method_name, None)
    if not method:
        raise RuntimeError(f"Rubka method unavailable: {method_name}")
    return await method(chat_id=str(chat_id), user_id=str(user_id), *args, **kwargs)

def link_domains(text):
    matches = re.findall(r"(?i)(?:https?://|www\\.)?([a-z0-9.-]+\\.[a-z]{2,})(?:/[^\\s]*)?", text or "")
    return {match.lower().removeprefix("www.") for match in matches}

def has_link(text):
    return bool(re.search(r"(?i)(https?://|www\\.|rubika\\.(ir|app)/|(?:[a-z0-9-]+\\.)+[a-z]{2,})", text or ""))

HELP_TEXT = """🤖 **آهیر بات | راهنمای مدیریت**

**عمومی**
/start — شروع
/help — راهنما
/ping — بررسی پاسخگویی
/id — شناسه گفتگو و کاربر
/rules — قوانین گروه
/report — گزارش به مدیر (با ریپلای)
/stats — آمار کوتاه گروه

**مدیریت (مدیران گروه)**
/warn — ثبت اخطار (ریپلای)
/warns — شمارش اخطار (ریپلای)
/resetwarns — پاک کردن اخطار (ریپلای)
/mute [دقیقه] — محدود کردن کاربر (ریپلای)
/unmute — رفع محدودیت (ریپلای)
/ban — مسدود کردن (ریپلای)
/unban شناسه — رفع مسدودی
/kick — بیرون کردن کاربر (ریپلای)
/del — حذف پیام (ریپلای)
/modlog — آخرین اقدامات مدیریتی

**تنظیمات گروه**
/links on|off — ضدلینک
/spam on|off — ضداسپم
/setrules متن — تنظیم قوانین
/welcome on|off — پیام خوشامدگویی
/setwelcome متن — متن خوشامدگویی
/warnlimit عدد — حد اخطار قبل از محدودیت
/flood عدد تعداد عدد ثانیه — تنظیم ضدسیل پیام

برای اجرای اقدامات، آهیر بات باید در گروه مدیر باشد و دسترسی لازم را داشته باشد."""

@bot.on_message() if bot else (lambda f: f)
async def handler(bot: Robot, message: Message):
    text = (getattr(message, "text", "") or "").strip()
    chat_id = str(getattr(message, "chat_id", "") or "")
    user_id = str(getattr(message, "sender_id", "") or getattr(message, "author_guid", "") or "")
    if not text or not chat_id or not user_id:
        return
    low = text.lower()
    parts = text.split()
    command = parts[0].split("@")[0].lower() if parts else ""
    args = parts[1:]

    if command in ("/start", "شروع"):
        await message.reply("سلام! من آهیر بات هستم. برای فهرست فرمان‌ها /help را بفرست.")
        return
    if command in ("/help", "/commands", "راهنما"):
        await message.reply(HELP_TEXT)
        return
    if command == "/ping":
        await message.reply("🏓 آهیر بات فعاله.")
        return
    if command == "/id":
        await message.reply(f"شناسه گفتگو: {chat_id}\nشناسه کاربر: {user_id}")
        return
    if command == "/rules":
        settings = get_settings(chat_id)
        await message.reply("📜 قوانین گروه\n" + settings["rules"])
        return
    if command == "/stats":
        try:
            with connection() as conn:
                warns = conn.execute("SELECT COALESCE(SUM(count),0) FROM warnings WHERE chat_id=?", (chat_id,)).fetchone()[0]
                actions = conn.execute("SELECT COUNT(*) FROM moderation_log WHERE chat_id=?", (chat_id,)).fetchone()[0]
            count = await bot.get_chat_member_count(chat_id)
            count_data = count.get("data", count) if isinstance(count, dict) else count
            member_count = count_data.get("count", count_data.get("member_count", "نامشخص")) if isinstance(count_data, dict) else "نامشخص"
            await message.reply(f"📊 آمار گروه\nاعضا: {member_count}\nاخطارهای ثبت‌شده: {warns}\nاقدامات مدیریتی: {actions}")
        except Exception:
            await message.reply("📊 آمار محلی\nبرای تعداد اعضا، دسترسی ربات به اطلاعات گروه لازم است.")
        return
    if command == "/report":
        if not getattr(message, "is_group", False):
            await message.reply("گزارش را داخل گروه و با ریپلای به پیام ارسال کن.")
            return
        target_id = await replied_user(message)
        if not target_id:
            await message.reply("برای گزارش، روی پیام موردنظر ریپلای کن.")
            return
        note = " ".join(args) or "بدون توضیح"
        recipients = set(ADMIN_IDS) | (await group_admin_ids(chat_id))
        sent = 0
        for admin_id in recipients:
            try:
                await bot.send_message(admin_id, f"📣 گزارش گروه {chat_id}\nگزارش‌دهنده: {user_id}\nکاربر موردگزارش: {target_id}\nشرح: {note}")
                sent += 1
            except Exception:
                continue
        if sent:
            await message.reply(f"گزارش برای {sent} مدیر ارسال شد.")
        else:
            await message.reply("ارسال گزارش به پیوی مدیران ممکن نشد؛ مدیران باید ابتدا پیوی ربات را باز کنند یا شناسه‌شان در ADMIN_IDS ثبت باشد.")
        log_action(chat_id, user_id, target_id, "report", note)
        return

    # moderation and configuration commands are group-admin only
    mod_commands = {"/warn","/warns","/resetwarns","/mute","/unmute","/ban","/unban","/kick","/del",
                    "/links","/spam","/setrules","/welcome","/setwelcome","/warnlimit","/flood","/modlog","/allowdomain","/domains"}
    if command in mod_commands:
        if not await admin_guard(message):
            return

    if command in ("/warn", "/warns", "/resetwarns", "/mute", "/unmute", "/ban", "/kick", "/del"):
        target_id = await replied_user(message)
        if not target_id:
            await message.reply("برای این فرمان روی پیام کاربر ریپلای کن.")
            return
        if target_id == user_id:
            await message.reply("این فرمان روی خودت اجرا نمی‌شود.")
            return
        if command == "/del":
            try:
                await bot.delete_message(chat_id, str(message.reply_to_message_id))
                await message.reply("🗑 پیام حذف شد.")
                log_action(chat_id, user_id, target_id, "delete_message")
            except Exception as exc:
                await message.reply("حذف پیام انجام نشد؛ دسترسی حذف پیام را بررسی کن.")
                log.info("Delete failed: %s", exc)
            return
        if command == "/warn":
            with connection() as conn:
                conn.execute("INSERT INTO warnings(chat_id,user_id,count,updated_at) VALUES(?,?,1,?) ON CONFLICT(chat_id,user_id) DO UPDATE SET count=count+1,updated_at=excluded.updated_at",
                             (chat_id, target_id, int(time.time())))
                count = conn.execute("SELECT count FROM warnings WHERE chat_id=? AND user_id=?", (chat_id, target_id)).fetchone()[0]
            settings = get_settings(chat_id)
            await message.reply(f"⚠️ اخطار ثبت شد. تعداد اخطارها: {count}/{settings['warn_limit']}")
            log_action(chat_id, user_id, target_id, "warn", f"count={count}")
            if count >= int(settings["warn_limit"]):
                try:
                    until = int(time.time()) + int(settings["warn_mute_seconds"])
                    await moderate_call("restrict_chat_member", chat_id, target_id, until=until)
                    await message.reply(f"🔇 کاربر به دلیل رسیدن به حد اخطار، برای {int(settings['warn_mute_seconds'])//60} دقیقه محدود شد.")
                    log_action(chat_id, user_id, target_id, "auto_mute", f"until={until}")
                    with connection() as conn:
                        conn.execute("UPDATE warnings SET count=0,updated_at=? WHERE chat_id=? AND user_id=?", (int(time.time()), chat_id, target_id))
                except Exception as exc:
                    await message.reply("اخطار ثبت شد؛ محدودسازی خودکار انجام نشد. دسترسی ربات را بررسی کن.")
                    log.info("Auto mute failed: %s", exc)
            return
        if command == "/warns":
            with connection() as conn:
                row = conn.execute("SELECT count FROM warnings WHERE chat_id=? AND user_id=?", (chat_id, target_id)).fetchone()
            await message.reply(f"تعداد اخطارهای کاربر: {row[0] if row else 0}")
            return
        if command == "/resetwarns":
            with connection() as conn:
                conn.execute("DELETE FROM warnings WHERE chat_id=? AND user_id=?", (chat_id, target_id))
            await message.reply("اخطارهای کاربر پاک شد.")
            log_action(chat_id, user_id, target_id, "reset_warns")
            return
        if command == "/mute":
            minutes = 30
            if args:
                try:
                    minutes = max(1, min(10080, int(args[0])))
                except ValueError:
                    await message.reply("کاربرد: /mute [دقیقه] (حداکثر ۷ روز)")
                    return
            try:
                await moderate_call("restrict_chat_member", chat_id, target_id, until=int(time.time()) + minutes*60)
                await message.reply(f"🔇 کاربر برای {minutes} دقیقه محدود شد.")
                log_action(chat_id, user_id, target_id, "mute", f"{minutes} minutes")
            except Exception as exc:
                await message.reply("محدودسازی ناموفق بود؛ سطح دسترسی مدیریتی ربات را بررسی کن.")
                log.info("Mute failed: %s", exc)
            return
        if command == "/unmute":
            try:
                await moderate_call("restrict_chat_member", chat_id, target_id, until=0)
                await message.reply("🔊 محدودیت کاربر برداشته شد.")
                log_action(chat_id, user_id, target_id, "unmute")
            except Exception as exc:
                await message.reply("رفع محدودیت ناموفق بود؛ دسترسی ربات را بررسی کن.")
                log.info("Unmute failed: %s", exc)
            return
        if command == "/ban":
            try:
                await moderate_call("ban_member_chat", chat_id, target_id)
                await message.reply("⛔ کاربر از گروه مسدود شد.")
                log_action(chat_id, user_id, target_id, "ban")
            except Exception as exc:
                await message.reply("مسدودسازی ناموفق بود؛ دسترسی ربات را بررسی کن.")
                log.info("Ban failed: %s", exc)
            return
        if command == "/kick":
            try:
                await moderate_call("ban_member_chat", chat_id, target_id)
                await moderate_call("unban_chat_member", chat_id, target_id)
                await message.reply("👢 کاربر از گروه خارج شد.")
                log_action(chat_id, user_id, target_id, "kick")
            except Exception as exc:
                await message.reply("خارج کردن کاربر ناموفق بود؛ دسترسی ربات را بررسی کن.")
                log.info("Kick failed: %s", exc)
            return

    if command == "/unban":
        if not args:
            await message.reply("کاربرد: /unban شناسه_کاربر")
            return
        target_id = args[0]
        try:
            await moderate_call("unban_chat_member", chat_id, target_id)
            await message.reply("رفع مسدودی انجام شد.")
            log_action(chat_id, user_id, target_id, "unban")
        except Exception as exc:
            await message.reply("رفع مسدودی ناموفق بود؛ شناسه و دسترسی ربات را بررسی کن.")
            log.info("Unban failed: %s", exc)
        return

    if command in ("/links", "/spam", "/welcome"):
        if len(args) != 1 or args[0].lower() not in ("on","off"):
            await message.reply(f"کاربرد: {command} on یا {command} off")
            return
        key = {"/links":"links", "/spam":"spam", "/welcome":"welcome"}[command]
        update_setting(chat_id, key, int(args[0].lower() == "on"))
        await message.reply(f"تنظیم {command} {'روشن' if args[0].lower() == 'on' else 'خاموش'} شد.")
        log_action(chat_id, user_id, None, "setting", f"{key}={args[0].lower()}")
        return
    if command == "/allowdomain":
        if len(args) != 1:
            await message.reply("کاربرد: /allowdomain example.com")
            return
        domain = args[0].lower().strip().removeprefix("https://").removeprefix("http://").removeprefix("www.").split("/")[0]
        if not re.fullmatch(r"[a-z0-9-]+(?:\\.[a-z0-9-]+)+", domain):
            await message.reply("دامنه معتبر نیست.")
            return
        settings = get_settings(chat_id)
        domains = {item.strip().lower() for item in settings["allowed_domains"].split(",") if item.strip()}
        domains.add(domain)
        update_setting(chat_id, "allowed_domains", ",".join(sorted(domains))[:1000])
        await message.reply(f"دامنه مجاز شد: {domain}")
        log_action(chat_id, user_id, None, "allow_domain", domain)
        return
    if command == "/domains":
        domains = [item.strip() for item in get_settings(chat_id)["allowed_domains"].split(",") if item.strip()]
        await message.reply("دامنه‌های مجاز: " + (", ".join(domains) if domains else "هیچ دامنه‌ای ثبت نشده."))
        return
    if command == "/setrules":
        value = text.partition(" ")[2].strip()
        if not value:
            await message.reply("متن قوانین را بعد از فرمان وارد کن. مثال: /setrules احترام به اعضا الزامی است")
            return
        update_setting(chat_id, "rules", value[:3500])
        await message.reply("📜 قوانین گروه به‌روزرسانی شد.")
        log_action(chat_id, user_id, None, "set_rules")
        return
    if command == "/setwelcome":
        value = text.partition(" ")[2].strip()
        if not value:
            await message.reply("متن خوشامدگویی را بعد از فرمان وارد کن.")
            return
        update_setting(chat_id, "welcome_text", value[:1000])
        update_setting(chat_id, "welcome", 1)
        await message.reply("متن خوشامدگویی ثبت و روشن شد.")
        log_action(chat_id, user_id, None, "set_welcome")
        return
    if command == "/warnlimit":
        if len(args) != 1:
            await message.reply("کاربرد: /warnlimit عدد (۱ تا ۱۰)")
            return
        try:
            limit = max(1, min(10, int(args[0])))
        except ValueError:
            await message.reply("عدد معتبر وارد کن.")
            return
        update_setting(chat_id, "warn_limit", limit)
        await message.reply(f"حد اخطار روی {limit} تنظیم شد.")
        log_action(chat_id, user_id, None, "warn_limit", str(limit))
        return
    if command == "/flood":
        if len(args) != 4 or args[0].lower() != "عدد" or args[2].lower() != "عدد":
            await message.reply("کاربرد: /flood عدد 5 عدد 8  (۵ پیام در ۸ ثانیه)")
            return
        try:
            count = max(3, min(10, int(args[1])))
            window = max(3, min(30, int(args[3])))
        except ValueError:
            await message.reply("عددهای معتبر وارد کن.")
            return
        update_setting(chat_id, "flood_count", count)
        update_setting(chat_id, "flood_window", window)
        await message.reply(f"ضدسیل تنظیم شد: {count} پیام در {window} ثانیه.")
        log_action(chat_id, user_id, None, "flood_config", f"{count}/{window}")
        return
    if command == "/modlog":
        with connection() as conn:
            rows = conn.execute("SELECT actor_id,target_id,action,details,created_at FROM moderation_log WHERE chat_id=? ORDER BY id DESC LIMIT 8", (chat_id,)).fetchall()
        if not rows:
            await message.reply("هنوز اقدامی در گزارش مدیریتی ثبت نشده.")
            return
        lines = ["🧾 آخرین اقدامات مدیریتی"]
        for actor, target, action, details, stamp in rows:
            when = datetime.fromtimestamp(stamp, timezone.utc).strftime("%m-%d %H:%M UTC")
            lines.append(f"• {when} | {action} | هدف: {target or '—'} | {details or ''}")
        await message.reply("\n".join(lines))
        return

    # automated group moderation for non-command text
    if getattr(message, "is_group", False) and not command.startswith("/"):
        settings = get_settings(chat_id)
        if settings["links"] and has_link(text):
            domains = link_domains(text)
            allowed = {d.strip().lower().removeprefix("www.") for d in settings["allowed_domains"].split(",") if d.strip()}
            if not domains or not domains.issubset(allowed):
                try:
                    await bot.delete_message(chat_id, str(message.message_id))
                    await bot.send_message(chat_id, "🔗 ارسال لینک در این گروه مجاز نیست.")
                    log_action(chat_id, user_id, None, "anti_link", text[:120])
                except Exception as exc:
                    log.info("Anti-link delete failed: %s", exc)
                return
        if settings["spam"]:
            now = time.time()
            bucket = flood_cache[(chat_id, user_id)]
            bucket.append(now)
            count = int(settings["flood_count"])
            window = int(settings["flood_window"])
            if len(bucket) >= count and bucket[-1] - bucket[-count] <= window:
                try:
                    for mid in list(getattr(message, "message_id", "") for _ in range(1)):
                        if mid:
                            await bot.delete_message(chat_id, str(mid))
                    await bot.send_message(chat_id, "⚠️ آهسته‌تر پیام بده؛ ضدسیل فعال است.")
                    bucket.clear()
                    log_action(chat_id, user_id, None, "anti_flood")
                except Exception as exc:
                    log.info("Anti-flood action failed: %s", exc)

@bot.on_startup() if bot else (lambda f: f)
async def startup(bot: Robot):
    log.info("Ahir Bot is online.")

if TOKEN:
    bot.run()
else:
    log.error("RUBKA_BOT_TOKEN is not set; service is awaiting configuration.")
    threading.Event().wait()
