# Gwent Telegram bot / ربات گوئنت

The bot organises matches and keeps each player's account. The game itself runs in the players' browsers (GitHub Pages), directly between them.

## Languages: English and فارسی (Persian)
The first time someone talks to the bot privately, it asks which language to use (English or فارسی) and then answers their original request in that language. The first time the bot is used in a group, it asks for the **group's** language (only group admins can answer); challenges, results and the leaderboard are posted in that language. `/language` changes it later (in a private chat for yourself, in a group for the group). Private game links carry the player's language to the game page, so the online lobby, buttons and result box appear in Persian too (right-to-left).
Card names and the game's own screens stay as in the game (English or Spanish); the five main factions have Persian names in the bot's messages.

## What it does

**Accounts.** Everyone who talks to the bot gets an account automatically: rating (starts at 1000), record, win streaks, recent games and up to 6 saved decks. When a new player starts the bot privately, it asks which of the five **starter decks** (Northern Realms, Nilfgaard, Monsters, Scoia'tael, Skellige) they want as their default deck; that deck is then inside every game link the bot sends them. A player who decides later, or who first arrives through a game link, is given a starter deck automatically the moment a challenge is accepted, so a brand-new player can play straight away and change the deck later with `/decks`.

**Decks.**
1. In the game, build a deck and press **Save deck to Telegram** (next to *Play online*). The bot opens with your whole deck already inside the link: tap **Start** and it is saved as your default deck, with nothing to paste. (The link looks like `t.me/<bot>?start=d_1AMP-AL7fc8VcA`: the deck is packed into 15–30 characters inside its faction's card pool, because a Telegram start link holds 64 at most.) If the game does not know the bot's name, or the link does not work, the long code is copied instead: paste it in your **private chat** with the bot (add a name after it if you like: `GWD1.… My Siege Deck`). **Copy deck code** does the same copy without opening the bot.
2. `/decks` lists your decks and lets you choose the one you play with, view it, or delete it — or press **Make a new deck** to edit one in the game. Private `/gwent` also has a **Change deck** choice that does the same.
3. After saving a deck in the game, you are offered **Play with the computer** (the game starts a practice match against the AI with that deck, no rating) or **Play online** (back to the bot, which asks who you want to challenge).
4. When a match starts, your chosen deck is inside your private game link and loads into the game by itself.

**Matches.**
1. In a group, someone sends `/gwent` (or replies to a friend's message with `/gwent` to challenge them). The bot posts a challenge with an **Accept** button. In a private chat, `/gwent` offers three choices instead: **Play with the computer** (the game opens straight into a practice match against the AI with your deck, no rating), **Play with a friend** (pick a recent opponent or send their @username, and the bot sends them an invite in a private message; if they have never talked to the bot, you get a shareable invite link instead, and tapping it accepts the challenge), or **Change deck** (switch between your saved decks, or make a new one in the game).
2. When someone accepts, each player taps **Get my game link** and gets a private message with their own link and deck (with buttons to play a different deck this time). A new player's account and starter deck are created at this moment, and their link is never held up by the language question. If a player still has not fetched their link after a few minutes, the bot reminds them once in the group.
3. They open the links, press Ready and play.
4. At the end each player presses **Report result to Telegram** on the game page. When both reports match, or the other player presses **Confirm**, the bot posts the result in the group (winner, round scores, factions and leaders, strongest card, rating changes) and updates the accounts.

## Commands
| Command | Where | What it does |
|---|---|---|
| `/gwent` | group | challenge the group (reply to someone to challenge them) |
| `/gwent` | private | play with the computer (a practice game against the AI, no rating) or invite a friend by DM |
| `/me` (or `/stats`) | anywhere | account: rating, record, streak, favourite faction, recent games (reply to someone to see theirs) |
| `/top` | group | rating leaderboard of the group |
| `/cancel` | anywhere | cancel your open challenge |
| `/language` or `/lang` | anywhere | change your language (private) or the group's language (group, admins); `/lang en` or `/lang fa` switches at once |
| `/decks` | private | your saved decks, choose / view / delete, or make a new one in the game |
| `/deck [n]` | private | the cards in a deck (default: the active one) |
| `/use n`, `/rename n name`, `/delete n` | private | manage decks by number |
| `/history` | private | your last 10 games with rating changes |
| `/start d_<deck>` | private | saves the deck in the link as your default (this is what **Save deck to Telegram** opens) |
| a deck code | private | saves the deck (pasted after **Save deck to Telegram** in the game, it becomes your default) |

Ratings use Elo: a win against a stronger player gives more points. Both players' points always add up the same.

## Setup (Windows)

1. **Python.** Install Python 3.8 or newer from python.org (tick "Add Python to PATH"). The bot needs no extra packages.
2. **Create the bot.** In Telegram open **@BotFather**, send `/newbot`, choose a name and a username (ending in `bot`). Copy the token.
3. **Let it see commands in groups.** In @BotFather send `/setprivacy`, choose your bot, then **Disable**.
   Optional: `/setcommands` and paste (you can add a Persian version with `/setcommands` after choosing a language in BotFather):
   ```
   gwent - Challenge the group to a game of Gwent
   me - Your account, rating and record
   top - Group leaderboard
   decks - Your saved decks (private chat)
   history - Your last games (private chat)
   cancel - Cancel your open challenge
   language - Change the language / تغییر زبان
   help - How it works
   ```
4. **Settings.** Copy `config.example.json` to `config.json`. Put your token in `"token"` and check `"pages_url"` is your game address.
5. **Run.** Double-click `start_bot.bat`. You should see `Bot @yourbot is running`. Keep the window open and your VPN on. If your VPN is only a browser proxy, put its address in `"proxy"`: see *Cannot reach Telegram* below (for v2rayN: `"socks5://127.0.0.1:10808"`).
6. **Add the bot to your group** and send `/gwent`.

## Settings in config.json
`challenge_minutes` (15): an unaccepted challenge expires. `reminder_minutes` (5): after this long, players who accepted but never fetched their game link are reminded once in the group. `auto_confirm_hours` (12): one report with no answer is recorded as unconfirmed. `game_hours` (12): an accepted game with no report is forgotten. `max_decks` (6): saved decks per player. `elo_k` (32): how fast ratings move.

## Cannot reach Telegram (v2rayN and other VPNs)
The bot is a normal program on your PC, so it needs a connection to Telegram of its own. A VPN that only works inside the browser does not help it. If the window shows `Cannot reach Telegram` (for example `Connection refused`), do one of these:

1. **Give the bot your VPN's local proxy (easiest).** Most VPN programs open a local proxy port. In **v2rayN** it is shown at the bottom left, for example `Local:[mixed:10808]`. Put it in `config.json`:
   ```
   "proxy": "socks5://127.0.0.1:10808"
   ```
   (`"http://127.0.0.1:10808"` works too.) Keep v2rayN running with a server that works (a green delay number). When the bot connects, the line `Bot @yourbot is running (reaching Telegram through the proxy socks5://127.0.0.1:10808)` appears, and in v2rayN's log you will see lines with `api.telegram.org:443`.
2. **Or make the VPN cover the whole PC**: in v2rayN choose *Set system proxy* in the bottom menu (then keep `"proxy": ""`), or switch on *Enable Tun* (needs v2rayN to run as administrator).
3. **If Windows has a proxy setting for a program that is not running**, the bot tries it and is refused. Use `"proxy": "none"` to ignore the Windows setting.

`"proxy"` values: `""` use the Windows settings (default) · `"none"` go direct · `"http://host:port"` an HTTP proxy · `"socks5://host:port"` a SOCKS5 proxy without a password.
If the token is wrong the bot stops and says so; otherwise it keeps retrying by itself, so you can start it before the VPN is ready.

## Things to know
- **Never publish `config.json`.** It holds your token. The `.gitignore` in this folder keeps it out of git. If it leaks, send `/revoke` to @BotFather.
- Run **one copy** of the bot only.
- Accounts, decks and games live in `gwent.db` next to the bot. **Back it up** to keep everything. The log is `bot.log`.
- A player must have opened the bot privately once (tapping *Get my game link* does that). Otherwise the bot cannot message them and asks in the group instead.
- A deck is chosen by the link, so a player could change their own link. That is fine among friends, but it is not cheat-proof.
- If you change cards or factions in the game, run `node tools/export_cards.js` in the repo and copy the new `bot/cards_index.json`, so names, deck checks and deck codes stay right. Then run `node tests/test_decklink.js --write` to refresh `bot/tests/decklink_fixtures.json`. Deck links made before the change stop matching (the bot says so and asks the player to press **Save deck to Telegram** again); the long `GWD1` codes are positional and should be re-made too.

## Tests
`python tests/test_bot.py` runs the bot against a fake Telegram and checks the whole flow, including the language question, the Persian texts and saving decks from links (147 checks). `python tests/test_decklink.py` checks that the bot reads and writes compact deck links exactly like the game page does (519 checks; the game's own test is `node tests/test_decklink.js` in the repo root). `python tests/test_proxy.py` checks the connection code (SOCKS5 proxy, direct mode, recovery when Telegram cannot be reached: 10 checks). No internet needed.
