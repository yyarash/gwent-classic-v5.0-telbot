# Gwent Telegram bot / ربات گوئنت

The bot organises matches and keeps each player's account. The game itself runs in the players' browsers (GitHub Pages), directly between them.

## Languages: English and فارسی (Persian)
The first time someone talks to the bot privately, it asks which language to use (English or فارسی) and then answers their original request in that language. The first time the bot is used in a group, it asks for the **group's** language (only group admins can answer); challenges, results and the leaderboard are posted in that language. `/language` changes it later (in a private chat for yourself, in a group for the group). Private game links carry the player's language to the game page, so the online lobby, buttons and result box appear in Persian too (right-to-left).
Card names and the game's own screens stay as in the game (English or Spanish); the five main factions have Persian names in the bot's messages.

## What it does

**Accounts.** Everyone who talks to the bot gets an account automatically: rating (starts at 1000), record, win streaks, recent games and up to 6 saved decks.

**Decks.**
1. In the game, build a deck and press **Copy deck code** (next to *Play online*).
2. Paste the code in your **private chat** with the bot. It checks the deck with the same rules as the deck builder and saves it. (Add a name after the code if you like: `GWD1.… My Siege Deck`.)
3. `/decks` lists your decks and lets you choose the one you play with, view it, or delete it.
4. When a match starts, your chosen deck is inside your private game link and loads into the game by itself.

**Matches.**
1. In a group, someone sends `/gwent` (or replies to a friend's message with `/gwent` to challenge them). The bot posts a challenge with an **Accept** button.
2. When someone accepts, each player taps **Get my game link** and gets a private message with their own link and deck (with buttons to play a different deck this time).
3. They open the links, press Ready and play.
4. At the end each player presses **Report result to Telegram** on the game page. When both reports match, or the other player presses **Confirm**, the bot posts the result in the group (winner, round scores, factions and leaders, strongest card, rating changes) and updates the accounts.

## Commands
| Command | Where | What it does |
|---|---|---|
| `/gwent` | group | challenge the group (reply to someone to challenge them) |
| `/me` (or `/stats`) | anywhere | account: rating, record, streak, favourite faction, recent games (reply to someone to see theirs) |
| `/top` | group | rating leaderboard of the group |
| `/cancel` | anywhere | cancel your open challenge |
| `/language` | anywhere | change your language (private) or the group's language (group, admins) |
| `/decks` | private | your saved decks, choose / view / delete |
| `/deck [n]` | private | the cards in a deck (default: the active one) |
| `/use n`, `/rename n name`, `/delete n` | private | manage decks by number |
| `/history` | private | your last 10 games with rating changes |
| a deck code | private | saves the deck |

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
5. **Run.** Double-click `start_bot.bat`. You should see `Bot @yourbot is running`. Keep the window open and your VPN on. If your VPN is only a browser proxy, put an HTTP proxy address in `"proxy"` (for example `"http://127.0.0.1:8080"`).
6. **Add the bot to your group** and send `/gwent`.

## Settings in config.json
`challenge_minutes` (15): an unaccepted challenge expires. `auto_confirm_hours` (12): one report with no answer is recorded as unconfirmed. `game_hours` (12): an accepted game with no report is forgotten. `max_decks` (6): saved decks per player. `elo_k` (32): how fast ratings move.

## Things to know
- **Never publish `config.json`.** It holds your token. The `.gitignore` in this folder keeps it out of git. If it leaks, send `/revoke` to @BotFather.
- Run **one copy** of the bot only.
- Accounts, decks and games live in `gwent.db` next to the bot. **Back it up** to keep everything. The log is `bot.log`.
- A player must have opened the bot privately once (tapping *Get my game link* does that). Otherwise the bot cannot message them and asks in the group instead.
- A deck is chosen by the link, so a player could change their own link. That is fine among friends, but it is not cheat-proof.
- If you change cards or factions in the game, run `node tools/export_cards.js` in the repo and copy the new `bot/cards_index.json`, so names, deck checks and deck codes stay right.

## Tests
`python tests/test_bot.py` runs the bot against a fake Telegram and checks the whole flow, including the language question and the Persian texts (78 checks). No internet needed.
