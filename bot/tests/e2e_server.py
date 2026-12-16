"""Fake Telegram + the real bot in one process, with a small control interface (used by the browser rehearsal)."""
import os, sys, tempfile, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwentbot
from fake_telegram import FakeTelegram

fake = FakeTelegram()
cfg = {"token": fake.token, "pages_url": sys.argv[1], "api_base": fake.url, "proxy": "", "challenge_minutes": 15,
       "auto_confirm_hours": 12, "game_hours": 12, "db_path": os.path.join(tempfile.mkdtemp(), "e2e.db")}
bot = gwentbot.Bot(cfg)
for uid, name in ((1, "Arash"), (2, "Babak")):       # the rehearsal checks English texts: they have chosen English already
    bot.store.remember_name(uid, name)
    bot.store.set_lang_user(uid, "en")
bot.store.set_lang_chat(-100, "en")
threading.Thread(target=bot.run, daemon=True).start()
print("CONTROL", fake.url, flush=True)
time.sleep(600)
