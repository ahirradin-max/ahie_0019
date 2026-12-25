import os, re, sqlite3, time, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from collections import defaultdict, deque
from rubka import Robot, Message

TOKEN = os.getenv("RUBKA_BOT_TOKEN", "").strip()
class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"Ahir Bot service")
    def log_message(self, *args): pass
threading.Thread(target=lambda: HTTPServer(("0.0.0.0", int(os.getenv("PORT", "10000"))), Health).serve_forever(), daemon=True).start()
ADMIN_IDS = {x.strip() for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()}
bot = Robot(token=TOKEN, retries=3, retry_delay=1, timeout=20) if TOKEN else None
DB = os.getenv("DB_PATH", "ahirbot.sqlite3")
recent = defaultdict(lambda: deque(maxlen=6))

def db():
    return sqlite3.connect(DB)

with db() as c:
    c.execute("CREATE TABLE IF NOT EXISTS warnings(chat TEXT, user TEXT, count INTEGER DEFAULT 0, PRIMARY KEY(chat,user))")
    c.execute("CREATE TABLE IF NOT EXISTS settings(chat TEXT PRIMARY KEY, links INTEGER DEFAULT 0, welcome TEXT DEFAULT '')")

def is_admin(uid):
    return str(uid or "") in ADMIN_IDS

def reply(message, text):
    return message.reply(text)

@bot.on_message() if bot else (lambda f: f)
async def handler(bot: Robot, message: Message):
    text = (getattr(message, "text", "") or "").strip()
    chat = str(getattr(message, "chat_id", "") or "")
    uid = str(getattr(message, "author_guid", "") or "")
    if not text or not chat or not uid:
        return
    low = text.lower()

    if low in ("/start", "شروع"):
        await reply(message, "سلام! من «آهیر بات» هستم. برای امکانات و راهنما /help را بفرست.")
        return
    if low in ("/help", "راهنما", "راهنما ربات"):
        await reply(message, "🤖 آهیر بات | راهنمای فرمان‌ها\n/help — راهنما\n/ping — بررسی پاسخگویی\n/id — شناسه گفتگو و کاربر\n\nفرمان‌های مدیر گروه (شناسه مدیر باید در ADMIN_IDS ثبت باشد):\n/warn — اخطار به کاربر با ریپلای\n/warns — شمارش اخطار کاربر با ریپلای\n/resetwarns — پاک کردن اخطار با ریپلای\n/links on|off — تنظیم هشدار لینک‌ها\n\nبرای کارکرد درست، ربات را به گروه اضافه کنید و دسترسی‌های مدیریتی لازم را از مدیر گروه بدهید.")
        return
    if low == "/ping":
        await reply(message, "🏓 آهیر بات فعاله.")
        return
    if low == "/id":
        await reply(message, f"Chat ID: {chat}\nUser ID: {uid}")
        return

    # basic anti-flood notice; no mass actions or silent deletions
    now = time.time()
    bucket = recent[(chat, uid)]
    bucket.append(now)
    if len(bucket) >= 5 and bucket[-1] - bucket[0] < 8:
        await reply(message, "⚠️ آهسته‌تر پیام بده؛ ضداسپم فعال است.")
        bucket.clear()

    if low.startswith("/links"):
        if not is_admin(uid):
            await reply(message, "⛔ این فرمان فقط برای مدیر تعیین‌شده است.")
            return
        parts = low.split()
        if len(parts) != 2 or parts[1] not in ("on", "off"):
            await reply(message, "کاربرد: /links on یا /links off")
            return
        with db() as c:
            c.execute("INSERT INTO settings(chat,links) VALUES(?,?) ON CONFLICT(chat) DO UPDATE SET links=excluded.links", (chat, int(parts[1]=="on")))
        await reply(message, "تنظیم ضدلینک ثبت شد: " + ("روشن" if parts[1]=="on" else "خاموش"))
        return

    if low in ("/warn", "/warns", "/resetwarns"):
        if not is_admin(uid):
            await reply(message, "⛔ این فرمان فقط برای مدیر تعیین‌شده است.")
            return
        target = getattr(message, "reply_to_message", None)
        target_id = str(getattr(target, "author_guid", "") or "")
        if not target_id:
            await reply(message, "برای استفاده، روی پیام کاربر ریپلای کن.")
            return
        if low == "/warn":
            with db() as c:
                c.execute("INSERT INTO warnings(chat,user,count) VALUES(?,?,1) ON CONFLICT(chat,user) DO UPDATE SET count=count+1", (chat,target_id))
                count = c.execute("SELECT count FROM warnings WHERE chat=? AND user=?", (chat,target_id)).fetchone()[0]
            await reply(message, f"⚠️ اخطار ثبت شد. تعداد اخطارها: {count}")
        elif low == "/warns":
            with db() as c:
                row = c.execute("SELECT count FROM warnings WHERE chat=? AND user=?", (chat,target_id)).fetchone()
            await reply(message, f"تعداد اخطارها: {row[0] if row else 0}")
        else:
            with db() as c:
                c.execute("DELETE FROM warnings WHERE chat=? AND user=?", (chat,target_id))
            await reply(message, "اخطارهای کاربر پاک شد.")
        return

    with db() as c:
        row = c.execute("SELECT links FROM settings WHERE chat=?", (chat,)).fetchone()
    if row and row[0] and re.search(r"(https?://|www\.|rubika\.ir/)", low):
        await reply(message, "🔗 ارسال لینک در این گروه محدود شده؛ لطفاً از مدیر گروه اجازه بگیر.")

@bot.on_startup() if bot else (lambda f: f)
async def startup(bot: Robot):
    print("Ahir Bot is online.")

if TOKEN:
    bot.run()
else:
    print("RUBKA_BOT_TOKEN is not set; service is awaiting configuration.")
    threading.Event().wait()
