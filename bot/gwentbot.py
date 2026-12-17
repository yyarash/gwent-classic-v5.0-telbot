#!/usr/bin/env python3
"""Gwent challenge bot for Telegram (English and Persian).

What it does (it never touches the game itself; the game runs in the players' browsers):
  1. In a group, someone sends /gwent. The bot posts a challenge with an Accept button.
  2. When someone accepts, each player taps one button and gets a private message with their own game link
     (with their chosen deck inside it).
  3. After the match, the game page offers a "Report result to Telegram" link that opens this bot with the
     result inside it. When both players' reports match (or the other player presses Confirm), the bot posts
     the result in the group and updates the accounts (rating, record, history).
  4. Every player has an account (rating, record, saved decks). Decks are saved by pasting the deck code that
     the game page copies.

Languages: the first time a person talks to the bot (and the first time it is used in a group) it asks for the
language: English or فارسی. /language changes it later.

Only the Python standard library is used (works on Python 3.6+, including old Windows 7 machines).
Run:  python gwentbot.py          (settings are read from config.json next to this file)
"""
import html
import json
import logging
import os
import random
import re
import socket
import sqlite3
import ssl
import struct
import sys
import time
import traceback
import http.client
import urllib.error
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
LANGS = ("en", "fa")
log = logging.getLogger("gwentbot")

# --------------------------------------------------------------------------- texts (English / Persian)
# Each line: key, English, Persian. {name} style placeholders; values are escaped before they are put in.
_TEXTS = [
    ("lang_prompt", "🌐 Please choose your language.\nلطفاً زبان خود را انتخاب کنید.",
     "🌐 Please choose your language.\nلطفاً زبان خود را انتخاب کنید."),
    ("lang_prompt_group", "🌐 Please choose the language of this group.\nلطفاً زبان این گروه را انتخاب کنید.",
     "🌐 Please choose the language of this group.\nلطفاً زبان این گروه را انتخاب کنید."),
    ("lang_changed", "✅ Language: English.", "✅ زبان: فارسی."),
    ("lang_group_changed", "✅ This group now uses English.", "✅ زبان این گروه اکنون فارسی است."),
    ("lang_admin_only", "Only group admins can change the language of the group.",
     "فقط مدیران گروه می‌توانند زبان گروه را تغییر دهند."),
    ("help",
     "<b>Gwent in your browser</b>\n"
     "/gwent - challenge the group (or reply to someone's message with /gwent to challenge them); "
     "in a private chat, play with the computer, invite a friend, or change your deck\n"
     "/me - your account: rating, record, history (reply to someone to see theirs)\n"
     "/top - rating leaderboard of this group\n"
     "/cancel - cancel your open challenge\n"
     "/language or /lang - change the language (/lang en or /lang fa switches at once)\n\n"
     "<b>Your decks</b> (private chat with me)\n"
     "/decks - your saved decks, choose the one you play\n"
     "/deck [n] - see a deck's cards\n"
     "/rename n name, /delete n\n"
     "/history - your last games\n\n"
     "To save a deck: build it in the game, press <i>Copy deck code</i>, and paste the code here. "
     "After a challenge is accepted, your chosen deck is in your private game link. "
     "When the match ends, press <i>Report result to Telegram</i> on the game page.",
     "<b>گوئنت در مرورگر</b>\n"
     "/gwent - گروه را به یک بازی دعوت کنید (یا روی پیام یک نفر ریپلای کنید و /gwent بزنید تا فقط او را به چالش بکشید)؛ "
     "در چت خصوصی، با کامپیوتر بازی کنید، یک دوست را دعوت کنید یا دک خود را عوض کنید\n"
     "/me - حساب شما: امتیاز، سابقه و تاریخچه (روی پیام کسی ریپلای کنید تا حساب او را ببینید)\n"
     "/top - جدول امتیازات این گروه\n"
     "/cancel - لغو چالش باز شما\n"
     "/language یا /lang - تغییر زبان (با /lang en یا /lang fa بلافاصله عوض می‌شود)\n\n"
     "<b>دک‌های شما</b> (در چت خصوصی با من)\n"
     "/decks - دک‌های ذخیره‌شده و انتخاب دکِ بازی\n"
     "/deck [n] - دیدن کارت‌های یک دک\n"
     "/rename n name و /delete n\n"
     "/history - آخرین بازی‌های شما\n\n"
     "برای ذخیرهٔ دک: آن را در بازی بسازید، دکمهٔ «کپی کد دک» (Copy deck code) را بزنید و کد را اینجا بفرستید. "
     "وقتی چالشی قبول شود، دک انتخابی شما در لینک خصوصی بازی‌تان است. "
     "پس از پایان بازی، در صفحهٔ بازی دکمهٔ «گزارش نتیجه به تلگرام» را بزنید."),
    ("welcome",
     "👋 Welcome, <b>{name}</b>! Your Gwent account is ready (rating {rating}).\n\n"
     "• /me - your rating, record and history\n"
     "• /decks - your saved decks\n"
     "• Save a deck: in the game press <i>Copy deck code</i>, then paste the code here.\n"
     "• Challenge your group with /gwent in the group chat.\n\n/help shows everything.",
     "👋 خوش آمدید، <b>{name}</b>! حساب گوئنت شما آماده است (امتیاز {rating}).\n\n"
     "• /me - امتیاز، سابقه و تاریخچهٔ شما\n"
     "• /decks - دک‌های ذخیره‌شدهٔ شما\n"
     "• ذخیرهٔ دک: در بازی دکمهٔ «کپی کد دک» (Copy deck code) را بزنید و کد را اینجا بفرستید.\n"
     "• با /gwent در چت گروه، دوستانتان را به بازی دعوت کنید.\n\nبا /help همهٔ دستورها را می‌بینید."),
    ("private_only", "That one is private: talk to me here {url}", "این دستور خصوصی است؛ اینجا با من صحبت کنید: {url}"),
    ("group_only", "Send /gwent in a group chat to challenge your friends.",
     "برای دعوت دوستانتان به بازی، /gwent را در یک گروه بفرستید."),
    ("code_private", "Please send deck codes to me in a private chat: {url}", "لطفاً کد دک را در چت خصوصی برای من بفرستید: {url}"),
    # ---- challenge
    ("ch_replaced", "⚔️ This challenge was replaced by a new one.", "⚔️ این چالش با چالش جدیدی جایگزین شد."),
    ("ch_open", "⚔️ {host} wants to play Gwent! Anyone can accept.", "⚔️ {host} می‌خواهد گوئنت بازی کند! هر کسی می‌تواند قبول کند."),
    ("ch_target", "⚔️ {host} challenges {target} to a game of Gwent!", "⚔️ {host}، {target} را به یک بازی گوئنت دعوت کرد!"),
    ("btn_accept", "✅ Accept", "✅ قبول"),
    ("btn_cancel", "✖ Cancel", "✖ لغو"),
    ("cancelled_by", "✖ {host} cancelled the game.", "✖ {host} بازی را لغو کرد."),
    ("no_open", "You have no open challenge.", "شما چالش بازی ندارید."),
    ("cancelled", "Cancelled.", "لغو شد."),
    ("game_gone", "This game is no longer available.", "این بازی دیگر در دسترس نیست."),
    ("only_host_cancel", "Only the player who started it can cancel.", "فقط بازیکنی که چالش را شروع کرده می‌تواند آن را لغو کند."),
    ("already_done", "Already finished.", "قبلاً تمام شده است."),
    ("not_open", "This challenge is no longer open.", "این چالش دیگر باز نیست."),
    ("own_challenge", "You can't accept your own challenge.", "نمی‌توانید چالش خودتان را قبول کنید."),
    ("someone_else", "This challenge is for someone else.", "این چالش برای شخص دیگری است."),
    ("accepted_text",
     "⚔️ {host} vs {guest}\n\nBoth players: tap the button to get your private game link, then open it on the device "
     "you will play on. The host opens first.",
     "⚔️ {host} در برابر {guest}\n\nهر دو بازیکن: دکمه را بزنید تا لینک خصوصی بازی‌تان را بگیرید و آن را روی دستگاهی که "
     "با آن بازی می‌کنید باز کنید. میزبان اول باز می‌کند."),
    ("btn_get_link", "🎮 Get my game link", "🎮 دریافت لینک بازی من"),
    ("btn_cancel_game", "✖ Cancel game", "✖ لغو بازی"),
    ("accepted_ans", "Accepted!", "قبول شد!"),
    ("starter_given",
     "🃏 {name} is new here, so I gave them a starter deck ({faction}) — they can change it later with /decks.",
     "🃏 {name} تازه‌وارد است، پس یک دک آغازین ({faction}) به او دادم — بعداً با /decks می‌تواند آن را عوض کند."),
    ("starter_pick",
     "🃏 <b>Choose your default deck</b>\n\nEvery game link I send you carries your chosen deck. "
     "Pick one of the five starter decks to begin with — you can build and save your own decks later with /decks.",
     "🃏 <b>دک پیش‌فرضتان را انتخاب کنید</b>\n\nهر لینک بازی که برایتان می‌فرستم دک انتخابی شما را دارد. "
     "برای شروع یکی از پنج دک آغازین را انتخاب کنید — بعداً با /decks می‌توانید دک‌های خودتان را بسازید و ذخیره کنید."),
    ("starter_chosen",
     "🃏 <b>{name}</b> is now your default deck.\n\nIt will be in every game link I send you. "
     "Change it or save your own decks anytime with /decks — and /gwent in a group starts a challenge.",
     "🃏 <b>{name}</b> حالا دک پیش‌فرض شماست.\n\nدر هر لینک بازی که برایتان می‌فرستم خواهد بود. "
     "هر وقت خواستید با /decks آن را عوض کنید یا دک‌های خودتان را ذخیره کنید — و /gwent در گروه یک چالش شروع می‌کند."),
    ("btn_starter_skip", "Decide later", "بعداً تصمیم می‌گیرم"),
    ("starter_skipped",
     "No problem. I'll give you a starter deck when you play your first game, and you can pick or save "
     "your own decks anytime with /decks.",
     "مشکلی نیست. وقتی اولین بازی‌تان را انجام دهید یک دک آغازین به شما می‌دهم و هر وقت خواستید با /decks "
     "می‌توانید دک‌های خودتان را انتخاب یا ذخیره کنید."),
    ("link_reminder",
     "⏰ {names} — tap the button below to get your private game link. It opens a private chat with me "
     "and sends you straight to the game.",
     "⏰ {names} — دکمهٔ زیر را بزنید تا لینک خصوصی بازی‌تان را بگیرید. یک چت خصوصی با من باز می‌شود "
     "و مستقیم به بازی می‌روید."),
    # ---- private /gwent: computer or a friend
    ("pv_title",
     "⚔️ <b>Gwent — who do you want to play?</b>\n\n"
     "🤖 <b>Play with the computer</b> — a quick game against the AI, just for practice (no rating).\n"
     "⚔️ <b>Play with a friend</b> — I'll send them an invite in a private message.\n"
     "🃏 <b>Change deck</b> — switch between your saved decks, or make a new one in the game.",
     "⚔️ <b>گوئنت — با چه کسی می‌خواهید بازی کنید؟</b>\n\n"
     "🤖 <b>بازی با کامپیوتر</b> — یک بازی سریع با هوش مصنوعی، فقط برای تمرین (بدون امتیاز).\n"
     "⚔️ <b>بازی با یک دوست</b> — در یک پیام خصوصی برای او دعوت می‌فرستم.\n"
     "🃏 <b>تغییر دک</b> — بین دک‌های ذخیره‌شده‌تان جابه‌جا شوید یا در بازی یکی جدید بسازید."),
    ("btn_ai", "🤖 Play with the computer", "🤖 بازی با کامپیوتر"),
    ("btn_friend", "⚔️ Play with a friend", "⚔️ بازی با یک دوست"),
    ("btn_change_deck", "🃏 Change deck", "🃏 تغییر دک"),
    ("btn_new_deck", "✨ Make a new deck", "✨ ساخت دک جدید"),
    ("change_title",
     "🃏 <b>Change your deck</b>\n\n"
     "Tap a deck's <b>Use</b> button to make it your default — every game link from then on uses it.\n\n"
     "<b>Make a new deck</b> opens the game with your current deck loaded. Edit it there, press "
     "<b>Save deck to Telegram</b>, and paste the code here — it becomes your default.",
     "🃏 <b>تغییر دک</b>\n\n"
     "برای اینکه دکی دک پیش‌فرض‌تان شود، دکمهٔ <b>استفاده</b> آن را بزنید — از آن به بعد همهٔ لینک‌های بازی با آن دک باز می‌شوند.\n\n"
     "<b>ساخت دک جدید</b> بازی را با دک فعلی‌تان باز می‌کند. آنجا ویرایشش کنید، <b>ذخیرهٔ دک در تلگرام</b> را بزنید "
     "و کد را اینجا بفرستید — دک پیش‌فرض‌تان می‌شود."),
    ("save_prompt",
     "📋 <b>Save your deck</b>\n\nThe game copied your deck code. Paste it here and I'll save it as your default deck.",
     "📋 <b>ذخیرهٔ دک</b>\n\nبازی کد دک شما را کپی کرد. آن را اینجا بفرستید تا ذخیره‌اش کنم و دک پیش‌فرض‌تان شود."),
    ("d_dup_default", "You already have this deck saved as #{n} ({name}) — it's now your default deck.",
     "این دک را قبلاً با شمارهٔ {n} ذخیره کرده‌اید ({name}) — اکنون دک پیش‌فرض شماست."),
    ("ai_text",
     "🤖 <b>Your game against the computer</b>\n\n🃏 Your deck: <b>{name}</b>\n{stats}\n\n"
     "Press <b>Open the game</b> and the match starts straight away. It's just practice: no rating, "
     "no result to report — the computer plays a random deck.",
     "🤖 <b>بازی شما با کامپیوتر</b>\n\n🃏 دک شما: <b>{name}</b>\n{stats}\n\n"
     "دکمهٔ <b>باز کردن بازی</b> را بزنید و بازی بلافاصله شروع می‌شود. این فقط تمرین است: بدون امتیاز و "
     "بدون گزارش نتیجه — کامپیوتر با یک دک تصادفی بازی می‌کند."),
    ("btn_open_game", "▶ Open the game", "▶ باز کردن بازی"),
    ("friend_pick",
     "⚔️ <b>Who do you want to challenge?</b>\n\nPick someone you've played with, or send me their @username.",
     "⚔️ <b>چه کسی را می‌خواهید به چالش بکشید؟</b>\n\nیکی از کسانی را که با او بازی کرده‌اید انتخاب کنید، یا نام کاربری‌اش (@username) را برایم بفرستید."),
    ("invite_text",
     "🃏 <b>Up for a few rounds of Gwent?</b>\n\n{host} challenges you to a game of Gwent. The cards are shuffled, "
     "the coin is in the air, and the tavern table is waiting.\n\n"
     "Tap <b>Accept</b> below — if you've never played, I'll give you a starter deck and your game link right away.",
     "🃏 <b>چند دست گوئنت بازی می‌کنی؟</b>\n\n{host} شما را به یک بازی گوئنت دعوت کرده است. کارت‌ها بر زده شده‌اند، "
     "سکه در هواست و میز میخانه منتظر است.\n\n"
     "دکمهٔ <b>قبول</b> را بزنید — اگر تا حالا بازی نکرده‌اید، یک دک آغازین و لینک بازی‌تان را بلافاصله می‌دهم."),
    ("invite_sent", "✅ Invite sent to {friend}. I'll let you know when they accept.", "✅ دعوت برای {friend} فرستاده شد. وقتی قبول کرد خبرتان می‌کنم."),
    ("invite_cant_dm",
     "I can't message {friend} yet — they haven't started a chat with me. Send them this link instead:\n{url}\n\n"
     "Once they tap it, your challenge is waiting for them.",
     "هنوز نمی‌توانم به {friend} پیام بدهم — او هنوز با من چت نکرده است. این لینک را برایش بفرستید:\n{url}\n\n"
     "به محض اینکه روی آن بزند، چالش شما منتظرش است."),
    ("invite_share",
     "I don't know @{username} yet. Send them this link:\n{url}\n\n"
     "Once they tap it, they'll accept your challenge and get their game link.",
     "هنوز @{username} را نمی‌شناسم. این لینک را برایش بفرستید:\n{url}\n\n"
     "به محض اینکه روی آن بزند، چالش شما را قبول می‌کند و لینک بازی‌اش را می‌گیرد."),
    ("accepted_dm",
     "⚔️ {guest} accepted your challenge!\n\nTap the button to get your private game link, then open it on the device you will play on. The host opens first.",
     "⚔️ {guest} چالش شما را قبول کرد!\n\nدکمه را بزنید تا لینک خصوصی بازی‌تان را بگیرید و آن را روی دستگاهی که با آن بازی می‌کنید باز کنید. میزبان اول باز می‌کند."),
    ("game_unknown", "I don't know that game. It may have expired.", "این بازی را نمی‌شناسم. شاید منقضی شده باشد."),
    ("not_your_game", "This game belongs to other players.", "این بازی متعلق به بازیکنان دیگری است."),
    ("still_waiting", "Still waiting for someone to accept the challenge in the group.", "هنوز منتظر هستیم کسی چالش را در گروه قبول کند."),
    ("game_over_already", "This game is already finished or cancelled.", "این بازی قبلاً تمام یا لغو شده است."),
    ("expired", "⌛ This challenge expired.", "⌛ مهلت این چالش تمام شد."),
    # ---- private game link
    ("tip_host", "You are the <b>host</b>: open the link first and keep the page open; your opponent joins you there.",
     "شما <b>میزبان</b> هستید: ابتدا لینک را باز کنید و صفحه را باز نگه دارید؛ حریفتان همان‌جا به شما می‌پیوندد."),
    ("tip_guest", "You are the <b>guest</b>: open the link; if the host is not there yet it keeps trying until they are.",
     "شما <b>مهمان</b> هستید: لینک را باز کنید؛ اگر میزبان هنوز نیامده باشد، مرتب تلاش می‌کند تا او بیاید."),
    ("deck_line", "🃏 Your deck: <b>{name}</b>\n{stats}", "🃏 دک شما: <b>{name}</b>\n{stats}"),
    ("no_deck_line",
     "🃏 You have no saved deck, so you pick one in the game's deck builder. (Save decks with <i>Copy deck code</i>.)",
     "🃏 دکی ذخیره نکرده‌اید، پس در بازی از سازندهٔ دک یکی انتخاب می‌کنید. (دک‌ها را با «کپی کد دک» ذخیره کنید.)"),
    ("link_text",
     "🎮 <b>Gwent vs {other}</b>\n{tip}\n\n{deck}\n\nPress <b>Ready</b> in the game when you are set. "
     "When the match is over, press <i>Report result to Telegram</i> on the game page.",
     "🎮 <b>گوئنت در برابر {other}</b>\n{tip}\n\n{deck}\n\nوقتی آماده بودید، در بازی دکمهٔ «آماده» (Ready) را بزنید. "
     "پس از پایان بازی، در صفحهٔ بازی دکمهٔ «گزارش نتیجه به تلگرام» را بزنید."),
    ("btn_open", "▶ Open the game", "▶ باز کردن بازی"),
    ("btn_play_with", "🃏 Play with: {name}", "🃏 بازی با: {name}"),
    ("gd_unavailable", "That is not available any more.", "این گزینه دیگر در دسترس نیست."),
    ("gd_using", "Using {name}", "استفاده از {name}"),
    # ---- results
    ("res_win", "🏆 <b>{name} wins!</b>  ({a} – {b} in rounds)", "🏆 <b>{name} برنده شد!</b>  ({a} – {b} در راندها)"),
    ("res_draw", "🤝 <b>A draw</b> between {host} and {guest}", "🤝 <b>مساوی</b> بین {host} و {guest}"),
    ("res_round", "Round {i}:  {a}  {mark}  {b}", "راند {i}:  {a}  {mark}  {b}"),
    ("res_best", "⭐ Strongest card on the board: <b>{card}</b> ({power})", "⭐ قوی‌ترین کارت روی میز: <b>{card}</b> ({power})"),
    ("res_unconfirmed", "(Reported by one player; the other did not answer.)", "(توسط یک بازیکن گزارش شد؛ دیگری پاسخ نداد.)"),
    ("res_finished", "⚔️ {host} vs {guest} - finished.", "⚔️ {host} در برابر {guest} - تمام شد."),
    ("rating_line", "📈 {h} {hr} ({hd})  ·  {g} {gr} ({gd})", "📈 {h} {hr} ({hd})  ·  {g} {gr} ({gd})"),
    ("bad_report", "That result link is not valid.", "این لینک نتیجه معتبر نیست."),
    ("report_unknown", "I don't know a game with that code.", "بازی‌ای با این کد نمی‌شناسم."),
    ("report_only_players", "Only the two players can report this game.", "فقط دو بازیکن می‌توانند این بازی را گزارش کنند."),
    ("report_done", "This result is already recorded. Thanks!", "این نتیجه قبلاً ثبت شده است. ممنون!"),
    ("report_closed", "This game is no longer open for reports.", "این بازی دیگر برای گزارش باز نیست."),
    ("report_thanks", "Thanks! I asked {other} to confirm.\n\n{summary}", "ممنون! از {other} خواستم تأیید کند.\n\n{summary}"),
    ("report_ask",
     "{reporter} reported the result of your Gwent match:\n\n{summary}\n\nIs that right? (Or open your own result link on the game page.)",
     "{reporter} نتیجهٔ بازی گوئنت شما را گزارش کرد:\n\n{summary}\n\nدرست است؟ (یا لینک نتیجهٔ خودتان را از صفحهٔ بازی باز کنید.)"),
    ("btn_confirm", "✅ Confirm", "✅ تأیید"),
    ("btn_wrong", "❌ That's wrong", "❌ اشتباه است"),
    ("cf_players_only", "Only the players can confirm.", "فقط بازیکنان می‌توانند تأیید کنند."),
    ("cf_already", "Already recorded. Thanks!", "قبلاً ثبت شده است. ممنون!"),
    ("cf_closed", "This game is no longer open.", "این بازی دیگر باز نیست."),
    ("cf_none", "No result to confirm yet.", "هنوز نتیجه‌ای برای تأیید نیست."),
    ("cf_ok", "Confirmed, thanks!", "تأیید شد، ممنون!"),
    ("dp_players_only", "Only the players can answer.", "فقط بازیکنان می‌توانند پاسخ دهند."),
    ("dp_noted", "Noted.", "ثبت شد."),
    ("dispute",
     "⚠️ {host} and {guest} do not agree on the result of their match.\nPlease check it together. Each of you can open the "
     "result link on the game page again; when both reports match, I will record it.",
     "⚠️ {host} و {guest} روی نتیجهٔ بازی‌شان توافق ندارند.\nلطفاً با هم بررسی کنید. هر کدام می‌توانید دوباره لینک نتیجه را "
     "از صفحهٔ بازی باز کنید؛ وقتی هر دو گزارش یکی بود، ثبتش می‌کنم."),
    # ---- account / stats
    ("p_rating", "📈 Rating: <b>{rating}</b>", "📈 امتیاز: <b>{rating}</b>"),
    ("p_nogames", "No recorded games yet.", "هنوز بازی ثبت‌شده‌ای ندارید."),
    ("p_games", "Games: {g}   Wins: {w}   Losses: {l}   Draws: {d}   ({rate}% wins)",
     "بازی: {g}   برد: {w}   باخت: {l}   مساوی: {d}   ({rate}% برد)"),
    ("p_rounds", "Rounds won: {rw}   Rounds lost: {rl}", "راند برده: {rw}   راند باخته: {rl}"),
    ("p_streak_w", "🔥 {n} wins in a row (best {best})", "🔥 {n} برد پیاپی (بهترین: {best})"),
    ("p_streak_l", "{n} losses in a row (best winning streak {best})", "{n} باخت پیاپی (بهترین رشتهٔ برد: {best})"),
    ("p_best", "Best winning streak: {best}", "بهترین رشتهٔ برد: {best}"),
    ("p_faction", "Most played faction: {name}", "پربازی‌ترین جناح: {name}"),
    ("p_since", "Member since: {date}", "عضویت از: {date}"),
    ("p_decks", "🃏 Decks saved: {n}/{max}{playing}", "🃏 دک‌های ذخیره‌شده: {n}/{max}{playing}"),
    ("p_playing", "   Playing with: ⭐ {name}", "   بازی با: ⭐ {name}"),
    ("p_recent", "Recent: {items}", "اخیر: {items}"),
    ("p_unknown", "I don't know that player yet.", "این بازیکن را هنوز نمی‌شناسم."),
    ("h_none", "No recorded games yet. Start one with /gwent in your group!", "هنوز بازی ثبت‌شده‌ای ندارید. در گروهتان با /gwent یکی شروع کنید!"),
    ("h_title", "📜 <b>Your last games</b>", "📜 <b>آخرین بازی‌های شما</b>"),
    ("h_line", "{mark} vs {opp} · {rounds}{delta} · {date}", "{mark} در برابر {opp} · {rounds}{delta} · {date}"),
    ("top_none", "No games recorded yet. Start one with /gwent!", "هنوز بازی‌ای ثبت نشده. با /gwent یکی شروع کنید!"),
    ("top_title", "🏅 <b>Gwent leaderboard</b> (rating)", "🏅 <b>جدول امتیازات گوئنت</b> (امتیاز)"),
    ("top_line", "{i}. {name} - {rating} · {w}W {l}L {d}D", "{i}. {name} - {rating} · {w} برد {l} باخت {d} مساوی"),
    # ---- decks
    ("d_stats", "{faction} · {leader} - {cards} cards ({units} units, {specials} specials, {heroes} heroes), power {power}",
     "{faction} · {leader} - {cards} کارت ({units} واحد، {specials} ویژه، {heroes} قهرمان)، قدرت {power}"),
    ("d_err", "❌ {text}", "❌ {text}"),
    ("d_invalid", "❌ This deck is not valid:\n{items}", "❌ این دک معتبر نیست:\n{items}"),
    ("d_dup", "You already have this deck saved as #{n} ({name}).", "این دک را قبلاً با شمارهٔ {n} ذخیره کرده‌اید ({name})."),
    ("d_max", "You already have {n} saved decks, the maximum. Delete one with /delete 2 (see /decks), then send the code again.",
     "شما از قبل {n} دک ذخیره کرده‌اید که حداکثر است. یکی را با /delete 2 پاک کنید (/decks را ببینید) و دوباره کد را بفرستید."),
    ("d_saved", "✅ Saved as deck #{n}: <b>{name}</b>\n{stats}\n\n{note}",
     "✅ به‌عنوان دک شمارهٔ {n} ذخیره شد: <b>{name}</b>\n{stats}\n\n{note}"),
    ("d_note_active", "It is now your active deck.", "این دک اکنون دک فعال شماست."),
    ("d_note_choose", "Choose it with /decks (or /use {n}) to play with it.", "برای بازی با آن، از /decks (یا /use {n}) انتخابش کنید."),
    ("d_none", "You have no saved decks yet.\n\nBuild a deck in the game, press <i>Copy deck code</i>, and paste the code here.",
     "هنوز دکی ذخیره نکرده‌اید.\n\nدر بازی یک دک بسازید، دکمهٔ «کپی کد دک» (Copy deck code) را بزنید و کد را اینجا بفرستید."),
    ("d_list_title", "🃏 <b>Your decks</b> ({n}/{max})", "🃏 <b>دک‌های شما</b> ({n}/{max})"),
    ("d_list_item", "{i}. {star}<b>{name}</b>\n    {stats}", "{i}. {star}<b>{name}</b>\n    {stats}"),
    ("d_rename_hint", "\nRename: /rename 2 My new name", "\nتغییر نام: /rename 2 نام جدید"),
    ("btn_use", "{i} ▶ Use", "{i} ▶ استفاده"),
    ("btn_view", "👁 View", "👁 مشاهده"),
    ("btn_delete", "🗑 Delete", "🗑 حذف"),
    ("d_detail_head", "{faction} · Leader: {leader}", "{faction} · رهبر: {leader}"),
    ("d_sec_heroes", "Heroes", "قهرمان‌ها"),
    ("d_sec_units", "Units", "واحدها"),
    ("d_sec_special", "Special & weather", "ویژه و آب‌وهوا"),
    ("d_detail_total", "\n{cards} cards · {units} units · {specials} specials · power {power}",
     "\n{cards} کارت · {units} واحد · {specials} ویژه · قدرت {power}"),
    ("d_no_such", "No such deck. See /decks.", "چنین دکی نیست. /decks را ببینید."),
    ("d_use_how", "Use it like this: /use 2   (numbers are in /decks)", "این‌طور استفاده کنید: /use 2   (شماره‌ها در /decks هستند)"),
    ("d_using", "⭐ Now playing with <b>{name}</b>.", "⭐ اکنون با <b>{name}</b> بازی می‌کنید."),
    ("d_rename_how", "Use it like this: /rename 2 My new name", "این‌طور استفاده کنید: /rename 2 نام جدید"),
    ("d_renamed", "Renamed to <b>{name}</b>.", "نام دک به <b>{name}</b> تغییر کرد."),
    ("d_delete_how", "Use it like this: /delete 2   (numbers are in /decks)", "این‌طور استفاده کنید: /delete 2   (شماره‌ها در /decks هستند)"),
    ("d_delete_ask", "Delete <b>{name}</b>?", "<b>{name}</b> حذف شود؟"),
    ("btn_yes_delete", "🗑 Yes, delete", "🗑 بله، حذف شود"),
    ("btn_keep", "Keep it", "نگه دار"),
    ("d_gone", "That deck is gone.", "این دک دیگر نیست."),
    ("d_deleted", "Deleted.", "حذف شد."),
    # deck check problems and code errors
    ("er_notcode", "That is not a deck code.", "این یک کد دک نیست."),
    ("er_incomplete", "The deck code is incomplete. Copy all of it again.", "کد دک ناقص است. همهٔ آن را دوباره کپی کنید."),
    ("er_damaged", "The deck code is damaged (a character is missing or wrong). Copy it again.",
     "کد دک خراب است (یک نویسه کم یا اشتباه است). دوباره کپی کنید."),
    ("er_linkbad", "This deck link does not match my card list (it may be damaged or from an older version of the game). "
                   "Open the game and press Save deck to Telegram again.",
     "این لینک دک با فهرست کارت‌های من نمی‌خواند (ممکن است خراب باشد یا از نسخهٔ قدیمی‌تر بازی باشد). "
     "بازی را باز کنید و دوباره «ذخیرهٔ دک در تلگرام» را بزنید."),
    ("pr_unknown_faction", "Unknown faction.", "جناح ناشناخته."),
    ("pr_unknown_leader", "Unknown leader.", "رهبر ناشناخته."),
    ("pr_bad_leader", "{name} cannot lead a {faction} deck.", "{name} نمی‌تواند رهبر دک {faction} باشد."),
    ("pr_no_card", "Card #{n} does not exist.", "کارت شمارهٔ {n} وجود ندارد."),
    ("pr_not_allowed", "{name} cannot be used in a {faction} deck.", "{name} را نمی‌توان در دک {faction} استفاده کرد."),
    ("pr_copies", "{name}: {n} copies, but only {max} are allowed.", "{name}: {n} نسخه، اما فقط {max} نسخه مجاز است."),
    ("pr_min_units", "A deck needs at least 22 unit cards (this one has {n}).", "هر دک دست‌کم ۲۲ کارت واحد لازم دارد (این دک {n} تا دارد)."),
    ("pr_max_special", "A deck can have at most 10 special cards (this one has {n}).",
     "هر دک حداکثر ۱۰ کارت ویژه می‌تواند داشته باشد (این دک {n} تا دارد)."),
]
TEXTS = {"en": {}, "fa": {}}
for _k, _en, _fa in _TEXTS:
    TEXTS["en"][_k] = _en
    TEXTS["fa"][_k] = _fa

# the five main factions have Persian names; other factions and all card names stay as in the game
FACTION_FA = {"realms": "پادشاهی‌های شمال", "nilfgaard": "امپراتوری نیلفگارد", "monsters": "هیولاها",
              "scoiatael": "اسکویاتل", "skellige": "اسکلیگه"}


def tr(lang, key, **kw):
    """Text for `key` in `lang` (English if missing), with {placeholders} filled in."""
    s = TEXTS.get(lang, TEXTS["en"]).get(key) or TEXTS["en"][key]
    return s.format(**kw) if kw else s


# --------------------------------------------------------------------------- config
def load_config(path=None):
    path = path or os.environ.get("GWENT_BOT_CONFIG") or os.path.join(BASE, "config.json")
    with open(path, "r", encoding="utf-8") as fh:
        cfg = json.load(fh)
    cfg.setdefault("api_base", "https://api.telegram.org")
    cfg.setdefault("proxy", "")
    cfg.setdefault("challenge_minutes", 15)       # an unaccepted challenge expires after this long
    cfg.setdefault("auto_confirm_hours", 12)      # one report, no answer from the other player: accept it as unconfirmed
    cfg.setdefault("game_hours", 12)              # an accepted game with no report at all is forgotten after this long
    cfg.setdefault("max_decks", 6)                # saved decks per player
    cfg.setdefault("elo_k", 32)                   # how fast ratings move (higher = faster)
    cfg.setdefault("db_path", os.path.join(BASE, "gwent.db"))
    if not cfg.get("token") or ":" not in cfg["token"]:
        raise SystemExit("config.json: 'token' is missing (get one from @BotFather).")
    if not cfg.get("pages_url"):
        raise SystemExit("config.json: 'pages_url' is missing (the address of your GitHub Pages game).")
    url = cfg["pages_url"].strip()
    if not url.endswith("/") and not url.endswith(".html"):
        url += "/"
    cfg["pages_url"] = url
    return cfg


# --------------------------------------------------------------------------- Telegram Bot API (plain HTTPS)
class TgError(Exception):
    def __init__(self, code, description):
        Exception.__init__(self, "%s %s" % (code, description))
        self.code = code
        self.description = description or ""


def _recv_exact(sock, n):
    data = b""
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk:
            raise OSError("the SOCKS5 proxy closed the connection")
        data += chunk
    return data


def socks5_connect(proxy_host, proxy_port, host, port, timeout):
    """Open a TCP connection to host:port through a SOCKS5 proxy (no password). The proxy looks the name up,
    which also avoids a DNS that has been tampered with."""
    sock = socket.create_connection((proxy_host, proxy_port), timeout)
    try:
        sock.sendall(b"\x05\x01\x00")
        if _recv_exact(sock, 2) != b"\x05\x00":
            raise OSError("the SOCKS5 proxy wants a password, which is not supported")
        name = host.encode("idna")
        sock.sendall(b"\x05\x01\x00\x03" + bytes([len(name)]) + name + struct.pack(">H", port))
        head = _recv_exact(sock, 4)
        if head[1] != 0:
            raise OSError("the SOCKS5 proxy could not connect to %s:%d (code %d)" % (host, port, head[1]))
        if head[3] == 1:
            _recv_exact(sock, 4 + 2)
        elif head[3] == 3:
            _recv_exact(sock, _recv_exact(sock, 1)[0] + 2)
        else:
            _recv_exact(sock, 16 + 2)
        return sock
    except Exception:
        sock.close()
        raise


class _SocksHTTPConnection(http.client.HTTPConnection):
    def __init__(self, *args, **kw):
        self._proxy = kw.pop("socks_proxy")
        http.client.HTTPConnection.__init__(self, *args, **kw)

    def connect(self):
        self.sock = socks5_connect(self._proxy[0], self._proxy[1], self.host, self.port, self.timeout)


class _SocksHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, *args, **kw):
        self._proxy = kw.pop("socks_proxy")
        kw.pop("context", None)
        kw.pop("check_hostname", None)
        http.client.HTTPSConnection.__init__(self, *args, **kw)

    def connect(self):
        raw = socks5_connect(self._proxy[0], self._proxy[1], self.host, self.port, self.timeout)
        self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=self.host)


class _SocksHandler(urllib.request.HTTPHandler, urllib.request.HTTPSHandler):
    def __init__(self, proxy):
        urllib.request.HTTPHandler.__init__(self)
        urllib.request.HTTPSHandler.__init__(self)
        self.proxy = proxy

    def http_open(self, req):
        return self.do_open(lambda host, **kw: _SocksHTTPConnection(host, socks_proxy=self.proxy, **kw), req)

    def https_open(self, req):
        return self.do_open(lambda host, **kw: _SocksHTTPSConnection(host, socks_proxy=self.proxy, **kw), req)


def describe_proxy(proxy):
    """Short text for the log about how the bot will reach Telegram."""
    if proxy == "none":
        return "directly (system proxy settings ignored)"
    if proxy:
        return "through the proxy " + proxy
    system = urllib.request.getproxies()
    return ("through the Windows/system proxy " + str(system)) if system else "directly (no proxy configured)"


class Tg:
    """proxy: ""  = use the system's proxy settings (the default);  "none" = go direct, ignore system proxy settings;
              "http://host:port" = an HTTP proxy;  "socks5://host:port" = a SOCKS5 proxy (no password)."""

    def __init__(self, token, api_base="https://api.telegram.org", proxy=""):
        self.base = "%s/bot%s/" % (api_base.rstrip("/"), token)
        proxy = (proxy or "").strip()
        handlers = []
        if proxy.lower() == "none":
            handlers.append(urllib.request.ProxyHandler({}))
        elif proxy.lower().startswith("socks5://") or proxy.lower().startswith("socks5h://"):
            hostport = proxy.split("://", 1)[1].rstrip("/")
            host, _, port = hostport.rpartition(":")
            handlers.append(_SocksHandler((host or "127.0.0.1", int(port or 1080))))
        elif proxy:
            handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        self.opener = urllib.request.build_opener(*handlers)

    def call(self, method, params=None, timeout=40):
        data = json.dumps(params or {}).encode("utf-8")
        req = urllib.request.Request(self.base + method, data=data, headers={"Content-Type": "application/json"})
        try:
            with self.opener.open(req, timeout=timeout) as resp:
                res = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                res = json.loads(e.read().decode("utf-8"))
            except Exception:
                raise TgError(e.code, str(e))
        if not res.get("ok"):
            raise TgError(res.get("error_code"), res.get("description"))
        return res["result"]


# --------------------------------------------------------------------------- storage (SQLite)
class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS games (
                code TEXT PRIMARY KEY, chat_id INTEGER, msg_id INTEGER,
                host_id INTEGER, host_name TEXT, guest_id INTEGER, guest_name TEXT, target_id INTEGER,
                state TEXT, created REAL, updated REAL);
            CREATE TABLE IF NOT EXISTS reports (
                code TEXT, user_id INTEGER, payload TEXT, ts REAL, PRIMARY KEY (code, user_id));
            CREATE TABLE IF NOT EXISTS results (
                code TEXT PRIMARY KEY, chat_id INTEGER, host_id INTEGER, guest_id INTEGER, winner TEXT,
                rounds TEXT, host_faction INTEGER, guest_faction INTEGER, host_leader INTEGER, guest_leader INTEGER,
                best_card INTEGER, best_power INTEGER, unconfirmed INTEGER, ts REAL);
            CREATE TABLE IF NOT EXISTS names (user_id INTEGER PRIMARY KEY, name TEXT);
            CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY, name TEXT, username TEXT, joined REAL,
                rating INTEGER DEFAULT 1000, streak INTEGER DEFAULT 0, best_streak INTEGER DEFAULT 0, active_deck INTEGER);
            CREATE TABLE IF NOT EXISTS decks (
                id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, name TEXT, code TEXT, faction INTEGER, leader INTEGER,
                units INTEGER, specials INTEGER, heroes INTEGER, strength INTEGER, created REAL);
            CREATE TABLE IF NOT EXISTS chats (chat_id INTEGER PRIMARY KEY, lang TEXT);
        """)
        self._migrate("games", {"host_deck_id": "INTEGER", "guest_deck_id": "INTEGER",
                                "host_got_link": "INTEGER", "guest_got_link": "INTEGER", "reminded": "INTEGER"})
        self._migrate("results", {"host_delta": "INTEGER", "guest_delta": "INTEGER", "host_rating": "INTEGER", "guest_rating": "INTEGER"})
        self._migrate("users", {"lang": "TEXT", "starter_chosen": "INTEGER"})
        self.db.commit()

    def _migrate(self, table, columns):
        have = set(r["name"] for r in self.db.execute("PRAGMA table_info(%s)" % table).fetchall())
        for col, typ in columns.items():
            if col not in have:
                self.db.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, col, typ))

    def q(self, sql, args=()):
        return self.db.execute(sql, args).fetchall()

    def one(self, sql, args=()):
        return self.db.execute(sql, args).fetchone()

    def run(self, sql, args=()):
        self.db.execute(sql, args)
        self.db.commit()

    def meta(self, k, default=None):
        r = self.one("SELECT v FROM meta WHERE k=?", (k,))
        return r["v"] if r else default

    def set_meta(self, k, v):
        self.run("INSERT OR REPLACE INTO meta (k, v) VALUES (?, ?)", (k, str(v)))

    def game(self, code):
        return self.one("SELECT * FROM games WHERE code=?", (code,))

    # ---- accounts: every person the bot sees gets one automatically
    def remember_name(self, user_id, name, username=None):
        """Create the account if new, otherwise refresh the name. Returns True if the account was just created."""
        if self.one("SELECT 1 FROM users WHERE user_id=?", (user_id,)):
            self.run("UPDATE users SET name=?, username=COALESCE(?, username) WHERE user_id=?", (name, username, user_id))
            return False
        self.run("INSERT INTO users (user_id, name, username, joined) VALUES (?,?,?,?)", (user_id, name, username, time.time()))
        return True

    def user(self, user_id):
        return self.one("SELECT * FROM users WHERE user_id=?", (user_id,))

    def name(self, user_id):
        r = self.user(user_id)
        return r["name"] if r else str(user_id)

    # ---- languages
    def lang_user(self, user_id):
        r = self.user(user_id)
        return r["lang"] if r and r["lang"] in LANGS else None

    def set_lang_user(self, user_id, lang):
        self.run("UPDATE users SET lang=? WHERE user_id=?", (lang, user_id))

    def lang_chat(self, chat_id):
        r = self.one("SELECT lang FROM chats WHERE chat_id=?", (chat_id,))
        return r["lang"] if r and r["lang"] in LANGS else None

    def set_lang_chat(self, chat_id, lang):
        self.run("INSERT OR REPLACE INTO chats (chat_id, lang) VALUES (?, ?)", (chat_id, lang))

    # ---- decks
    def decks(self, user_id):
        return self.q("SELECT * FROM decks WHERE user_id=? ORDER BY id", (user_id,))

    def deck(self, deck_id):
        return self.one("SELECT * FROM decks WHERE id=?", (deck_id,))

    def add_deck(self, user_id, name, code, deck, stats):
        cur = self.db.execute("INSERT INTO decks (user_id, name, code, faction, leader, units, specials, heroes, strength, created) "
                              "VALUES (?,?,?,?,?,?,?,?,?,?)",
                              (user_id, name, code, deck["faction"], deck["leader"], stats["units"], stats["specials"],
                               stats["heroes"], stats["strength"], time.time()))
        self.db.commit()
        return cur.lastrowid

    def active_deck(self, user_id):
        u = self.user(user_id)
        d = self.deck(u["active_deck"]) if u and u["active_deck"] else None
        if d and d["user_id"] == user_id:
            return d
        ds = self.decks(user_id)
        return ds[0] if ds else None


# --------------------------------------------------------------------------- card / faction names
class Cards:
    def __init__(self, path):
        self.keys, self.cards, self.factions = [], {}, []
        try:
            with open(path, "r", encoding="utf-8") as fh:
                d = json.load(fh)
            self.keys, self.cards, self.factions = d["keys"], d["cards"], d["factions"]
        except Exception as e:
            log.warning("cards_index.json not loaded (%s): names will show as numbers", e)

    def card(self, idx):
        try:
            return self.cards[self.keys[idx]][0]
        except Exception:
            return "card #%s" % idx

    def faction(self, idx, lang="en"):
        try:
            if lang == "fa" and self.factions[idx][0] in FACTION_FA:
                return FACTION_FA[self.factions[idx][0]]
            return self.factions[idx][1]
        except Exception:
            return "?"

    def info(self, idx):
        """[name, deck, strength, row, count, ability] or None"""
        try:
            return self.cards[self.keys[idx]]
        except Exception:
            return None


B36 = "0123456789abcdefghijklmnopqrstuvwxyz"


def code_check(s):
    h = 0
    for ch in s:
        h = (h * 31 + ord(ch)) % 1296
    return B36[h // 36] + B36[h % 36]


def decode_deck(code):
    """GWD1.<faction 1><leader 2>{<card 2><count 1>}*<check 2>  (made by NET.deckToCode in online.js)
    returns ({'faction': i, 'leader': i, 'cards': [(i, n), ...]}, None) or (None, error_key)"""
    code = (code or "").strip()
    if not re.fullmatch(r"GWD1\.[0-9a-z]+", code):
        return None, "er_notcode"
    if len(code) < 5 + 3 + 3 + 2 or (len(code) - 10) % 3:
        return None, "er_incomplete"
    if code_check(code[:-2]) != code[-2:]:
        return None, "er_damaged"
    body = code[5:-2]
    deck = {"faction": int(body[0], 36), "leader": int(body[1:3], 36), "cards": []}
    for i in range(3, len(body), 3):
        deck["cards"].append((int(body[i:i + 2], 36), int(body[i + 2], 36)))
    return deck, None


def encode_deck(deck):
    s = "GWD1." + B36[deck["faction"]] + B36[deck["leader"] // 36] + B36[deck["leader"] % 36]
    for idx, n in deck["cards"]:
        s += B36[idx // 36] + B36[idx % 36] + B36[n]
    return s + code_check(s)


# --- compact deck links:  t.me/<bot>?start=d_<text>  (made by GwentDeckLink.encode in decklink.js)
# A start link holds 64 characters at most, so the deck is packed inside its faction's own card pool:
# faction (4 bits) | leader number (3) | check (12) | one bit per pool card | copies-1 for cards that allow several.
# The text is "1" + the bits as base64url. The check covers the faction, its leaders and the whole pool with
# copy limits, so a link made for an older card list is refused instead of saving the wrong cards.
LINK_B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
LINK_VERSION = "1"
LINK_MAX = 62                                   # 64 minus the "d_" in front


def link_layout(cards, fi):
    """(leaders, pool, check) for faction number fi; the same rules as validate_deck and decklink.js"""
    fkey = cards.factions[fi][0]
    unavailable = set(cards.factions[fi][2] if len(cards.factions[fi]) > 2 else [])
    leaders, pool, h = [], [], fi
    for i, k in enumerate(cards.keys):
        c = cards.cards[k]
        dk, row, maxn = c[1], c[3], c[4]
        if row == "leader":
            if dk == fkey:
                leaders.append(i)
            continue
        if maxn < 1 or k in unavailable:
            continue
        words = dk.split(" ")
        if dk in (fkey, "neutral", "weather", "special") or (words[0] in ("weather", "special") and fkey in words):
            pool.append((i, maxn))
    for i in leaders:
        h = (h * 31 + i) % 4096
    for i, maxn in pool:
        h = (h * 31 + i) % 4096
        h = (h * 31 + maxn) % 4096
    return leaders, pool, h


def _link_width(maxn):
    w = 0
    while (1 << w) < maxn:
        w += 1
    return w


def link_encode(cards, deck):
    """deck = {'faction': i, 'leader': i, 'cards': [(i, n), ...]} -> link text, or None if it cannot be packed"""
    fi = deck["faction"]
    if not 0 <= fi < min(16, len(cards.factions)):
        return None
    leaders, pool, check = link_layout(cards, fi)
    if deck["leader"] not in leaders or leaders.index(deck["leader"]) > 7:
        return None
    want = {}
    for i, n in deck["cards"]:
        if n < 1:
            return None
        want[i] = want.get(i, 0) + n
    if set(want) - set(i for i, _ in pool):
        return None
    bits = []

    def put(value, width):
        bits.extend((value >> b) & 1 for b in range(width - 1, -1, -1))
    put(fi, 4)
    put(leaders.index(deck["leader"]), 3)
    put(check, 12)
    extra = []
    for i, maxn in pool:
        n = want.get(i, 0)
        if n > maxn:
            return None
        put(1 if n else 0, 1)
        if n and maxn > 1:
            extra.append((n - 1, _link_width(maxn)))
    for value, width in extra:
        put(value, width)
    while len(bits) % 6:
        bits.append(0)
    out = LINK_VERSION + "".join(LINK_B64[int("".join(map(str, bits[q:q + 6])), 2)] for q in range(0, len(bits), 6))
    return out if len(out) <= LINK_MAX else None


def link_decode(cards, text):
    """link text -> ({'faction': i, 'leader': i, 'cards': [(i, n), ...]}, None) or (None, 'er_linkbad')"""
    bad = (None, "er_linkbad")
    text = text or ""
    if text[:1] != LINK_VERSION or not 3 <= len(text) <= LINK_MAX or any(ch not in LINK_B64 for ch in text):
        return bad
    bits = []
    for ch in text[1:]:
        bits.extend(int(b) for b in format(LINK_B64.index(ch), "06b"))
    pos = [0]

    def take(width):
        if pos[0] + width > len(bits):
            raise ValueError("short")
        x = 0
        for _ in range(width):
            x = x * 2 + bits[pos[0]]
            pos[0] += 1
        return x
    try:
        fi, li, check = take(4), take(3), take(12)
        if fi >= len(cards.factions):
            return bad
        leaders, pool, real = link_layout(cards, fi)
        if check != real or li >= len(leaders):
            return bad
        chosen = [(i, maxn) for i, maxn in pool if take(1)]
        out = []
        for i, maxn in chosen:
            n = take(_link_width(maxn)) + 1 if maxn > 1 else 1
            if n > maxn:
                return bad
            out.append((i, n))
        if len(bits) - pos[0] >= 6 or any(bits[pos[0]:]):
            return bad
    except ValueError:
        return bad
    return {"faction": fi, "leader": leaders[li], "cards": out}, None


def validate_deck(cards, deck):
    """Same rules as the game's deck builder. Returns (problems, stats); a problem is (text_key, {placeholders})."""
    problems = []
    if deck["faction"] >= len(cards.factions):
        return [("pr_unknown_faction", {})], None
    fkey = cards.factions[deck["faction"]][0]
    unavailable = set(cards.factions[deck["faction"]][2] if len(cards.factions[deck["faction"]]) > 2 else [])
    lead = cards.info(deck["leader"])
    if not lead:
        problems.append(("pr_unknown_leader", {}))
    elif lead[3] != "leader" or lead[1] != fkey:
        problems.append(("pr_bad_leader", {"name": lead[0], "faction": ("faction", deck["faction"])}))
    merged = {}
    for idx, n in deck["cards"]:
        merged[idx] = merged.get(idx, 0) + n
    units = specials = heroes = strength = 0
    for idx, n in sorted(merged.items()):
        c = cards.info(idx)
        if not c:
            problems.append(("pr_no_card", {"n": idx}))
            continue
        name, dk, power, row, maxn, ability = c[0], c[1], c[2], c[3], c[4], (c[5] if len(c) > 5 else "")
        words = dk.split(" ")
        in_pool = dk in (fkey, "neutral", "weather", "special") or (words[0] in ("weather", "special") and fkey in words)
        if row == "leader" or not in_pool or cards.keys[idx] in unavailable:
            problems.append(("pr_not_allowed", {"name": name, "faction": ("faction", deck["faction"])}))
            continue
        if n > maxn:
            problems.append(("pr_copies", {"name": name, "n": n, "max": maxn}))
        if dk.startswith("special") or dk.startswith("weather"):
            specials += n
        else:
            units += n
            strength += power * n
            if "hero" in ability.split(" "):
                heroes += n
    if units < 22:
        problems.append(("pr_min_units", {"n": units}))
    if specials > 10:
        problems.append(("pr_max_special", {"n": specials}))
    return problems, {"units": units, "specials": specials, "heroes": heroes, "strength": strength, "total": units + specials}


# Starter decks: one per classic faction, 25 units + 5 specials each, all passing validate_deck.
# A player with no saved deck is given one automatically when a challenge is accepted, so their
# private game link always carries a deck and a brand-new player is never stuck at a dead end.
STARTER_DECKS = [
    "GWD1.00m1811i11c11711g11j10i10u10g10j10h10k11e11k10v10w11011111511610x10y10r10s11210310010d1021011bm",  # Northern Realms
    "GWD1.11m2612a12q12311q12c12g12h11t12712512o12p12012112212412d12e12f12j12k12m12n11u10310010d10210f1fq",  # Nilfgaardian Empire
    "GWD1.22u3b13n13213p13q13313413513j13y14013g13h13i13l13m14114214413a13613713813913k10310010d10210c1ql",  # Monsters
    "GWD1.3474j14p14e14z15714f14g14r15215015315415514b14c14d14k14l14w14x14y14m14n14i14t10310010d1021011nu",  # Scoia'tael
    "GWD1.45b5x15v16915p16825u16616315i15j15k15n15o15q15r16216a26b25l15y15z16710310010d1021011po",          # Skellige
]


def elo_change(ra, rb, score_a, k):
    """Rating points player A gains (player B loses the same)."""
    expected = 1.0 / (1.0 + 10 ** ((rb - ra) / 400.0))
    return int(round(k * (score_a - expected)))


# --------------------------------------------------------------------------- result link parsing
def parse_report(payload):
    """r_CODE_winner_<rounds>_f<hf><gf>_l<hl><gl>_s<card>-<power>   (see NET.reportLink in online.js)"""
    parts = (payload or "").split("_")
    if len(parts) < 3 or parts[0] != "r" or not re.fullmatch(r"[A-Za-z0-9]{3,10}", parts[1]) or parts[2] not in ("H", "G", "D"):
        return None
    rep = {"code": parts[1].upper(), "winner": parts[2], "rounds": [], "fac": None, "lead": None, "best": None, "raw": payload}
    try:
        for t in parts[3:]:
            m = re.fullmatch(r"(\d+)x(\d+)", t)
            if m:
                rep["rounds"].append((int(m.group(1)), int(m.group(2))))
            elif re.fullmatch(r"f[0-9a-z]{2}", t):
                rep["fac"] = (int(t[1], 36), int(t[2], 36))
            elif re.fullmatch(r"l[0-9a-z]{4}", t):
                rep["lead"] = (int(t[1:3], 36), int(t[3:5], 36))
            elif re.fullmatch(r"s[0-9a-z]{2}-\d+", t):
                rep["best"] = (int(t[1:3], 36), int(t.split("-")[1]))
    except ValueError:
        return None
    if not rep["rounds"]:
        return None
    return rep


def esc(s):
    return html.escape(str(s), quote=False)


def mention(uid, name):
    return '<a href="tg://user?id=%d">%s</a>' % (uid, esc(name))


def user_name(u):
    name = (u.get("first_name") or "").strip()
    if u.get("last_name"):
        name += " " + u["last_name"].strip()
    return name or u.get("username") or str(u["id"])


def command_of(text, bot_username):
    """('gwent', 'args') for a command meant for this bot, ('', '') for anything else."""
    mt = re.match(r"^/(\w+)(?:@(\w+))?(?:\s+(.*))?$", text, re.S)
    if not mt:
        return "", ""
    if mt.group(2) and mt.group(2).lower() != bot_username.lower():
        return "", ""
    return mt.group(1).lower(), (mt.group(3) or "").strip()


# --------------------------------------------------------------------------- the bot
class Bot:
    def __init__(self, cfg, tg=None):
        for key, value in (("api_base", "https://api.telegram.org"), ("proxy", ""), ("challenge_minutes", 15), ("auto_confirm_hours", 12),
                           ("game_hours", 12), ("max_decks", 6), ("elo_k", 32), ("reminder_minutes", 5),
                           ("db_path", os.path.join(BASE, "gwent.db"))):
            cfg.setdefault(key, value)
        self.cfg = cfg
        self.tg = tg or Tg(cfg["token"], cfg["api_base"], cfg["proxy"])
        self.store = Store(cfg["db_path"])
        self.cards = Cards(os.path.join(BASE, "cards_index.json"))
        self.username = cfg.get("username") or ""
        self.pending = {}          # what a person asked before choosing a language: key (user or group id) -> update
        self.pending_invite = {}   # user id -> True while the friend picker waits for a @username
        self.pending_save = {}     # user id -> True while the game asked them to paste a deck code to save as default

    # ---- languages
    def L(self, chat_id):
        """Language of a private chat (the person's) or a group (the group's); English until chosen."""
        lang = self.store.lang_user(chat_id) if chat_id > 0 else self.store.lang_chat(chat_id)
        return lang or "en"

    def tt(self, chat_id, key, **kw):
        return tr(self.L(chat_id), key, **kw)

    def faction_name(self, chat_id, idx):
        return self.cards.faction(idx, self.L(chat_id))

    # ---- small helpers
    def send(self, chat_id, text, markup=None, reply_to=None):
        p = {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
        if markup:
            p["reply_markup"] = markup
        if reply_to:
            p["reply_to_message_id"] = reply_to
            p["allow_sending_without_reply"] = True
        return self.tg.call("sendMessage", p)

    def edit(self, chat_id, msg_id, text, markup=None):
        p = {"chat_id": chat_id, "message_id": msg_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True,
             "reply_markup": markup or {"inline_keyboard": []}}
        try:
            return self.tg.call("editMessageText", p)
        except TgError as e:
            if "not modified" not in e.description:
                log.warning("edit failed: %s", e)

    def answer(self, cb_id, text="", alert=False):
        try:
            self.tg.call("answerCallbackQuery", {"callback_query_id": cb_id, "text": text, "show_alert": alert})
        except TgError as e:
            log.warning("answerCallbackQuery failed: %s", e)

    def game_link(self, code, role, deck_code=None, lang=None):
        url = "%s?game=%s&role=%s&bot=%s" % (self.cfg["pages_url"], code, role, self.username)
        if lang:
            url += "&lang=" + lang
        return url + "&d=" + deck_code if deck_code else url

    def new_code(self):
        while True:
            code = "".join(random.choice(CODE_ALPHABET) for _ in range(5))
            if not self.store.game(code):
                return code

    # ---- main loop
    def explain_network_error(self, e):
        return ("Cannot reach Telegram (%s).\n"
                "   The bot is trying to connect %s.\n"
                "   Usual causes: your VPN is off, or it only works inside the browser (the bot needs a VPN that covers the whole PC, "
                "or the VPN's proxy address in config.json \"proxy\"); or Windows has a proxy setting for a program that is not running "
                "(try \"proxy\": \"none\"). See the README, section 'Cannot reach Telegram'. Retrying..." %
                (e, describe_proxy(self.cfg.get("proxy", ""))))

    def run(self):
        backoff = 3
        while True:                      # the first call also retries instead of stopping the bot
            try:
                me = self.tg.call("getMe")
                break
            except TgError as e:
                if e.code in (401, 404):
                    raise SystemExit("Telegram says the token in config.json is wrong (%s). Copy it again from @BotFather." % e)
                log.warning("Telegram answered with an error: %s", e)
            except Exception as e:
                log.warning(self.explain_network_error(e))
            time.sleep(backoff)
            backoff = min(backoff * 2, 10)
        self.username = me["username"]
        log.info("Bot @%s is running (reaching Telegram %s). Game page: %s", self.username, describe_proxy(self.cfg.get("proxy", "")),
                 self.cfg["pages_url"])
        offset = int(self.store.meta("offset", 0) or 0)
        last_sweep = 0.0
        backoff = 2
        while True:
            try:
                updates = self.tg.call("getUpdates", {"offset": offset, "timeout": 15,
                                                      "allowed_updates": ["message", "callback_query"]}, timeout=25)
                backoff = 2
            except Exception as e:
                log.warning("Cannot reach Telegram (%s). Retrying in %ss. (VPN on? See the README, 'Cannot reach Telegram'.)", e, backoff)
                time.sleep(backoff)
                backoff = min(backoff * 2, 10)
                continue
            for u in updates:
                offset = u["update_id"] + 1
                try:
                    self.handle(u)
                except Exception:
                    log.error("Error while handling an update:\n%s", traceback.format_exc())
            if updates:
                self.store.set_meta("offset", offset)
            if time.time() - last_sweep > 60:
                last_sweep = time.time()
                try:
                    self.sweep()
                except Exception:
                    log.error("Error in sweep:\n%s", traceback.format_exc())

    def handle(self, u):
        if "message" in u:
            m = u["message"]
            user = m.get("from")
            text = (m.get("text") or "").strip()
            if not user or user.get("is_bot") or not text:
                return
            self.store.remember_name(user["id"], user_name(user), user.get("username"))   # every person gets an account
            if self.need_language(u, m["chat"], user, text):
                return
            return self.on_message(m, user, text)
        if "callback_query" in u:
            cb = u["callback_query"]
            user = cb.get("from")
            if not user or user.get("is_bot"):
                return
            self.store.remember_name(user["id"], user_name(user), user.get("username"))
            data = cb.get("data") or ""
            if data.startswith(("lg:", "gl:")):
                return self.cb_language(cb, user, data[:2], data[3:])
            chat = cb["message"]["chat"]
            if chat["type"] == "private" and not self.store.lang_user(user["id"]):
                return self.ask_language(user["id"], u, "lang_prompt", "lg")
            return self.on_callback(cb, user)

    # ---- the language question (first time in a private chat or a group)
    def lang_buttons(self, prefix):
        return {"inline_keyboard": [[{"text": "English", "callback_data": prefix + ":en"},
                                     {"text": "فارسی", "callback_data": prefix + ":fa"}]]}

    def ask_language(self, key, update, text_key, prefix):
        if update is not None:
            self.pending[key] = update
        self.send(key, TEXTS["en"][text_key], self.lang_buttons(prefix))

    def need_language(self, u, chat, user, text):
        """True if the person (or group) has not chosen a language yet: asks, and remembers the request to replay."""
        first = text.split(None, 1)[0]
        if not (first.startswith("/") or first.startswith("GWD1.")):
            return False
        if first.startswith("/"):
            cmd, _ = command_of(text, self.username)
            if not cmd:
                return False                     # not for this bot
        if chat["type"] == "private":
            if self.store.lang_user(user["id"]):
                return False
            cmd, arg = command_of(text, self.username)
            if cmd == "start" and arg.startswith(("g_", "r_")):
                # a game link or a result report must never wait behind the language question:
                # borrow the group's language for this player instead (they can change it with /language)
                code = arg[2:].upper() if arg.startswith("g_") else (parse_report(arg) or {}).get("code")
                g = self.store.game(code) if code else None
                if g and self.store.lang_chat(g["chat_id"]):
                    self.store.set_lang_user(user["id"], self.store.lang_chat(g["chat_id"]))
                return False
            self.ask_language(user["id"], u, "lang_prompt", "lg")
            return True
        if first.startswith("GWD1."):
            return False
        cmd, _ = command_of(text, self.username)
        if cmd in ("language", "lang") or self.store.lang_chat(chat["id"]):
            return False
        self.ask_language(chat["id"], u, "lang_prompt_group", "gl")
        return True

    def is_admin(self, chat_id, user_id):
        try:
            st = self.tg.call("getChatMember", {"chat_id": chat_id, "user_id": user_id})["status"]
            return st in ("creator", "administrator")
        except Exception:
            return True                          # cannot check: do not block the group

    def cb_language(self, cb, user, kind, lang):
        if lang not in LANGS:
            return self.answer(cb["id"])
        chat_id, mid = cb["message"]["chat"]["id"], cb["message"]["message_id"]
        if kind == "lg":
            self.store.set_lang_user(user["id"], lang)
            key = user["id"]
            self.answer(cb["id"])
            self.edit(chat_id, mid, tr(lang, "lang_changed"))
        else:
            if not self.is_admin(chat_id, user["id"]):
                return self.answer(cb["id"], TEXTS["en"]["lang_admin_only"] + "\n" + TEXTS["fa"]["lang_admin_only"], True)   # the group has no language yet
            self.store.set_lang_chat(chat_id, lang)
            key = chat_id
            self.answer(cb["id"])
            self.edit(chat_id, mid, tr(lang, "lang_group_changed"))
        pending = self.pending.pop(key, None)
        if pending:
            self.handle(pending)                 # now do what they had asked for

    # ---- messages
    def on_message(self, m, user, text):
        chat_id = m["chat"]["id"]
        private = m["chat"]["type"] == "private"
        if text.split(None, 1)[0].startswith("GWD1."):                                   # a pasted deck code
            if private:
                return self.save_deck(chat_id, user, text)
            return self.send(chat_id, self.tt(chat_id, "code_private", url="https://t.me/%s" % self.username))
        if private and self.pending_invite.pop(user["id"], False) and re.fullmatch(r"@?[A-Za-z0-9_]{5,32}", text.strip()):
            return self.invite_by_username(chat_id, user, text.strip().lstrip("@"))
        if not text.startswith("/"):
            return
        cmd, arg = command_of(text, self.username)
        if not cmd:
            return
        if cmd == "start":
            return self.cmd_start(m, user, arg)
        if cmd == "gwent":
            return self.cmd_gwent(m, user, private)
        if cmd in ("me", "profile", "stats"):
            return self.cmd_me(m, user, private)
        if cmd == "top":
            return self.cmd_top(m, private)
        if cmd == "cancel":
            return self.cmd_cancel(m, user)
        if cmd in ("help", "rules"):
            return self.send(chat_id, self.tt(chat_id, "help"))
        if cmd in ("language", "lang"):
            # /lang en or /lang fa switches at once; with no (or an unknown) language it asks, like /language
            lang = arg.strip().lower()
            if lang in LANGS:
                if private:
                    self.store.set_lang_user(user["id"], lang)
                    return self.send(chat_id, tr(lang, "lang_changed"))
                if not self.is_admin(chat_id, user["id"]):
                    return self.send(chat_id, TEXTS["en"]["lang_admin_only"] + "\n" + TEXTS["fa"]["lang_admin_only"])
                self.store.set_lang_chat(chat_id, lang)
                return self.send(chat_id, tr(lang, "lang_group_changed"))
            if private:
                return self.ask_language(user["id"], None, "lang_prompt", "lg")
            return self.ask_language(chat_id, None, "lang_prompt_group", "gl")
        if cmd in ("decks", "deck", "use", "rename", "delete", "history"):
            if not private:
                return self.send(chat_id, self.tt(chat_id, "private_only", url="https://t.me/%s" % self.username))
            return getattr(self, "cmd_" + cmd)(m, user, arg)

    def cmd_start(self, m, user, arg):
        chat = m["chat"]["id"]
        if m["chat"]["type"] != "private":
            return
        if arg.startswith("g_"):
            g = self.store.game(arg[2:].upper())
            if g and g["state"] == "open" and user["id"] != g["host_id"]:
                # a forwarded invite link: tapping it accepts the challenge, then the link is delivered
                self.accept_game(g, user)
            return self.deliver_link(chat, user, arg[2:].upper())
        if arg.startswith("r_"):
            return self.handle_report(chat, user, arg)
        if arg.startswith("d_"):
            # the game's "Save deck to Telegram" put the whole deck in the link: save it as the default, no paste needed
            return self.save_link_deck(chat, user, arg[2:])
        if arg == "save":
            # the game opened the bot after "Save deck to Telegram": the player pastes the copied code next
            self.pending_save[user["id"]] = True
            return self.send(chat, self.tt(chat, "save_prompt"))
        if arg == "play":
            # the game sent the player back to pick someone to play online with
            return self.show_friend_picker(chat, user)
        u = self.store.user(user["id"])
        self.send(chat, self.tt(chat, "welcome", name=esc(u["name"]), rating=u["rating"]))
        if self.should_ask_starter(user["id"]):
            self.ask_starter_deck(chat)

    # ---- choosing a default (starter) deck
    def should_ask_starter(self, uid):
        """Ask once: a player who never chose a default deck and has no deck of their own yet.
        (A player who only has the starter deck they were given automatically is still asked,
        so the choice is theirs; a game link never waits behind this question.)"""
        u = self.store.user(uid)
        if not u or u["starter_chosen"]:
            return False
        return all(d["name"].startswith("Starter — ") for d in self.store.decks(uid))

    def ask_starter_deck(self, chat_id):
        rows = []
        for i, code in enumerate(STARTER_DECKS):
            deck, _ = decode_deck(code)
            label = "🃏 " + self.faction_name(chat_id, deck["faction"]) if deck else "🃏 %d" % (i + 1)
            rows.append([{"text": label, "callback_data": "sd:%d" % i}])
        rows.append([{"text": self.tt(chat_id, "btn_starter_skip"), "callback_data": "sd:skip"}])
        self.send(chat_id, self.tt(chat_id, "starter_pick"), {"inline_keyboard": rows})

    def cb_starter(self, cb, user, rest):
        chat_id, mid = cb["message"]["chat"]["id"], cb["message"]["message_id"]
        uid = user["id"]
        if rest == "skip":
            self.store.run("UPDATE users SET starter_chosen=1 WHERE user_id=?", (uid,))
            self.answer(cb["id"])
            return self.edit(chat_id, mid, self.tt(chat_id, "starter_skipped"))
        if not rest.isdigit() or int(rest) >= len(STARTER_DECKS):
            return self.answer(cb["id"])
        code = STARTER_DECKS[int(rest)]
        deck, err = decode_deck(code)
        problems, stats = validate_deck(self.cards, deck) if deck else ([("starter", {})], None)
        if err or problems:
            log.warning("starter deck %s does not validate (%s %s)", code, err, problems)
            return self.answer(cb["id"])
        name = "Starter — %s" % self.cards.faction(deck["faction"])
        old = next((d for d in self.store.decks(uid) if d["name"].startswith("Starter — ")), None)
        if old:      # replace the starter deck they were given automatically, keeping its place
            did = old["id"]
            self.store.run("UPDATE decks SET name=?, code=?, faction=?, leader=?, units=?, specials=?, heroes=?, strength=? WHERE id=?",
                           (name, code, deck["faction"], deck["leader"], stats["units"], stats["specials"],
                            stats["heroes"], stats["strength"], did))
        else:
            did = self.store.add_deck(uid, name, code, deck, stats)
        self.store.run("UPDATE users SET active_deck=?, starter_chosen=1 WHERE user_id=?", (did, uid))
        self.answer(cb["id"])
        self.edit(chat_id, mid, self.tt(chat_id, "starter_chosen", name=esc(name)))

    # ---- challenge in a group
    def cmd_gwent(self, m, user, private):
        chat_id = m["chat"]["id"]
        if private:
            markup = {"inline_keyboard": [[{"text": self.tt(chat_id, "btn_ai"), "callback_data": "pv:ai"}],
                                          [{"text": self.tt(chat_id, "btn_friend"), "callback_data": "pv:friend"}],
                                          [{"text": self.tt(chat_id, "btn_change_deck"), "callback_data": "pv:deck"}]]}
            return self.send(chat_id, self.tt(chat_id, "pv_title"), markup)
        target = None
        rt = m.get("reply_to_message")
        if rt and rt.get("from") and not rt["from"].get("is_bot") and rt["from"]["id"] != user["id"]:
            target = rt["from"]
            self.store.remember_name(target["id"], user_name(target), target.get("username"))
        # a new challenge replaces this player's older unanswered one
        for g in self.store.q("SELECT * FROM games WHERE host_id=? AND chat_id=? AND state='open'", (user["id"], chat_id)):
            self.close_game(g, "cancelled", self.tt(chat_id, "ch_replaced"))
        code = self.new_code()
        name = user_name(user)
        if target:
            text = self.tt(chat_id, "ch_target", host=mention(user["id"], name), target=mention(target["id"], user_name(target)))
        else:
            text = self.tt(chat_id, "ch_open", host=mention(user["id"], name))
        markup = {"inline_keyboard": [[{"text": self.tt(chat_id, "btn_accept"), "callback_data": "acc:" + code},
                                       {"text": self.tt(chat_id, "btn_cancel"), "callback_data": "can:" + code}]]}
        sent = self.send(chat_id, text, markup, reply_to=m.get("message_id"))
        now = time.time()
        self.store.run("INSERT INTO games (code, chat_id, msg_id, host_id, host_name, target_id, state, created, updated) "
                       "VALUES (?,?,?,?,?,?,?,?,?)",
                       (code, chat_id, sent["message_id"], user["id"], name, target["id"] if target else None, "open", now, now))

    def close_game(self, g, state, text=None):
        self.store.run("UPDATE games SET state=?, updated=? WHERE code=?", (state, time.time(), g["code"]))
        if text and g["msg_id"]:
            self.edit(g["chat_id"], g["msg_id"], text)

    def cmd_cancel(self, m, user):
        chat_id = m["chat"]["id"]
        rows = self.store.q("SELECT * FROM games WHERE host_id=? AND state IN ('open','accepted') ORDER BY created DESC LIMIT 1",
                            (user["id"],))
        if not rows:
            return self.send(chat_id, self.tt(chat_id, "no_open"))
        g = rows[0]
        self.close_game(g, "cancelled", self.tt(g["chat_id"], "cancelled_by", host=mention(g["host_id"], g["host_name"])))
        self.send(chat_id, self.tt(chat_id, "cancelled"))

    # ---- buttons
    def on_callback(self, cb, user):
        data = cb.get("data") or ""
        kind, _, rest = data.partition(":")
        if kind in ("du", "dv", "dd", "dy", "dn"):
            return self.cb_deck(cb, user, kind, rest)
        if kind == "gd":
            return self.cb_game_deck(cb, user, rest)
        if kind == "pv":
            return self.cb_private_play(cb, user, rest)
        if kind == "sd":
            return self.cb_starter(cb, user, rest)
        code = rest
        g = self.store.game(code)
        here = cb["message"]["chat"]["id"]
        if not g:
            return self.answer(cb["id"], self.tt(here, "game_gone"), True)
        if kind == "acc":
            return self.cb_accept(cb, user, g)
        if kind == "can":
            if user["id"] != g["host_id"]:
                return self.answer(cb["id"], self.tt(here, "only_host_cancel"), True)
            if g["state"] not in ("open", "accepted"):
                return self.answer(cb["id"], self.tt(here, "already_done"))
            self.close_game(g, "cancelled", self.tt(g["chat_id"], "cancelled_by", host=mention(g["host_id"], g["host_name"])))
            return self.answer(cb["id"], self.tt(here, "cancelled"))
        if kind == "cf":
            return self.cb_confirm(cb, user, g)
        if kind == "dp":
            return self.cb_dispute(cb, user, g)
        self.answer(cb["id"])

    def accept_game(self, g, user):
        """Accept a challenge (from the Accept button or by tapping a forwarded invite link).
        Returns (True, given_lines) or (False, error_key)."""
        here = g["chat_id"]
        if g["state"] != "open":
            return False, "not_open"
        if user["id"] == g["host_id"]:
            return False, "own_challenge"
        if g["target_id"] and user["id"] != g["target_id"]:
            return False, "someone_else"
        name = user_name(user)
        self.store.run("UPDATE games SET guest_id=?, guest_name=?, state='accepted', updated=? WHERE code=?",
                       (user["id"], name, time.time(), g["code"]))
        # a player with no deck (brand new, or never saved one) is given a starter deck now,
        # so their private game link always carries a deck and nobody hits a dead end
        given = []
        for uid, uname in ((g["host_id"], g["host_name"]), (user["id"], name)):
            deck, was_given = self.ensure_starter_deck(uid)
            if was_given and deck:
                given.append(self.tt(here, "starter_given", name=mention(uid, uname),
                                     faction=esc(self.faction_name(here, deck["faction"]))))
        # a challenge sent straight to a friend's DM: the host is in their own chat, so tell them
        if here > 0 and here != g["host_id"]:
            markup = {"inline_keyboard": [[{"text": self.tt(g["host_id"], "btn_get_link"),
                                            "url": "https://t.me/%s?start=g_%s" % (self.username, g["code"])}]]}
            self.send(g["host_id"], self.tt(g["host_id"], "accepted_dm", guest=mention(user["id"], name)), markup)
        return True, given

    def cb_accept(self, cb, user, g):
        here = g["chat_id"]
        ok, result = self.accept_game(g, user)
        if not ok:
            return self.answer(cb["id"], self.tt(here, result), True)
        text = self.tt(here, "accepted_text", host=mention(g["host_id"], g["host_name"]), guest=mention(user["id"], user_name(user)))
        if result:
            text += "\n\n" + "\n".join(result)
        markup = {"inline_keyboard": [[{"text": self.tt(here, "btn_get_link"), "url": "https://t.me/%s?start=g_%s" % (self.username, g["code"])}],
                                      [{"text": self.tt(here, "btn_cancel_game"), "callback_data": "can:" + g["code"]}]]}
        self.answer(cb["id"], self.tt(here, "accepted_ans"))   # answer first: the button stops spinning at once
        if g["msg_id"]:
            self.edit(g["chat_id"], g["msg_id"], text, markup)

    def show_friend_picker(self, chat_id, user):
        """Who to challenge: recent opponents as buttons, or a @username (used by /gwent and by /start play)."""
        rows = self.store.q(
            "SELECT DISTINCT CASE WHEN host_id=? THEN guest_id ELSE host_id END AS other FROM games "
            "WHERE (host_id=? OR guest_id=?) AND guest_id IS NOT NULL AND state IN ('accepted','confirmed') "
            "ORDER BY created DESC LIMIT 5", (user["id"], user["id"], user["id"]))
        kb = [[{"text": self.store.name(r["other"]), "callback_data": "pv:fo:%d" % r["other"]}] for r in rows if r["other"]]
        markup = {"inline_keyboard": kb} if kb else None
        self.pending_invite[user["id"]] = True
        return self.send(chat_id, self.tt(chat_id, "friend_pick"), markup)

    def editor_link(self, uid):
        """The web deck editor, with the player's current deck loaded (or empty for a brand-new deck)."""
        d = self.store.active_deck(uid)
        if d:
            return "%s?d=%s&edit=1&lang=%s&bot=%s" % (self.cfg["pages_url"], d["code"], self.L(uid), self.username)
        return "%s?edit=1&lang=%s&bot=%s" % (self.cfg["pages_url"], self.L(uid), self.username)

    def change_deck_view(self, uid):
        self.ensure_starter_deck(uid)   # a player with no deck gets a starter first, so there is something to edit
        text, markup = self.decks_view(uid)
        return self.tt(uid, "change_title") + "\n\n" + text, markup

    # ---- private /gwent: computer or a friend
    def cb_private_play(self, cb, user, rest):
        chat_id = cb["message"]["chat"]["id"]
        if rest == "ai":
            deck, _ = self.ensure_starter_deck(user["id"])
            if not deck:
                return self.answer(cb["id"], self.tt(chat_id, "no_deck_line"), True)
            url = ("%s?ai=1&d=%s&lang=%s&bot=%s" % (self.cfg["pages_url"], deck["code"], self.L(chat_id), self.username))
            markup = {"inline_keyboard": [[{"text": self.tt(chat_id, "btn_open_game"), "url": url}]]}
            self.answer(cb["id"])
            return self.send(chat_id, self.tt(chat_id, "ai_text", name=esc(deck["name"]),
                                              stats=esc(self.deck_stats_line(deck, chat_id))), markup)
        if rest == "friend":
            self.answer(cb["id"])
            return self.show_friend_picker(chat_id, user)
        if rest == "deck":
            self.answer(cb["id"])
            text, markup = self.change_deck_view(user["id"])
            return self.send(chat_id, text, markup)
        if rest.startswith("fo:"):
            try:
                fid = int(rest[3:])
            except ValueError:
                return self.answer(cb["id"], self.tt(chat_id, "game_gone"), True)
            return self.invite_friend(chat_id, user, fid)
        self.answer(cb["id"])

    def new_dm_game(self, host, guest_id, guest_name):
        """An open targeted challenge whose invite lives in the guest's DM (chat_id = guest's chat)."""
        for g in self.store.q("SELECT * FROM games WHERE host_id=? AND state='open'", (host["id"],)):
            self.close_game(g, "cancelled", None)
        code = self.new_code()
        now = time.time()
        self.store.run("INSERT INTO games (code, chat_id, host_id, host_name, target_id, state, created, updated) "
                       "VALUES (?,?,?,?,?,?,?,?)",
                       (code, guest_id, host["id"], user_name(host), guest_id, "open", now, now))
        return code

    def invite_friend(self, chat_id, user, fid):
        """Send a Witcher-flavoured challenge straight into a friend's DM. If they never started the
        bot, Telegram refuses the DM: fall back to a shareable invite link."""
        code = self.new_dm_game(user, fid, self.store.name(fid))
        text = self.tt(fid, "invite_text", host=mention(user["id"], user_name(user)))
        markup = {"inline_keyboard": [[{"text": self.tt(fid, "btn_accept"), "callback_data": "acc:" + code},
                                       {"text": self.tt(fid, "btn_cancel"), "callback_data": "can:" + code}]]}
        try:
            sent = self.send(fid, text, markup)
        except TgError:
            sent = None
        if sent:
            self.store.run("UPDATE games SET msg_id=? WHERE code=?", (sent["message_id"], code))
            return self.send(chat_id, self.tt(chat_id, "invite_sent", friend=mention(fid, self.store.name(fid))))
        url = "https://t.me/%s?start=g_%s" % (self.username, code)
        return self.send(chat_id, self.tt(chat_id, "invite_cant_dm", friend=mention(fid, self.store.name(fid)), url=url))

    def invite_by_username(self, chat_id, user, username):
        """A @username from the friend picker: if the bot has seen them, DM the invite;
        otherwise hand over a shareable link (tapping it accepts the challenge)."""
        row = self.store.one("SELECT * FROM users WHERE username IS NOT NULL AND LOWER(username)=?", (username.lower(),))
        if row:
            return self.invite_friend(chat_id, user, row["user_id"])
        for g in self.store.q("SELECT * FROM games WHERE host_id=? AND state='open'", (user["id"],)):
            self.close_game(g, "cancelled", None)
        code = self.new_code()
        now = time.time()
        self.store.run("INSERT INTO games (code, chat_id, host_id, host_name, state, created, updated) "
                       "VALUES (?,?,?,?,?,?,?)", (code, chat_id, user["id"], user_name(user), "open", now, now))
        url = "https://t.me/%s?start=g_%s" % (self.username, code)
        return self.send(chat_id, self.tt(chat_id, "invite_share", username=username, url=url))

    def ensure_starter_deck(self, uid):
        """(deck, given): a player with no saved deck is given a starter deck (saved as an ordinary
        deck, set active). A player who already has decks is left alone. The faction rotates by
        user id, so two brand-new players usually do not mirror each other."""
        if self.store.decks(uid):
            return self.store.active_deck(uid), False
        code = STARTER_DECKS[abs(uid) % len(STARTER_DECKS)]
        deck, err = decode_deck(code)
        problems, stats = validate_deck(self.cards, deck) if deck else ([("starter", {})], None)
        if err or problems:
            log.warning("starter deck %s does not validate (%s %s)", code, err, problems)
            return None, False
        name = "Starter — %s" % self.cards.faction(deck["faction"])
        did = self.store.add_deck(uid, name, code, deck, stats)
        self.store.run("UPDATE users SET active_deck=? WHERE user_id=?", (did, uid))
        return self.store.deck(did), True

    # ---- private game links (with the player's deck)
    def chosen_deck(self, g, uid):
        col = "host_deck_id" if uid == g["host_id"] else "guest_deck_id"
        did = g[col]
        d = self.store.deck(did) if did else None
        if d and d["user_id"] == uid:
            return d
        return self.store.active_deck(uid)

    def link_message(self, g, uid):
        role = "host" if uid == g["host_id"] else "guest"
        other = g["guest_name"] if role == "host" else g["host_name"]
        self.ensure_starter_deck(uid)      # the link must always carry a deck, even for a brand-new player
        d = self.chosen_deck(g, uid)
        if d:
            deck_line = self.tt(uid, "deck_line", name=esc(d["name"]), stats=esc(self.deck_stats_line(d, uid)))
        else:
            deck_line = self.tt(uid, "no_deck_line")
        text = self.tt(uid, "link_text", other=esc(other), tip=self.tt(uid, "tip_" + role), deck=deck_line)
        rows = [[{"text": self.tt(uid, "btn_open"), "url": self.game_link(g["code"], role, d["code"] if d else None, self.L(uid))}]]
        for other_deck in self.store.decks(uid):
            if d and other_deck["id"] == d["id"]:
                continue
            rows.append([{"text": self.tt(uid, "btn_play_with", name=other_deck["name"][:30]),
                          "callback_data": "gd:%s:%d" % (g["code"], other_deck["id"])}])
        return text, {"inline_keyboard": rows}

    def deliver_link(self, chat, user, code):
        g = self.store.game(code)
        if not g:
            return self.send(chat, self.tt(chat, "game_unknown"))
        if user["id"] not in (g["host_id"], g["guest_id"]):
            return self.send(chat, self.tt(chat, "not_your_game"))
        if g["state"] == "open":
            return self.send(chat, self.tt(chat, "still_waiting"))
        if g["state"] != "accepted":
            return self.send(chat, self.tt(chat, "game_over_already"))
        col = "host_got_link" if user["id"] == g["host_id"] else "guest_got_link"
        self.store.run("UPDATE games SET %s=1 WHERE code=?" % col, (code,))
        text, markup = self.link_message(g, user["id"])
        self.send(chat, text, markup)

    def cb_game_deck(self, cb, user, rest):
        code, _, did = rest.partition(":")
        g = self.store.game(code)
        d = self.store.deck(int(did)) if did.isdigit() else None
        if not g or not d or d["user_id"] != user["id"] or user["id"] not in (g["host_id"], g["guest_id"]) or g["state"] != "accepted":
            return self.answer(cb["id"], self.tt(user["id"], "gd_unavailable"), True)
        col = "host_deck_id" if user["id"] == g["host_id"] else "guest_deck_id"
        self.store.run("UPDATE games SET %s=?, updated=? WHERE code=?" % col, (d["id"], time.time(), code))
        text, markup = self.link_message(self.store.game(code), user["id"])
        self.answer(cb["id"], self.tt(user["id"], "gd_using", name=d["name"]))   # answer first: the button stops spinning at once
        self.edit(cb["message"]["chat"]["id"], cb["message"]["message_id"], text, markup)

    # ---- results
    def describe(self, g, rep, chat_id):
        """HTML lines describing a reported result, in the language of `chat_id`."""
        t = lambda key, **kw: self.tt(chat_id, key, **kw)
        host, guest = mention(g["host_id"], g["host_name"]), mention(g["guest_id"], g["guest_name"])
        hw = sum(1 for a, b in rep["rounds"] if a > b)
        gw = sum(1 for a, b in rep["rounds"] if b > a)
        lines = []
        if rep["winner"] == "H":
            lines.append(t("res_win", name=host, a=hw, b=gw))
        elif rep["winner"] == "G":
            lines.append(t("res_win", name=guest, a=gw, b=hw))
        else:
            lines.append(t("res_draw", host=host, guest=guest))

        def side(who, i):
            bits = []
            if rep["fac"]:
                bits.append(esc(self.faction_name(chat_id, rep["fac"][i])))
            if rep["lead"]:
                bits.append(esc(self.cards.card(rep["lead"][i])))
            return "%s (%s)" % (who, " · ".join(bits)) if bits else who
        if rep["fac"] or rep["lead"]:
            lines.append("%s  vs  %s" % (side(host, 0), side(guest, 1)) if self.L(chat_id) == "en"
                         else "%s  ⚔  %s" % (side(host, 0), side(guest, 1)))
        for i, (a, b) in enumerate(rep["rounds"], 1):
            mark = "◀" if a > b else ("▶" if b > a else "=")
            lines.append(t("res_round", i=i, a=a, b=b, mark=mark))
        if rep["best"]:
            lines.append(t("res_best", card=esc(self.cards.card(rep["best"][0])), power=rep["best"][1]))
        return "\n".join(lines)

    def handle_report(self, chat, user, payload):
        t = lambda key, **kw: self.tt(chat, key, **kw)
        rep = parse_report(payload)
        if not rep:
            return self.send(chat, t("bad_report"))
        g = self.store.game(rep["code"])
        if not g:
            return self.send(chat, t("report_unknown"))
        if user["id"] not in (g["host_id"], g["guest_id"]):
            return self.send(chat, t("report_only_players"))
        if g["state"] == "confirmed":
            return self.send(chat, t("report_done"))
        if g["state"] not in ("accepted", "disputed"):
            return self.send(chat, t("report_closed"))
        self.store.run("INSERT OR REPLACE INTO reports (code, user_id, payload, ts) VALUES (?,?,?,?)",
                       (g["code"], user["id"], payload, time.time()))
        other_id = g["guest_id"] if user["id"] == g["host_id"] else g["host_id"]
        other_name = g["guest_name"] if user["id"] == g["host_id"] else g["host_name"]
        theirs = self.store.one("SELECT payload FROM reports WHERE code=? AND user_id=?", (g["code"], other_id))
        if theirs:
            if theirs["payload"] == payload:
                return self.finalize(g, rep, unconfirmed=False)
            return self.dispute(g)
        # first report: ask the other player to confirm
        self.send(chat, t("report_thanks", other=esc(other_name), summary=self.describe(g, rep, chat)))
        ask_for = lambda cid: self.tt(cid, "report_ask", reporter=esc(user_name(user)), summary=self.describe(g, rep, cid))
        markup_for = lambda cid: {"inline_keyboard": [[{"text": self.tt(cid, "btn_confirm"), "callback_data": "cf:" + g["code"]},
                                                       {"text": self.tt(cid, "btn_wrong"), "callback_data": "dp:" + g["code"]}]]}
        try:
            self.send(other_id, ask_for(other_id), markup_for(other_id))
        except TgError:
            # they never opened the bot privately: ask in the group instead
            self.send(g["chat_id"], mention(other_id, other_name) + ", " + ask_for(g["chat_id"]), markup_for(g["chat_id"]),
                      reply_to=g["msg_id"])

    def reporter_payload(self, g, confirmer_id):
        opp = g["guest_id"] if confirmer_id == g["host_id"] else g["host_id"]
        r = self.store.one("SELECT payload FROM reports WHERE code=? AND user_id=?", (g["code"], opp))
        return parse_report(r["payload"]) if r else None

    def cb_confirm(self, cb, user, g):
        here = cb["message"]["chat"]["id"]
        if user["id"] not in (g["host_id"], g["guest_id"]):
            return self.answer(cb["id"], self.tt(here, "cf_players_only"), True)
        if g["state"] == "confirmed":
            return self.answer(cb["id"], self.tt(here, "cf_already"))
        if g["state"] not in ("accepted", "disputed"):
            return self.answer(cb["id"], self.tt(here, "cf_closed"), True)
        rep = self.reporter_payload(g, user["id"])
        if not rep:
            return self.answer(cb["id"], self.tt(here, "cf_none"), True)
        self.answer(cb["id"], self.tt(here, "cf_ok"))
        self.finalize(g, rep, unconfirmed=False)

    def cb_dispute(self, cb, user, g):
        here = cb["message"]["chat"]["id"]
        if user["id"] not in (g["host_id"], g["guest_id"]):
            return self.answer(cb["id"], self.tt(here, "dp_players_only"), True)
        if g["state"] not in ("accepted", "disputed"):
            return self.answer(cb["id"], self.tt(here, "cf_closed"), True)
        self.answer(cb["id"], self.tt(here, "dp_noted"))
        self.dispute(g)

    def dispute(self, g):
        self.store.run("UPDATE games SET state='disputed', updated=? WHERE code=?", (time.time(), g["code"]))
        self.send(g["chat_id"], self.tt(g["chat_id"], "dispute", host=mention(g["host_id"], g["host_name"]),
                                        guest=mention(g["guest_id"], g["guest_name"])), reply_to=g["msg_id"])

    def finalize(self, g, rep, unconfirmed):
        if self.store.one("SELECT 1 FROM results WHERE code=?", (g["code"],)):
            return
        cid = g["chat_id"]
        self.store.run("INSERT INTO results (code, chat_id, host_id, guest_id, winner, rounds, host_faction, guest_faction, "
                       "host_leader, guest_leader, best_card, best_power, unconfirmed, ts) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (g["code"], cid, g["host_id"], g["guest_id"], rep["winner"],
                        ",".join("%dx%d" % r for r in rep["rounds"]),
                        rep["fac"][0] if rep["fac"] else None, rep["fac"][1] if rep["fac"] else None,
                        rep["lead"][0] if rep["lead"] else None, rep["lead"][1] if rep["lead"] else None,
                        rep["best"][0] if rep["best"] else None, rep["best"][1] if rep["best"] else None,
                        1 if unconfirmed else 0, time.time()))
        self.store.run("UPDATE games SET state='confirmed', updated=? WHERE code=?", (time.time(), g["code"]))
        text = self.describe(g, rep, cid)
        rating_line = self.apply_ratings(g, rep)
        if rating_line:
            text += "\n" + rating_line
        if unconfirmed:
            text += "\n\n" + self.tt(cid, "res_unconfirmed")
        self.send(cid, text, reply_to=g["msg_id"])
        if g["msg_id"]:
            self.edit(cid, g["msg_id"], self.tt(cid, "res_finished", host=mention(g["host_id"], g["host_name"]),
                                                guest=mention(g["guest_id"], g["guest_name"])))

    # ---- ratings and streaks
    def apply_ratings(self, g, rep):
        hu, gu = self.store.user(g["host_id"]), self.store.user(g["guest_id"])
        if not hu or not gu:
            return ""
        w = rep["winner"]
        score = 1.0 if w == "H" else (0.0 if w == "G" else 0.5)
        dh = elo_change(hu["rating"], gu["rating"], score, self.cfg["elo_k"])
        dg = -dh
        new = {}
        for u, delta, won in ((hu, dh, w == "H"), (gu, dg, w == "G")):
            streak = u["streak"] or 0
            if w == "D":
                streak = 0
            elif won:
                streak = streak + 1 if streak > 0 else 1
            else:
                streak = streak - 1 if streak < 0 else -1
            rating = u["rating"] + delta
            self.store.run("UPDATE users SET rating=?, streak=?, best_streak=MAX(best_streak, ?) WHERE user_id=?",
                           (rating, streak, max(streak, 0), u["user_id"]))
            new[u["user_id"]] = rating
        self.store.run("UPDATE results SET host_delta=?, guest_delta=?, host_rating=?, guest_rating=? WHERE code=?",
                       (dh, dg, new[hu["user_id"]], new[gu["user_id"]], g["code"]))
        return self.tt(g["chat_id"], "rating_line", h=esc(hu["name"]), hr=new[hu["user_id"]], hd="%+d" % dh,
                       g=esc(gu["name"]), gr=new[gu["user_id"]], gd="%+d" % dg)

    # ---- stats / profile
    def stats_for(self, uid, chat_id=None):
        sql = "SELECT * FROM results WHERE (host_id=? OR guest_id=?)"
        args = [uid, uid]
        if chat_id is not None:
            sql += " AND chat_id=?"
            args.append(chat_id)
        w = l = d = rw = rl = 0
        facs = {}
        for r in self.store.q(sql, args):
            host = r["host_id"] == uid
            if r["winner"] == "D":
                d += 1
            elif (r["winner"] == "H") == host:
                w += 1
            else:
                l += 1
            for rd in (r["rounds"] or "").split(","):
                if "x" in rd:
                    a, b = [int(x) for x in rd.split("x")]
                    rw += (a > b) if host else (b > a)
                    rl += (b > a) if host else (a > b)
            f = r["host_faction"] if host else r["guest_faction"]
            if f is not None:
                facs[f] = facs.get(f, 0) + 1
        return {"games": w + l + d, "w": w, "l": l, "d": d, "rw": rw, "rl": rl, "facs": facs}

    def recent(self, uid, limit):
        out = []
        for r in self.store.q("SELECT * FROM results WHERE host_id=? OR guest_id=? ORDER BY ts DESC LIMIT ?", (uid, uid, limit)):
            host = r["host_id"] == uid
            opp = self.store.name(r["guest_id"] if host else r["host_id"])
            mark = "🤝" if r["winner"] == "D" else ("✅" if (r["winner"] == "H") == host else "❌")
            delta = r["host_delta"] if host else r["guest_delta"]
            rounds = []
            for rd in (r["rounds"] or "").split(","):
                if "x" in rd:
                    a, b = [int(x) for x in rd.split("x")]
                    rounds.append((a, b) if host else (b, a))
            won = sum(1 for a, b in rounds if a > b)
            lost = sum(1 for a, b in rounds if b > a)
            out.append((mark, opp, "%d–%d" % (won, lost), delta, r["ts"]))
        return out

    def profile_text(self, uid, chat_id, own_private):
        u = self.store.user(uid)
        if not u:
            return None
        t = lambda key, **kw: self.tt(chat_id, key, **kw)
        s = self.stats_for(uid)
        name = esc(u["name"]) + ("  @" + esc(u["username"]) if u["username"] else "")
        lines = ["👤 <b>%s</b>" % name, t("p_rating", rating=u["rating"])]
        if not s["games"]:
            lines.append(t("p_nogames"))
        else:
            rate = int(round(100.0 * s["w"] / s["games"]))
            lines.append(t("p_games", g=s["games"], w=s["w"], l=s["l"], d=s["d"], rate=rate))
            lines.append(t("p_rounds", rw=s["rw"], rl=s["rl"]))
            st = u["streak"] or 0
            if st > 1:
                lines.append(t("p_streak_w", n=st, best=u["best_streak"] or 0))
            elif st < -1:
                lines.append(t("p_streak_l", n=-st, best=u["best_streak"] or 0))
            elif u["best_streak"]:
                lines.append(t("p_best", best=u["best_streak"]))
            if s["facs"]:
                f = max(s["facs"], key=lambda k: s["facs"][k])
                lines.append(t("p_faction", name=esc(self.faction_name(chat_id, f))))
        lines.append(t("p_since", date=time.strftime("%d %b %Y", time.localtime(u["joined"] or time.time()))))
        if own_private:
            d = self.store.active_deck(uid)
            n = len(self.store.decks(uid))
            lines.append(t("p_decks", n=n, max=self.cfg["max_decks"], playing=t("p_playing", name=esc(d["name"])) if d else ""))
        rec = self.recent(uid, 3)
        if rec:
            lines.append(t("p_recent", items=" · ".join("%s %s %s" % (m, esc(o), r) for m, o, r, dl, ts in rec)))
        return "\n".join(lines)

    def cmd_me(self, m, user, private):
        chat_id = m["chat"]["id"]
        who = user
        rt = m.get("reply_to_message")
        if rt and rt.get("from") and not rt["from"].get("is_bot"):
            who = rt["from"]
            self.store.remember_name(who["id"], user_name(who), who.get("username"))
        text = self.profile_text(who["id"], chat_id, private and who["id"] == user["id"])
        self.send(chat_id, text or self.tt(chat_id, "p_unknown"))

    def cmd_history(self, m, user, arg):
        chat_id = m["chat"]["id"]
        rec = self.recent(user["id"], 10)
        if not rec:
            return self.send(chat_id, self.tt(chat_id, "h_none"))
        lines = [self.tt(chat_id, "h_title")]
        for mark, opp, rounds, delta, ts in rec:
            lines.append(self.tt(chat_id, "h_line", mark=mark, opp=esc(opp), rounds=rounds,
                                 delta=(" · %+d" % delta) if delta is not None else "",
                                 date=time.strftime("%d %b", time.localtime(ts))))
        self.send(chat_id, "\n".join(lines))

    def cmd_top(self, m, private):
        chat_id = m["chat"]["id"]
        sql = "SELECT * FROM results" + ("" if private else " WHERE chat_id=?")
        rows = self.store.q(sql, () if private else (chat_id,))
        table = {}
        for r in rows:
            for uid, host in ((r["host_id"], True), (r["guest_id"], False)):
                t = table.setdefault(uid, [0, 0, 0])
                if r["winner"] == "D":
                    t[2] += 1
                elif (r["winner"] == "H") == host:
                    t[0] += 1
                else:
                    t[1] += 1
        if not table:
            return self.send(chat_id, self.tt(chat_id, "top_none"))
        order = sorted(table.items(), key=lambda kv: (-(self.store.user(kv[0])["rating"]), -kv[1][0], kv[1][1]))[:10]
        lines = [self.tt(chat_id, "top_title")]
        for i, (uid, (w, l, d)) in enumerate(order, 1):
            lines.append(self.tt(chat_id, "top_line", i=i, name=esc(self.store.name(uid)), rating=self.store.user(uid)["rating"],
                                 w=w, l=l, d=d))
        self.send(chat_id, "\n".join(lines))

    # ---- decks
    def deck_stats_line(self, d, chat_id):
        return self.tt(chat_id, "d_stats", faction=self.faction_name(chat_id, d["faction"]), leader=self.cards.card(d["leader"]),
                       cards=d["units"] + d["specials"], units=d["units"], specials=d["specials"], heroes=d["heroes"],
                       power=d["strength"])

    def problem_text(self, chat_id, problem):
        key, kw = problem
        kw = dict(kw)
        if isinstance(kw.get("faction"), tuple):
            kw["faction"] = self.faction_name(chat_id, kw["faction"][1])
        return self.tt(chat_id, key, **{k: esc(v) if isinstance(v, str) else v for k, v in kw.items()})

    def save_deck(self, chat, user, text):
        parts = text.split(None, 1)
        code = parts[0]
        custom = parts[1].strip()[:40] if len(parts) > 1 else ""
        deck, err = decode_deck(code)
        if err:
            return self.send(chat, self.tt(chat, "d_err", text=self.tt(chat, err)))
        problems, stats = validate_deck(self.cards, deck)
        if problems:
            return self.send(chat, self.tt(chat, "d_invalid", items="\n".join("• " + self.problem_text(chat, p) for p in problems[:8])))
        make_default = user["id"] in self.pending_save   # pasted after tapping Save deck in the game
        mine = self.store.decks(user["id"])
        for i, d in enumerate(mine, 1):
            if d["code"] == code:
                if make_default:
                    self.pending_save.pop(user["id"], None)
                    self.store.run("UPDATE users SET active_deck=? WHERE user_id=?", (d["id"], user["id"]))
                    return self.send(chat, self.tt(chat, "d_dup_default", n=i, name=esc(d["name"])))
                return self.send(chat, self.tt(chat, "d_dup", n=i, name=esc(d["name"])))
        if len(mine) >= self.cfg["max_decks"]:
            return self.send(chat, self.tt(chat, "d_max", n=len(mine)))
        name = (custom or "%s - %s" % (self.cards.faction(deck["faction"]), self.cards.card(deck["leader"])))[:40]
        did = self.store.add_deck(user["id"], name, code, deck, stats)
        u = self.store.user(user["id"])
        first = not u["active_deck"] or not self.store.deck(u["active_deck"])
        if first or make_default:
            self.pending_save.pop(user["id"], None)
            self.store.run("UPDATE users SET active_deck=? WHERE user_id=?", (did, user["id"]))
        note = self.tt(chat, "d_note_active") if (first or make_default) else self.tt(chat, "d_note_choose", n=len(mine) + 1)
        self.send(chat, self.tt(chat, "d_saved", n=len(mine) + 1, name=esc(name), stats=esc(self.deck_stats_line(self.store.deck(did), chat)),
                                note=note))

    def save_link_deck(self, chat, user, text):
        """A deck that came in a start link (d_<text>): the same checks and saving as a pasted code, and it becomes the default."""
        deck, err = link_decode(self.cards, text.strip())
        if err:
            return self.send(chat, self.tt(chat, "d_err", text=self.tt(chat, err)))
        if not deck["cards"]:                    # nothing to put in a GWD1 code: say what is wrong with the empty deck
            problems, _ = validate_deck(self.cards, deck)
            return self.send(chat, self.tt(chat, "d_invalid", items="\n".join("• " + self.problem_text(chat, p) for p in problems[:8])))
        self.pending_save[user["id"]] = True
        try:
            self.save_deck(chat, user, encode_deck(deck))
        finally:
            self.pending_save.pop(user["id"], None)

    def decks_view(self, uid):
        ds = self.store.decks(uid)
        new_row = [{"text": self.tt(uid, "btn_new_deck"), "url": self.editor_link(uid)}]
        if not ds:
            return self.tt(uid, "d_none"), {"inline_keyboard": [new_row]}
        active = self.store.active_deck(uid)
        lines = [self.tt(uid, "d_list_title", n=len(ds), max=self.cfg["max_decks"])]
        rows = []
        for i, d in enumerate(ds, 1):
            star = "⭐ " if active and d["id"] == active["id"] else ""
            lines.append(self.tt(uid, "d_list_item", i=i, star=star, name=esc(d["name"]), stats=esc(self.deck_stats_line(d, uid))))
            rows.append([{"text": self.tt(uid, "btn_use", i=i), "callback_data": "du:%d" % d["id"]},
                         {"text": self.tt(uid, "btn_view"), "callback_data": "dv:%d" % d["id"]},
                         {"text": self.tt(uid, "btn_delete"), "callback_data": "dd:%d" % d["id"]}])
        lines.append(self.tt(uid, "d_rename_hint"))
        rows.append(new_row)
        return "\n".join(lines), {"inline_keyboard": rows}

    def deck_detail(self, d, chat_id):
        deck, _ = decode_deck(d["code"])
        lines = ["🃏 <b>%s</b>" % esc(d["name"]),
                 self.tt(chat_id, "d_detail_head", faction=esc(self.faction_name(chat_id, d["faction"])), leader=esc(self.cards.card(d["leader"])))]
        groups = [("d_sec_heroes", []), ("d_sec_units", []), ("d_sec_special", [])]
        for idx, n in deck["cards"]:
            c = self.cards.info(idx)
            if not c:
                continue
            if c[1].startswith("special") or c[1].startswith("weather"):
                groups[2][1].append((c[0], c[2], n))
            elif "hero" in (c[5] if len(c) > 5 else "").split(" "):
                groups[0][1].append((c[0], c[2], n))
            else:
                groups[1][1].append((c[0], c[2], n))
        for key, items in groups:
            if not items:
                continue
            lines.append("\n<b>%s</b> (%d)" % (self.tt(chat_id, key), sum(n for _, _, n in items)))
            for name, power, n in sorted(items, key=lambda x: (-x[1], x[0])):
                lines.append("%s%s%s" % ("%d× " % n if n > 1 else "", esc(name), (" (%d)" % power) if key != "d_sec_special" else ""))
        lines.append(self.tt(chat_id, "d_detail_total", cards=d["units"] + d["specials"], units=d["units"], specials=d["specials"],
                             power=d["strength"]))
        return "\n".join(lines)

    def deck_by_number(self, uid, arg):
        ds = self.store.decks(uid)
        if arg.strip().isdigit() and 1 <= int(arg) <= len(ds):
            return ds[int(arg) - 1]
        return None

    def cmd_decks(self, m, user, arg):
        text, markup = self.decks_view(user["id"])
        self.send(m["chat"]["id"], text, markup)

    def cmd_deck(self, m, user, arg):
        chat = m["chat"]["id"]
        d = self.deck_by_number(user["id"], arg) if arg else self.store.active_deck(user["id"])
        if not d:
            return self.send(chat, self.tt(chat, "d_no_such"))
        self.send(chat, self.deck_detail(d, chat))

    def cmd_use(self, m, user, arg):
        chat = m["chat"]["id"]
        d = self.deck_by_number(user["id"], arg)
        if not d:
            return self.send(chat, self.tt(chat, "d_use_how"))
        self.store.run("UPDATE users SET active_deck=? WHERE user_id=?", (d["id"], user["id"]))
        self.send(chat, self.tt(chat, "d_using", name=esc(d["name"])))

    def cmd_rename(self, m, user, arg):
        chat = m["chat"]["id"]
        num, _, name = arg.partition(" ")
        d = self.deck_by_number(user["id"], num)
        if not d or not name.strip():
            return self.send(chat, self.tt(chat, "d_rename_how"))
        self.store.run("UPDATE decks SET name=? WHERE id=?", (name.strip()[:40], d["id"]))
        self.send(chat, self.tt(chat, "d_renamed", name=esc(name.strip()[:40])))

    def delete_ask(self, chat, d):
        return (self.tt(chat, "d_delete_ask", name=esc(d["name"])),
                {"inline_keyboard": [[{"text": self.tt(chat, "btn_yes_delete"), "callback_data": "dy:%d" % d["id"]},
                                      {"text": self.tt(chat, "btn_keep"), "callback_data": "dn:%d" % d["id"]}]]})

    def cmd_delete(self, m, user, arg):
        chat = m["chat"]["id"]
        d = self.deck_by_number(user["id"], arg)
        if not d:
            return self.send(chat, self.tt(chat, "d_delete_how"))
        text, markup = self.delete_ask(chat, d)
        self.send(chat, text, markup)

    def cb_deck(self, cb, user, kind, rest):
        d = self.store.deck(int(rest)) if rest.isdigit() else None
        if not d or d["user_id"] != user["id"]:
            return self.answer(cb["id"], self.tt(user["id"], "d_gone"), True)
        chat, mid = cb["message"]["chat"]["id"], cb["message"]["message_id"]
        if kind == "dv":
            self.answer(cb["id"])
            return self.send(chat, self.deck_detail(d, chat))
        if kind == "du":
            self.store.run("UPDATE users SET active_deck=? WHERE user_id=?", (d["id"], user["id"]))
            self.answer(cb["id"], self.tt(chat, "gd_using", name=d["name"]))
        elif kind == "dd":
            self.answer(cb["id"])
            text, markup = self.delete_ask(chat, d)
            return self.edit(chat, mid, text, markup)
        elif kind == "dy":
            was_active = (self.store.user(user["id"])["active_deck"] == d["id"])
            self.store.run("DELETE FROM decks WHERE id=?", (d["id"],))
            if was_active:
                self.store.run("UPDATE users SET active_deck=NULL WHERE user_id=?", (user["id"],))
            self.answer(cb["id"], self.tt(chat, "d_deleted"))
        else:
            self.answer(cb["id"])
        text, markup = self.decks_view(user["id"])
        self.edit(chat, mid, text, markup)

    # ---- housekeeping
    def sweep(self):
        now = time.time()
        for g in self.store.q("SELECT * FROM games WHERE state='open' AND created<?", (now - self.cfg["challenge_minutes"] * 60,)):
            self.close_game(g, "expired", self.tt(g["chat_id"], "expired"))
        # an accepted game where a player still has not fetched their private link: remind them once, in the group
        # (DM challenges have no group to remind in; the host was already told on accept)
        for g in self.store.q("SELECT * FROM games WHERE state='accepted' AND chat_id<0 AND updated<? AND COALESCE(reminded, 0)=0",
                              (now - self.cfg.get("reminder_minutes", 5) * 60,)):
            waiting = [(uid, nm) for uid, nm, got in
                       ((g["host_id"], g["host_name"], g["host_got_link"]), (g["guest_id"], g["guest_name"], g["guest_got_link"]))
                       if uid and not got]
            if not waiting:
                continue
            self.store.run("UPDATE games SET reminded=1 WHERE code=?", (g["code"],))
            markup = {"inline_keyboard": [[{"text": self.tt(g["chat_id"], "btn_get_link"),
                                            "url": "https://t.me/%s?start=g_%s" % (self.username, g["code"])}]]}
            try:
                self.send(g["chat_id"], self.tt(g["chat_id"], "link_reminder",
                                                names=", ".join(mention(uid, nm) for uid, nm in waiting)), markup)
            except Exception:
                log.warning("link reminder failed for game %s", g["code"])
        cutoff = now - self.cfg["auto_confirm_hours"] * 3600
        for g in self.store.q("SELECT * FROM games WHERE state='accepted'"):
            reps = self.store.q("SELECT * FROM reports WHERE code=? ORDER BY ts", (g["code"],))
            if len(reps) == 1 and reps[0]["ts"] < cutoff:
                rep = parse_report(reps[0]["payload"])
                if rep:
                    self.finalize(g, rep, unconfirmed=True)
            elif not reps and g["updated"] < now - self.cfg["game_hours"] * 3600:
                self.close_game(g, "expired")


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(os.path.join(BASE, "bot.log"), encoding="utf-8")])
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    path = sys.argv[1] if len(sys.argv) > 1 else None
    Bot(load_config(path)).run()


if __name__ == "__main__":
    main()
