"""Runs the real bot (real HTTP long-polling) against the fake Telegram. Run:  python tests/test_bot.py"""
import os
import re
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwentbot  # noqa: E402
from fake_telegram import FakeTelegram  # noqa: E402

GROUP = -100
ok_count = 0


def check(cond, msg):
    global ok_count
    if not cond:
        print("FAIL:", msg)
        raise SystemExit(1)
    ok_count += 1
    print("ok  -", msg)


def wait(fn, what, t=6):
    end = time.time() + t
    while time.time() < end:
        r = fn()
        if r:
            return r
        time.sleep(0.05)
    check(False, "timed out waiting for: " + what)


def new_challenge(fake, user):
    """User sends /gwent in the group; returns (message, code) of the NEW challenge."""
    n = len(fake.sent)
    fake.say(user, GROUP, "/gwent")
    m = wait(lambda: next((x for x in fake.sent[n:] if "wants to play" in x["text"]), None), "new challenge posted")
    return m, m["reply_markup"]["inline_keyboard"][0][0]["callback_data"].split(":")[1]


def idx(bot, key):
    return bot.cards.keys.index(key)


def b36(n, w):
    s = ""
    while n:
        s = "0123456789abcdefghijklmnopqrstuvwxyz"[n % 36] + s
        n //= 36
    return s.rjust(w, "0")


def make_payload(bot, code, winner, rounds, best=("nr_villen", 12), hf=0, gf=1, hl="nr_foltest_siegemaster", gl="ne_emhyr_emperor"):
    keys = bot.cards.keys
    hl = next(k for k in keys if k.startswith("nr_foltest")) if hl not in keys else hl
    gl = next(k for k in keys if k.startswith("ne_")) if gl not in keys else gl
    parts = ["r", code, winner] + ["%dx%d" % r for r in rounds] + ["f%s%s" % (b36(hf, 1), b36(gf, 1)),
             "l%s%s" % (b36(keys.index(hl), 2), b36(keys.index(gl), 2)), "s%s-%d" % (b36(keys.index(best[0]), 2), best[1])]
    return "_".join(parts)


def make_deck(bot, faction_key, units=24, specials=4, extra=0):
    """A legal deck as a GWD1 code, built the way the game's deck builder allows."""
    fi = [f[0] for f in bot.cards.factions].index(faction_key)
    unavailable = set(bot.cards.factions[fi][2])
    leader = next(i for i, k in enumerate(bot.cards.keys) if bot.cards.cards[k][3] == "leader" and bot.cards.cards[k][1] == faction_key)
    cards, u, sp = [], 0, 0
    for i, k in enumerate(bot.cards.keys):
        name, dk, power, row, maxn, ability = bot.cards.cards[k]
        if row == "leader" or k in unavailable or maxn < 1:
            continue
        words = dk.split(" ")
        if dk.startswith("special") or dk.startswith("weather"):
            if (dk in ("special", "weather") or faction_key in words) and sp < specials:
                cards.append((i, 1)); sp += 1
        elif dk in (faction_key, "neutral") and u < units + extra:
            n = min(maxn, 2); cards.append((i, n)); u += n
    return gwentbot.encode_deck({"faction": fi, "leader": leader, "cards": cards}), (fi, leader, cards)


def main():
    fake = FakeTelegram()
    tmp = tempfile.mkdtemp()
    cfg = {"token": fake.token, "pages_url": "https://example.github.io/gwent/", "api_base": fake.url, "proxy": "",
           "challenge_minutes": 15, "auto_confirm_hours": 12, "game_hours": 12, "db_path": os.path.join(tmp, "t.db")}
    bot = gwentbot.Bot(cfg)
    for uid, nm in ((1, "Arash"), (2, "Babak"), (3, "Cyrus")):      # these players already chose English
        bot.store.remember_name(uid, nm)
        bot.store.set_lang_user(uid, "en")
    bot.store.set_lang_chat(GROUP, "en")
    threading.Thread(target=bot.run, daemon=True).start()
    wait(lambda: bot.username == "GwentTestBot", "bot started")

    A, B, C = fake.user(1, "Arash"), fake.user(2, "Babak"), fake.user(3, "Cyrus")

    # --- 1. challenge
    fake.say(A, GROUP, "/gwent")
    m = wait(lambda: fake.sent[-1] if fake.sent else None, "challenge posted")
    check("wants to play Gwent" in m["text"] and "Arash" in m["text"], "challenge message names the challenger")
    buttons = [b["callback_data"] for b in m["reply_markup"]["inline_keyboard"][0]]
    code = buttons[0].split(":")[1]
    check(re.fullmatch(r"[A-Z2-9]{5}", code), "game code looks right (%s)" % code)

    # --- 2. accept rules
    fake.tap(A, "acc:" + code)
    wait(lambda: any("own challenge" in a.get("text", "") for a in fake.answers), "can't accept own challenge")
    fake.tap(B, "acc:" + code, msg_id=m["message_id"])
    wait(lambda: fake.edits and "Babak" in fake.edits[-1]["text"], "accept edits the group message")
    kb = fake.edits[-1]["reply_markup"]["inline_keyboard"]
    check(kb[0][0]["url"] == "https://t.me/GwentTestBot?start=g_" + code, "accepted message has the private-link button")
    check(bot.store.game(code)["state"] == "accepted", "state is accepted")
    check("starter deck" in fake.edits[-1]["text"], "players with no deck are given a starter deck on accept")
    check(len(bot.store.decks(1)) == 1 and len(bot.store.decks(2)) == 1, "starter decks are saved for both players")
    fake.tap(C, "acc:" + code)
    wait(lambda: any("no longer open" in a.get("text", "") for a in fake.answers), "third person cannot accept an accepted game")

    # --- 3. private links
    n = len(fake.sent)
    fake.say(A, A["id"], "/start g_" + code, group=False)
    wait(lambda: len(fake.sent) > n, "host link sent")
    url = fake.sent[-1]["reply_markup"]["inline_keyboard"][0][0]["url"]
    check(url.startswith("https://example.github.io/gwent/?game=%s&role=host&bot=GwentTestBot&lang=en&d=GWD1." % code),
          "host link is right and carries the starter deck: " + url)
    check("Starter" in fake.sent[-1]["text"], "host link message names the starter deck")
    n = len(fake.sent)
    fake.say(B, B["id"], "/start g_" + code, group=False)
    wait(lambda: len(fake.sent) > n, "guest link sent")
    check("role=guest" in fake.sent[-1]["reply_markup"]["inline_keyboard"][0][0]["url"], "guest link has role=guest")
    n = len(fake.sent)
    fake.say(C, C["id"], "/start g_" + code, group=False)
    wait(lambda: len(fake.sent) > n, "stranger answered")
    check("belongs to other players" in fake.sent[-1]["text"], "a stranger gets no link")

    # --- 4. one report + confirm button
    payload = make_payload(bot, code, "H", [(16, 0), (6, 0)])
    check(len(payload) <= 64, "report payload fits Telegram's 64 characters (%d)" % len(payload))
    n = len(fake.sent)
    fake.say(A, A["id"], "/start " + payload, group=False)
    wait(lambda: len(fake.sent) >= n + 2, "thanks + confirmation request sent")
    texts = [s["text"] for s in fake.sent[n:]]
    check(any("asked Babak to confirm" in t for t in texts), "reporter is thanked")
    ask = next(s for s in fake.sent[n:] if s["chat_id"] == B["id"])
    check("Strongest card" in ask["text"] and "Villentretenmerth" in ask["text"], "confirmation shows the strongest card by name")
    fake.tap(B, "cf:" + code)
    final = wait(lambda: next((s for s in fake.sent if s["chat_id"] == GROUP and "wins" in s["text"]), None), "result posted in the group")
    check("Arash" in final["text"] and "2 – 0" in final["text"], "group result names the winner and round score")
    check("Northern Realms" in final["text"] and "Round 2:  6" in final["text"], "faction and rounds shown")
    check(bot.store.game(code)["state"] == "confirmed", "game confirmed")

    # --- 5. stats
    n = len(fake.sent)
    fake.say(A, GROUP, "/stats")
    wait(lambda: len(fake.sent) > n, "stats answered")
    check("Games: 1" in fake.sent[-1]["text"] and "Wins: 1" in fake.sent[-1]["text"], "winner stats")
    n = len(fake.sent)
    fake.say(B, GROUP, "/stats")
    wait(lambda: len(fake.sent) > n, "stats answered")
    check("Losses: 1" in fake.sent[-1]["text"], "loser stats")
    n = len(fake.sent)
    fake.say(A, GROUP, "/top")
    wait(lambda: len(fake.sent) > n, "top answered")
    check("1. Arash - 1016 · 1W 0L 0D" in fake.sent[-1]["text"], "leaderboard is by rating")
    check(any("📈" in x["text"] and "Arash 1016 (+16)" in x["text"] and "Babak 984 (-16)" in x["text"] for x in fake.sent), "result message shows the rating change")
    check(bot.store.user(1)["rating"] + bot.store.user(2)["rating"] == 2000, "rating points are conserved")

    # --- 6. both players report the same: no button needed; targeted challenge
    fake.say(B, GROUP, "/gwent", reply_to={"message_id": 1, "from": A})
    m2 = wait(lambda: next((s for s in fake.sent[::-1] if "challenges" in s["text"]), None), "targeted challenge")
    code2 = m2["reply_markup"]["inline_keyboard"][0][0]["callback_data"].split(":")[1]
    fake.tap(C, "acc:" + code2)
    wait(lambda: any("someone else" in a.get("text", "") for a in fake.answers), "targeted challenge refuses others")
    fake.tap(A, "acc:" + code2)
    wait(lambda: bot.store.game(code2)["state"] == "accepted", "targeted challenge accepted by the target")
    p2 = make_payload(bot, code2, "G", [(5, 9), (7, 7), (3, 11)])   # guest (Arash) wins 2-1 with a drawn round
    fake.say(B, B["id"], "/start " + p2, group=False)
    wait(lambda: bot.store.q("SELECT 1 FROM reports WHERE code=?", (code2,)), "first report stored")
    fake.say(A, A["id"], "/start " + p2, group=False)
    f2 = wait(lambda: next((s for s in fake.sent if s["chat_id"] == GROUP and "🏆" in s["text"] and "Arash" in s["text"] and s is not final), None), "matching reports record the result")
    check("Round 2:  7  =  7" in f2["text"], "a drawn round is shown")

    # --- 7. disagreement
    m3, code3 = new_challenge(fake, A)
    fake.tap(B, "acc:" + code3)
    wait(lambda: bot.store.game(code3)["state"] == "accepted", "third accepted")
    fake.say(A, A["id"], "/start " + make_payload(bot, code3, "H", [(10, 5), (10, 5)]), group=False)
    wait(lambda: bot.store.q("SELECT 1 FROM reports WHERE code=?", (code3,)), "A reported")
    fake.say(B, B["id"], "/start " + make_payload(bot, code3, "G", [(5, 10), (5, 10)]), group=False)
    wait(lambda: any("do not agree" in s["text"] for s in fake.sent), "disagreement is flagged in the group")
    check(bot.store.game(code3)["state"] == "disputed", "state disputed")
    same = make_payload(bot, code3, "H", [(10, 5), (10, 5)])
    fake.say(B, B["id"], "/start " + same, group=False)
    wait(lambda: bot.store.game(code3)["state"] == "confirmed", "a later matching report settles it")

    # --- 8. opponent never opened the bot: the question goes to the group
    m4, code4 = new_challenge(fake, A)
    fake.tap(B, "acc:" + code4)
    wait(lambda: bot.store.game(code4)["state"] == "accepted", "fourth accepted")
    fake.blocked.add(B["id"])
    n = len(fake.sent)
    fake.say(A, A["id"], "/start " + make_payload(bot, code4, "D", [(5, 5), (6, 6)]), group=False)
    wait(lambda: any(s["chat_id"] == GROUP and "Confirm" in str(s.get("reply_markup")) for s in fake.sent[n:]), "fallback question in the group")

    # --- 9. cancel, other bots' commands, bad input
    m5, code5 = new_challenge(fake, A)
    n = len(fake.sent)
    fake.say(A, GROUP, "/gwent@SomeOtherBot")
    fake.say(A, A["id"], "/start r_BADCODE_H_1x0", group=False)
    wait(lambda: len(fake.sent) > n, "bad report answered")
    check("don't know a game" in fake.sent[-1]["text"], "unknown game code handled")
    check(sum(1 for s in fake.sent if "wants to play" in s["text"]) == 4, "command for another bot ignored")
    fake.say(A, A["id"], "/start r_garbage", group=False)
    wait(lambda: "not valid" in fake.sent[-1]["text"], "garbage payload rejected")

    # --- 9b. accounts and decks (private chat)
    fake.blocked.discard(B["id"])      # (Babak opened the bot privately in the meantime)
    check(bot.store.user(1) and bot.store.user(1)["rating"] == 1000 or bot.store.user(1)["rating"] != 0, "accounts are created automatically")
    n = len(fake.sent)
    fake.say(C, C["id"], "/start", group=False)
    wait(lambda: any("Welcome, <b>Cyrus</b>" in s["text"] for s in fake.sent[n:]), "welcome")
    check(any("rating 1000" in s["text"] for s in fake.sent[n:]), "new player gets a welcome and an account")
    realms, (rf, rl, rc) = make_deck(bot, "realms")
    monsters, _ = make_deck(bot, "monsters", units=26)
    check(len(realms) < 200, "deck codes are short enough to paste (%d characters)" % len(realms))

    def say_private(user, text):
        n = len(fake.sent)
        fake.say(user, user["id"], text, group=False)
        wait(lambda: len(fake.sent) > n, "answer to " + text[:20])
        return fake.sent[-1]

    r = say_private(A, "GWD1.xyz")
    check("❌" in r["text"] and "incomplete" in r["text"], "a cut-off code is refused")
    damaged = realms[:-3] + ("a" if realms[-3] != "a" else "b") + realms[-2:]
    r = say_private(A, damaged)
    check("damaged" in r["text"], "a damaged code is refused")
    small, _ = make_deck(bot, "realms", units=8)
    r = say_private(A, small)
    check("at least 22 unit cards" in r["text"], "a deck with too few units is refused")
    d_bad = gwentbot.decode_deck(monsters)[0]
    d_bad["faction"] = 0                                   # Monsters cards in a Northern Realms deck
    r = say_private(A, gwentbot.encode_deck(d_bad))
    check("cannot" in r["text"], "cards from another faction are refused")
    fake.say(A, GROUP, realms)
    wait(lambda: "private chat" in fake.sent[-1]["text"], "deck codes in a group are redirected")

    r = say_private(A, realms + " My Siege Deck")
    check("Saved as deck #2" in r["text"] and "My Siege Deck" in r["text"], "a saved deck joins the starter deck")
    r = say_private(A, realms)
    check("already have this deck" in r["text"], "the same deck is not saved twice")
    r = say_private(A, monsters)
    check("Saved as deck #3" in r["text"] and "Monsters" in r["text"], "another deck is saved with an automatic name")
    r = say_private(A, "/use 2")
    check("My Siege Deck" in r["text"], "choosing a deck by number")
    r = say_private(A, "/decks")
    check("⭐ <b>My Siege Deck</b>" in r["text"] and "3/6" in r["text"], "deck list marks the active deck")
    id2 = bot.store.decks(1)[2]["id"]
    fake.tap(A, "du:%d" % id2, chat=A["id"])
    wait(lambda: bot.store.user(1)["active_deck"] == id2, "choosing a deck with the button")
    r = say_private(A, "/rename 3 Eredin Rush")
    check("Renamed" in r["text"], "decks can be renamed")
    r = say_private(A, "/deck 3")
    check("Eredin Rush" in r["text"] and "Units" in r["text"] and "power" in r["text"], "deck details list the cards")
    fake.say(A, GROUP, "/decks")
    wait(lambda: "private" in fake.sent[-1]["text"], "deck commands are private")
    bot.cfg["max_decks"] = 2
    other, _ = make_deck(bot, "realms", units=24, extra=3)
    r = say_private(A, other)
    check("maximum" in r["text"], "the deck limit is enforced")
    bot.cfg["max_decks"] = 6

    # --- compact deck links: "Save deck to Telegram" in the game opens t.me/<bot>?start=d_<deck>, one tap saves it
    bot.store.remember_name(5, "Eli")
    bot.store.set_lang_user(5, "en")
    E = fake.user(5, "Eli")
    link_r = gwentbot.link_encode(bot.cards, gwentbot.decode_deck(realms)[0])
    link_m = gwentbot.link_encode(bot.cards, gwentbot.decode_deck(monsters)[0])
    check(link_r and link_m and len(link_r) <= 62 and len(link_m) <= 62, "deck links fit a start link (%d and %d characters)" % (len(link_r), len(link_m)))
    r = say_private(E, "/start d_" + link_r)
    check("Saved as deck #1" in r["text"] and "now your active deck" in r["text"], "a deck link saves the deck as the default")
    check(bot.store.active_deck(5)["code"] == realms, "the deck saved from the link is the one the game made")
    r = say_private(E, "/start d_" + link_m)
    check("Saved as deck #2" in r["text"] and bot.store.active_deck(5)["code"] == monsters, "a second deck link becomes the default straight away")
    r = say_private(E, "/start d_" + link_r)
    check("already have this deck" in r["text"] and bot.store.active_deck(5)["code"] == realms, "the same deck link is not saved twice, but becomes the default again")
    check(5 not in bot.pending_save, "a deck link does not leave the bot waiting for a paste")
    r = say_private(E, "/start d_" + link_m[:-2])
    check("❌" in r["text"] and "does not match" in r["text"], "a damaged deck link is refused with a clear message")
    check(len(bot.store.decks(5)) == 2 and 5 not in bot.pending_save, "a refused link saves nothing and leaves no paste waiting")
    small_link = gwentbot.link_encode(bot.cards, gwentbot.decode_deck(small)[0])
    r = say_private(E, "/start d_" + small_link)
    check("at least 22 unit cards" in r["text"] and len(bot.store.decks(5)) == 2 and 5 not in bot.pending_save, "a deck link with too few units is refused by the same deck rules")
    empty_link = gwentbot.link_encode(bot.cards, {"faction": 0, "leader": gwentbot.link_layout(bot.cards, 0)[0][0], "cards": []})
    r = say_private(E, "/start d_" + empty_link)
    check("at least 22 unit cards" in r["text"] and len(bot.store.decks(5)) == 2, "an empty deck link says why it is refused")
    n = len(fake.sent)
    fake.say(E, GROUP, "/start d_" + link_m)
    time.sleep(0.4)
    check(len(bot.store.decks(5)) == 2 and bot.store.active_deck(5)["code"] == realms, "a deck link sent in a group does nothing")

    # the chosen deck travels inside the private game link
    m6, code6 = new_challenge(fake, B)
    fake.tap(A, "acc:" + code6)
    wait(lambda: bot.store.game(code6)["state"] == "accepted", "game with decks accepted")
    r = say_private(A, "/start g_" + code6)
    url = r["reply_markup"]["inline_keyboard"][0][0]["url"]
    check(url.endswith("&d=" + monsters), "the active deck (Eredin Rush) is inside the link")
    check("Eredin Rush" in r["text"], "the message names the deck")
    alt = [b for row in r["reply_markup"]["inline_keyboard"][1:] for b in row]
    check(len(alt) == 2 and all(b["callback_data"].startswith("gd:" + code6) for b in alt), "the other decks are offered as choices")
    siege = next(b for b in alt if "My Siege Deck" in b["text"])
    fake.tap(A, siege["callback_data"], chat=A["id"], msg_id=r["message_id"])
    wait(lambda: any(e["chat_id"] == A["id"] and e["message_id"] == r["message_id"] and "My Siege Deck" in e["text"] for e in fake.edits), "link message switches deck")
    ed = [e for e in fake.edits if e["chat_id"] == A["id"] and e["message_id"] == r["message_id"]][-1]
    check(ed["reply_markup"]["inline_keyboard"][0][0]["url"].endswith("&d=" + realms), "the new link carries the other deck")
    r = say_private(B, "/start g_" + code6)
    check("&d=GWD1." in r["reply_markup"]["inline_keyboard"][0][0]["url"] and "Starter" in r["text"],
          "a player who never saved a deck still gets a link with their starter deck")
    bot.store.run("UPDATE games SET state='cancelled' WHERE code=?", (code6,))

    # profile, history, streak
    r = say_private(A, "/me")
    check("Rating:" in r["text"] and "Decks saved: 3/6" in r["text"] and "Playing with" in r["text"], "private profile shows rating and decks")
    check("3 wins in a row" in r["text"], "winning streak is shown (three wins: games 1, 2 and 3)")
    n = len(fake.sent)
    fake.say(A, GROUP, "/me")
    wait(lambda: len(fake.sent) > n, "group profile")
    check("Decks saved" not in fake.sent[-1]["text"] and "Rating:" in fake.sent[-1]["text"], "group profile hides the decks")
    r = say_private(A, "/history")
    check("✅ vs Babak" in r["text"] and "+" in r["text"], "history lists games with the rating change")
    # delete flow
    r = say_private(A, "/delete 3")
    check("Delete" in r["text"], "delete asks first")
    fake.tap(A, r["reply_markup"]["inline_keyboard"][0][0]["callback_data"], chat=A["id"], msg_id=r["message_id"])
    wait(lambda: len(bot.store.decks(1)) == 2, "deck deleted")
    check(bot.store.active_deck(1)["name"].startswith("Starter"), "after deleting the active deck another one is used")

    # --- 9c. languages: the first-time question, Persian texts, group language
    fake.admins.add(1)
    D = fake.user(7, "Dariush")
    GROUP2 = -200
    n = len(fake.sent)
    fake.say(D, D["id"], "/me", group=False)
    wait(lambda: len(fake.sent) > n, "language question")
    q = fake.sent[-1]
    check("choose your language" in q["text"] and "زبان" in q["text"], "a new person is asked for the language first")
    btns = [b["callback_data"] for b in q["reply_markup"]["inline_keyboard"][0]]
    check(btns == ["lg:en", "lg:fa"], "with English and Persian buttons")
    check(bot.store.lang_user(7) is None, "nothing is assumed before they answer")
    n = len(fake.sent)
    fake.tap(D, "lg:fa", chat=D["id"], msg_id=q["message_id"])
    wait(lambda: len(fake.sent) > n, "the request is answered after choosing")
    check(bot.store.lang_user(7) == "fa", "Persian is remembered")
    check(any("زبان: فارسی" in e["text"] for e in fake.edits), "the question is replaced by a Persian confirmation")
    check("امتیاز" in fake.sent[-1]["text"] and "هنوز بازی" in fake.sent[-1]["text"], "the /me they asked for is shown in Persian")
    r = say_private(D, "/help")
    check("گوئنت در مرورگر" in r["text"] and "/decks" in r["text"], "help is in Persian")
    r = say_private(D, "GWD1.xyz")
    check("❌" in r["text"] and "ناقص" in r["text"], "deck errors are in Persian")
    r = say_private(D, small)
    check("۲۲" in r["text"], "deck problems are in Persian")
    r = say_private(D, realms + " دک من")
    check("ذخیره شد" in r["text"] and "پادشاهی‌های شمال" in r["text"] and "دک من" in r["text"], "saved deck message and faction name are in Persian")
    r = say_private(D, "/decks")
    check("دک‌های شما" in r["text"] and "⭐" in r["text"], "deck list is in Persian")
    check(any("استفاده" in b["text"] for row in r["reply_markup"]["inline_keyboard"] for b in row), "buttons are in Persian")
    n = len(fake.sent)
    fake.say(D, D["id"], "/language", group=False)
    wait(lambda: len(fake.sent) > n, "language command")
    fake.tap(D, "lg:en", chat=D["id"], msg_id=fake.sent[-1]["message_id"])
    wait(lambda: bot.store.lang_user(7) == "en", "language can be changed later")
    r = say_private(D, "/me")
    check("Rating:" in r["text"], "and the texts follow")
    bot.store.set_lang_user(7, "fa")

    # a group asks for its language the first time someone uses a command; only admins may answer
    E = fake.user(5, "Elham")
    n = len(fake.sent)
    fake.say(A, GROUP2, "/gwent")
    wait(lambda: len(fake.sent) > n, "group language question")
    gq = fake.sent[-1]
    check("this group" in gq["text"] and gq["reply_markup"]["inline_keyboard"][0][1]["callback_data"] == "gl:fa", "a new group is asked for its language")
    check(not any("wants to play" in x["text"] or "می‌خواهد" in x["text"] for x in fake.sent[n:]), "no challenge before the language is chosen")
    fake.tap(E, "gl:fa", chat=GROUP2, msg_id=gq["message_id"])
    wait(lambda: any("مدیران گروه" in a.get("text", "") for a in fake.answers), "non-admins cannot choose")
    check(bot.store.lang_chat(GROUP2) is None, "the group stays unset")
    fake.tap(A, "gl:fa", chat=GROUP2, msg_id=gq["message_id"])
    ch = wait(lambda: next((x for x in fake.sent[n:] if x["chat_id"] == GROUP2 and "می‌خواهد گوئنت بازی کند" in x["text"]), None), "challenge in Persian")
    check(bot.store.lang_chat(GROUP2) == "fa", "an admin set the group language")
    check([b["text"] for b in ch["reply_markup"]["inline_keyboard"][0]] == ["✅ قبول", "✖ لغو"], "the challenge and its buttons are in Persian")
    code9 = ch["reply_markup"]["inline_keyboard"][0][0]["callback_data"].split(":")[1]
    fake.tap(D, "acc:" + code9, chat=GROUP2)
    wait(lambda: bot.store.game(code9)["state"] == "accepted", "accepted in the Persian group")
    check(any(e["chat_id"] == GROUP2 and "در برابر" in e["text"] for e in fake.edits), "the accepted message is in Persian")
    r = say_private(D, "/start g_" + code9)
    check("دک شما" in r["text"] and "دک من" in r["text"], "the Persian player's link message is in Persian and names the deck")
    check("lang=fa" in r["reply_markup"]["inline_keyboard"][0][0]["url"] and "role=guest" in r["reply_markup"]["inline_keyboard"][0][0]["url"], "the link tells the game page to use Persian")
    r = say_private(A, "/start g_" + code9)
    check("lang=en" in r["reply_markup"]["inline_keyboard"][0][0]["url"], "the other player (English) gets an English link")
    p9 = make_payload(bot, code9, "G", [(5, 9), (8, 3), (2, 7)])    # the guest (Dariush) wins 2-1
    fake.say(A, A["id"], "/start " + p9, group=False)
    wait(lambda: bot.store.q("SELECT 1 FROM reports WHERE code=?", (code9,)), "host report stored")
    ask9 = wait(lambda: next((x for x in fake.sent if x["chat_id"] == D["id"] and "گزارش کرد" in x["text"]), None), "confirmation question in Persian")
    check("قوی‌ترین کارت" in ask9["text"] and "راند 1" in ask9["text"], "the result summary is in Persian")
    check([b["text"] for b in ask9["reply_markup"]["inline_keyboard"][0]] == ["✅ تأیید", "❌ اشتباه است"], "confirm buttons are in Persian")
    fake.tap(D, "cf:" + code9, chat=D["id"], msg_id=ask9["message_id"])
    fin9 = wait(lambda: next((x for x in fake.sent if x["chat_id"] == GROUP2 and "برنده شد" in x["text"]), None), "result in the Persian group")
    check("پادشاهی‌های شمال" in fin9["text"] and "📈" in fin9["text"] and "(2 – 1 در راندها)" in fin9["text"].replace("\u200f", ""), "group result is in Persian with factions and rating")
    n = len(fake.sent)
    fake.say(D, GROUP2, "/me")
    wait(lambda: len(fake.sent) > n, "profile in Persian group")
    check("امتیاز" in fake.sent[-1]["text"] and "برد: 1" in fake.sent[-1]["text"], "profile in the Persian group")
    n = len(fake.sent)
    fake.say(D, GROUP2, "/top")
    wait(lambda: len(fake.sent) > n, "top in Persian group")
    check("جدول امتیازات" in fake.sent[-1]["text"], "leaderboard in Persian")
    # an English group is not affected, and a command for another bot never triggers the question
    n = len(fake.sent)
    fake.say(A, -300, "/gwent@SomeOtherBot")
    time.sleep(0.5)
    check(len(fake.sent) == n, "commands for other bots do not trigger the language question")

    # --- 10. expiry and auto-confirm (housekeeping)
    g5 = bot.store.q("SELECT * FROM games WHERE state='open' ORDER BY created DESC")[0]
    bot.store.run("UPDATE games SET created=? WHERE code=?", (time.time() - 3600, g5["code"]))
    bot.sweep()
    check(bot.store.game(g5["code"])["state"] == "expired", "old unanswered challenge expires")
    g4 = bot.store.game(code4)
    bot.store.run("UPDATE reports SET ts=? WHERE code=?", (time.time() - 20 * 3600, code4))
    bot.sweep()
    check(bot.store.game(code4)["state"] == "confirmed", "a lone report is accepted after the waiting time")
    check(any("did not answer" in s["text"] for s in fake.sent), "unconfirmed result is labelled")

    # --- 11. brand-new player: account + starter deck on accept, link not blocked by the language question
    F = fake.user(9, "Farhad")            # never used the bot, no language chosen, no account, no deck
    mF, codeF = new_challenge(fake, A)
    fake.tap(F, "acc:" + codeF, msg_id=mF["message_id"])
    wait(lambda: bot.store.game(codeF)["state"] == "accepted", "new player accepted")
    check(bot.store.user(9) and bot.store.user(9)["rating"] == 1000, "accepting created the new player's account")
    check(len(bot.store.decks(9)) == 1 and bot.store.decks(9)[0]["name"].startswith("Starter"),
          "accepting gave the new player a starter deck")
    check(any("starter deck" in e["text"] for e in fake.edits if e["chat_id"] == GROUP),
          "the group is told about the starter deck")
    r = say_private(F, "/start g_" + codeF)
    check("choose your language" not in r["text"] and "Gwent vs" in r["text"],
          "the game link is not blocked by the language question")
    check("&d=GWD1." in r["reply_markup"]["inline_keyboard"][0][0]["url"], "the new player's link carries their starter deck")
    check(bot.store.lang_user(9) == "en", "the new player borrowed the group's language")
    check(bot.store.game(codeF)["guest_got_link"] == 1, "fetching the link is recorded")

    # --- 12. reminder for a player who never fetched their link
    G = fake.user(10, "Gita")
    mG, codeG = new_challenge(fake, A)
    fake.tap(G, "acc:" + codeG, msg_id=mG["message_id"])
    wait(lambda: bot.store.game(codeG)["state"] == "accepted", "reminder game accepted")
    bot.store.run("UPDATE games SET updated=? WHERE code=?", (time.time() - 600, codeG))
    n = len(fake.sent)
    bot.sweep()
    rem = [s for s in fake.sent[n:] if s["chat_id"] == GROUP and "private game link" in s["text"]]
    check(len(rem) == 1 and "Gita" in rem[0]["text"] and "Arash" in rem[0]["text"],
          "players who have not fetched their link are reminded in the group")
    check(rem[0]["reply_markup"]["inline_keyboard"][0][0]["url"].endswith("?start=g_" + codeG),
          "the reminder carries the get-link button")
    n = len(fake.sent)
    bot.sweep()
    check(not any("private game link" in s["text"] for s in fake.sent[n:]), "the reminder is only sent once")

    # --- 13. private /gwent: computer or a friend
    r = say_private(A, "/gwent")
    check("Play with the computer" in r["text"] and "Play with a friend" in r["text"] and "Change deck" in r["text"],
          "private /gwent offers computer, friend, or changing the deck")
    btns = [b["callback_data"] for row in r["reply_markup"]["inline_keyboard"] for b in row]
    check(btns == ["pv:ai", "pv:friend", "pv:deck"], "the three choices are buttons")
    n = len(fake.sent)
    fake.tap(A, "pv:ai", chat=A["id"], msg_id=r["message_id"])
    wait(lambda: len(fake.sent) > n, "AI game offered")
    ai = fake.sent[-1]
    check("?ai=1&d=GWD1." in ai["reply_markup"]["inline_keyboard"][0][0]["url"] and "computer" in ai["text"],
          "play with the computer gives a link that starts the AI game with your deck")
    n = len(fake.sent)
    fake.tap(A, "pv:friend", chat=A["id"], msg_id=r["message_id"])
    wait(lambda: len(fake.sent) > n, "friend picker")
    pick = fake.sent[-1]
    check("Who do you want to challenge" in pick["text"], "friend picker asks who")
    fo = [b for row in pick["reply_markup"]["inline_keyboard"] for b in row if b["callback_data"] == "pv:fo:2"]
    check(len(fo) == 1 and fo[0]["text"] == "Babak", "a recent opponent is offered")
    n = len(fake.sent)
    fake.tap(A, "pv:fo:2", chat=A["id"], msg_id=pick["message_id"])
    wait(lambda: len(fake.sent) > n, "invite sent")
    inv = next(s for s in fake.sent[n:] if s["chat_id"] == B["id"])
    check("Up for a few rounds of Gwent?" in inv["text"], "the invite is a Witcher-flavoured DM")
    codeF = inv["reply_markup"]["inline_keyboard"][0][0]["callback_data"].split(":")[1]
    check(any("Invite sent to" in s["text"] for s in fake.sent[n:]), "the host is told the invite went out")
    n = len(fake.sent)
    fake.tap(B, "acc:" + codeF, chat=B["id"], msg_id=inv["message_id"])
    wait(lambda: bot.store.game(codeF)["state"] == "accepted", "friend accepted the DM invite")
    check(any(s["chat_id"] == A["id"] and "accepted your challenge" in s["text"] for s in fake.sent[n:]),
          "the host is told when the friend accepts")
    r = say_private(B, "/start g_" + codeF)
    check("role=guest" in r["reply_markup"]["inline_keyboard"][0][0]["url"], "the friend's link works")
    # by @username, and an unknown username gives a shareable link instead
    n = len(fake.sent)
    fake.tap(A, "pv:friend", chat=A["id"], msg_id=r["message_id"])
    wait(lambda: len(fake.sent) > n, "picker shown again")
    r = say_private(A, "@babak")
    check("Invite sent to" in r["text"], "a friend can be invited by @username")
    n = len(fake.sent)
    fake.tap(A, "pv:friend", chat=A["id"], msg_id=r["message_id"])
    wait(lambda: len(fake.sent) > n, "picker shown a third time")
    r = say_private(A, "@nobody999")
    check("t.me/GwentTestBot?start=g_" in r["text"] and "don't know" in r["text"],
          "an unknown username gets a shareable invite link")
    codeS = r["text"].split("?start=g_")[1].split()[0]
    r = say_private(C, "/start g_" + codeS)
    check(bot.store.game(codeS)["state"] == "accepted" and "role=guest" in r["reply_markup"]["inline_keyboard"][0][0]["url"],
          "tapping a shared invite link accepts the challenge and delivers the game link")

    # --- 14. choosing a default deck when a new player starts the bot
    H = fake.user(11, "Hana")                    # brand new: no account, no language yet
    n = len(fake.sent)
    fake.say(H, H["id"], "/start", group=False)
    wait(lambda: any("choose your language" in s["text"] for s in fake.sent[n:]), "language question first")
    lang_msg = next(s for s in fake.sent[n:] if "choose your language" in s["text"])
    n = len(fake.sent)
    fake.tap(H, "lg:en", chat=H["id"], msg_id=lang_msg["message_id"])
    wait(lambda: any("Choose your default deck" in s["text"] for s in fake.sent[n:]), "deck question after language")
    q = next(s for s in fake.sent[n:] if "Choose your default deck" in s["text"])
    sd = [b["callback_data"] for row in q["reply_markup"]["inline_keyboard"] for b in row]
    check(sd == ["sd:0", "sd:1", "sd:2", "sd:3", "sd:4", "sd:skip"], "the five starter decks are offered, plus decide later")
    labels = [b["text"] for row in q["reply_markup"]["inline_keyboard"] for b in row]
    check(any("Monsters" in t for t in labels) and any("Skellige" in t for t in labels), "the buttons name the factions")
    fake.tap(H, "sd:2", chat=H["id"], msg_id=q["message_id"])          # Monsters
    wait(lambda: bot.store.decks(11), "chosen deck saved")
    d = bot.store.decks(11)[0]
    check(d["code"] == gwentbot.STARTER_DECKS[2] and "Monsters" in d["name"], "the chosen starter deck is saved")
    check(bot.store.active_deck(11)["id"] == d["id"], "the chosen deck is the active one")
    check(bot.store.user(11)["starter_chosen"] == 1, "the choice is remembered")
    check(any("default deck" in e["text"] for e in fake.edits), "the player is told it is their default deck")
    n = len(fake.sent)
    fake.say(H, H["id"], "/start", group=False)
    wait(lambda: len(fake.sent) > n, "second start answered")
    time.sleep(0.3)
    check(not any("Choose your default deck" in s["text"] for s in fake.sent[n:]), "a player who chose is not asked again")
    # the chosen deck travels in their game link
    mH, codeH = new_challenge(fake, A)
    fake.tap(H, "acc:" + codeH, msg_id=mH["message_id"])
    wait(lambda: bot.store.game(codeH)["state"] == "accepted", "Hana accepts")
    r = say_private(H, "/start g_" + codeH)
    check("&d=" + gwentbot.STARTER_DECKS[2] in r["reply_markup"]["inline_keyboard"][0][0]["url"],
          "the game link carries the deck they chose")

    # in Persian, with Persian faction names
    I = fake.user(12, "Iraj")
    bot.store.remember_name(12, "Iraj")
    bot.store.set_lang_user(12, "fa")
    n = len(fake.sent)
    fake.say(I, I["id"], "/start", group=False)
    wait(lambda: any("دک پیش‌فرض" in s["text"] for s in fake.sent[n:]), "deck question in Persian")
    q = next(s for s in fake.sent[n:] if "دک پیش‌فرض" in s["text"])
    check(any("اسکلیگه" in b["text"] for row in q["reply_markup"]["inline_keyboard"] for b in row),
          "the faction buttons are in Persian")
    fake.tap(I, "sd:4", chat=I["id"], msg_id=q["message_id"])          # Skellige
    wait(lambda: bot.store.decks(12), "Persian choice saved")
    check(bot.store.decks(12)[0]["code"] == gwentbot.STARTER_DECKS[4], "the Persian player's choice is saved")

    # decide later: asked once, no deck saved, still given one on the first game
    J = fake.user(13, "Javad")
    bot.store.remember_name(13, "Javad")
    bot.store.set_lang_user(13, "en")
    n = len(fake.sent)
    fake.say(J, J["id"], "/start", group=False)
    wait(lambda: any("Choose your default deck" in s["text"] for s in fake.sent[n:]), "deck question for the skipper")
    q = next(s for s in fake.sent[n:] if "Choose your default deck" in s["text"])
    fake.tap(J, "sd:skip", chat=J["id"], msg_id=q["message_id"])
    wait(lambda: bot.store.user(13)["starter_chosen"] == 1, "skip is remembered")
    check(not bot.store.decks(13), "skipping saves no deck")
    n = len(fake.sent)
    fake.say(J, J["id"], "/start", group=False)
    wait(lambda: len(fake.sent) > n, "skipper's second start answered")
    time.sleep(0.3)
    check(not any("Choose your default deck" in s["text"] for s in fake.sent[n:]), "a player who skipped is not asked again")

    # a player with a deck of their own is never asked
    K = fake.user(14, "Kian")
    bot.store.remember_name(14, "Kian")
    bot.store.set_lang_user(14, "en")
    r = say_private(K, realms)
    check("saved" in r["text"].lower() or bot.store.decks(14), "own deck saved by pasting its code")
    n = len(fake.sent)
    fake.say(K, K["id"], "/start", group=False)
    wait(lambda: len(fake.sent) > n, "own-deck player's start answered")
    time.sleep(0.3)
    check(not any("Choose your default deck" in s["text"] for s in fake.sent[n:]), "a player with their own deck is not asked")

    # a player who only has the automatically given starter deck is asked, and choosing replaces it
    L = fake.user(15, "Laleh")
    bot.store.remember_name(15, "Laleh")
    bot.store.set_lang_user(15, "en")
    bot.ensure_starter_deck(15)
    check(len(bot.store.decks(15)) == 1, "auto starter deck given")
    n = len(fake.sent)
    fake.say(L, L["id"], "/start", group=False)
    wait(lambda: any("Choose your default deck" in s["text"] for s in fake.sent[n:]), "auto-deck player is asked")
    q = next(s for s in fake.sent[n:] if "Choose your default deck" in s["text"])
    fake.tap(L, "sd:1", chat=L["id"], msg_id=q["message_id"])          # Nilfgaard
    wait(lambda: bot.store.decks(15) and bot.store.decks(15)[0]["code"] == gwentbot.STARTER_DECKS[1], "choice replaces auto deck")
    check(len(bot.store.decks(15)) == 1, "choosing replaces the auto starter deck instead of adding another")

    # --- 15. /lang switches the language (private and group)
    # D's language is Persian at this point
    r = say_private(D, "/lang")
    check([b["callback_data"] for b in r["reply_markup"]["inline_keyboard"][0]] == ["lg:en", "lg:fa"],
          "/lang with no argument asks, like /language")
    r = say_private(D, "/lang en")
    check(bot.store.lang_user(7) == "en" and "Language: English" in r["text"], "/lang en switches to English at once")
    r = say_private(D, "/lang FA")
    check(bot.store.lang_user(7) == "fa" and "زبان: فارسی" in r["text"], "/lang fa switches to Persian at once (any case)")
    r = say_private(D, "/lang xx")
    check([b["callback_data"] for b in r["reply_markup"]["inline_keyboard"][0]] == ["lg:en", "lg:fa"],
          "an unknown language asks instead of failing")
    # the group: only admins may switch it
    n = len(fake.sent)
    fake.say(E, GROUP2, "/lang en")
    wait(lambda: len(fake.sent) > n, "non-admin group switch")
    check("Only group admins" in fake.sent[-1]["text"] and bot.store.lang_chat(GROUP2) == "fa",
          "a non-admin cannot switch the group's language")
    n = len(fake.sent)
    fake.say(A, GROUP2, "/lang en")
    wait(lambda: len(fake.sent) > n, "admin group switch")
    check(bot.store.lang_chat(GROUP2) == "en" and "now uses English" in fake.sent[-1]["text"],
          "an admin switches the group's language with /lang en")
    fake.say(A, GROUP2, "/lang fa")
    wait(lambda: bot.store.lang_chat(GROUP2) == "fa", "and back to Persian")

    # --- 16. change deck: switch between saved decks, or make a new one in the game
    # K has one deck (realms, active). The change screen lists it and offers the game editor.
    r = say_private(K, "/gwent")
    n = len(fake.sent)
    fake.tap(K, "pv:deck", chat=K["id"], msg_id=r["message_id"])
    wait(lambda: len(fake.sent) > n, "change deck screen")
    ch = fake.sent[-1]
    check("Change your deck" in ch["text"], "Change deck explains the choice")
    urls = [b["url"] for row in ch["reply_markup"]["inline_keyboard"] for b in row if "url" in b]
    check(len(urls) == 1 and "edit=1" in urls[0] and "?d=" + realms in urls[0] and "bot=GwentTestBot" in urls[0],
          "Make a new deck opens the game editor with the current deck loaded")
    use_btns = [b["callback_data"] for row in ch["reply_markup"]["inline_keyboard"] for b in row
                if b.get("callback_data", "").startswith("du:")]
    check(len(use_btns) == 1, "each saved deck has a Use button")
    # the game asked K to save a deck: pasting its code saves it AND makes it the default
    r = say_private(K, "/start save")
    check("Save your deck" in r["text"] and "Paste it here" in r["text"], "/start save asks for the pasted code")
    r = say_private(K, other)
    check("now your active deck" in r["text"], "a deck saved from the game becomes the default")
    check(len(bot.store.decks(14)) == 2 and bot.store.active_deck(14)["code"] == other,
          "the new deck is saved and active")
    # pasting the same code again (after another /start save) just makes that deck the default
    say_private(K, "/start save")
    r = say_private(K, other)
    check("already have this deck saved" in r["text"] and "now your default deck" in r["text"],
          "re-pasting a saved deck makes it the default instead of duplicating it")
    check(len(bot.store.decks(14)) == 2, "no duplicate deck is created")
    # switching back with the Use button on the change screen
    realms_id = next(d["id"] for d in bot.store.decks(14) if d["code"] == realms)
    n = len(fake.sent)
    fake.tap(K, "du:%d" % realms_id, chat=K["id"], msg_id=ch["message_id"])
    wait(lambda: bot.store.active_deck(14)["code"] == realms, "Use switches the default deck")
    # /decks also carries the Make a new deck button now
    r = say_private(K, "/decks")
    urls = [b["url"] for row in r["reply_markup"]["inline_keyboard"] for b in row if "url" in b]
    check(len(urls) == 1 and "edit=1" in urls[0], "/decks offers making a new deck in the game")
    # the game sends the player back to pick a friend for online play
    n = len(fake.sent)
    fake.say(K, K["id"], "/start play", group=False)
    wait(lambda: len(fake.sent) > n, "friend picker from the game")
    check("Who do you want to challenge" in fake.sent[-1]["text"] and bot.pending_invite.get(14),
          "/start play opens the friend picker")

    print("\nALL %d CHECKS PASSED" % ok_count)
    fake.stop()


if __name__ == "__main__":
    main()
