# CHANGES

## 2026-12-12T12:52:00+03:30
Baseline: none (the reference repo, ia2904/gwent-classic-v5.0 at commit of 2026-12-06, has no CHANGES.md)

Summary: Added two-player online play (browser to browser over PeerJS) with a lobby, based on the game's existing Player-vs-Player mode.

Changed files:
- online.js (new): seeded dice, input gate, replay queue, state fingerprint check, result screen, PeerJS lobby
- index.html: two script tags added after gwent.js (peerjs.min.js, online.js)
- gwent.js: touches gameRandom()/randomInt() near the end of the file, coinToss(), the sort at ~line 1776, and the three human-pass call sites (passLoad, touch pass x2), which now call netPass(); no UI or rule changes
- abilities.js: one Math.random() in the rune-payment code replaced by gameRandom()
- factions.js: one Math.random() replaced by gameRandom()
- peerjs.min.js, PEERJS-LICENSE.txt (new): the same PeerJS build used in the connection test

Reason / notes:
- Both browsers run the whole game from a shared seed and the two decks; only human choices are sent. The random functions only use the seed when an online game is active, so vs-computer and hot-seat modes behave as before (checked).
- Host plays Player 1, guest plays Player 2. Known limitation: the guest's board side is at the top while their hand shows at the bottom (the game's own PvP layout).
- Tested with two headless browsers and real clicks: 5 full games to the end screen plus partial games, matching fingerprints every turn; leader activation replicated; lobby handshake tested with a stand-in for PeerJS.
- Not tested: real PeerJS use of this layer, deck re-ordering (Sage), Give up, mobile touch pass, disconnect mid-game, a second rematch.
- Telegram: result link format is t.me/<bot>?start=r_<code>_<H|G|D>_<round scores as AxB>; set the bot name with ?bot=name in the page URL. The bot side is not written yet.
- Double-check on the next build: that both players see the same hand sizes and scores after every move, and that the warning banner never appears.

## 2026-12-12T20:05:47+03:30
Baseline: 2026-12-12T12:52:00+03:30 (online play entry, changes-1212-1252)

Summary: Faster loading on repeat visits (pictures, sounds and fonts are saved in the browser), and the "Play online" button moved next to "Start PvP game".

Changed files:
- sw.js (new): service worker. Pictures, sounds and fonts are saved the first time they are used and served from the device afterwards. html/js/css files are always fetched fresh when online (the saved copy is used only when offline), so updates are never stuck behind an old copy.
- index.html: one script line added right after online.js that registers sw.js (only on http/https, so opening the file directly does nothing)
- online.js: touches the "Play online" button creation near the start of the lobby section (position/styling only) and the lobby Close button styling; no game logic

Reason / notes:
- The game has about 2,850 images (561 MB), so nothing is downloaded in advance: each file is saved when first needed. The first game is as slow as before, later ones should load much faster.
- Tested with the page served locally: after one visit the deck builder with all card art loaded with the network switched off.
- Not tested on GitHub Pages itself or on Windows 7 Chrome. The browser's "clear site data" removes the saved files. If a picture is ever changed in the repo, raise the version number at the top of sw.js (gwent-assets-v1) so browsers fetch the new one.
- Double-check on the next build: first visit loads and plays normally, second visit is noticeably quicker.

## 2026-12-12T23:47:08+03:30
Baseline: 2026-12-12T20:05:47+03:30 (caching + button fix entry, changes-1212-2005)

Summary: Picture quality choice (High / Medium / Low) and a choice of downloading everything now (with a progress bar) or as you play.

Changed files:
- offline.js (new): the "Pictures & sounds" window (quality, download mode, progress bar, pause/resume) plus a small button in the deck builder. Opens by itself on the first visit with Medium + "download everything" pre-selected; closing it without choosing means Medium, as you play.
- sw.js: rewritten around the same caching; now answers each picture request with the original, or the smaller copy from img-med/ or img-low/, depending on the saved choice; switching quality deletes the pictures of the other qualities; also saves index.html and its scripts when it installs, so the second visit works offline; answers carry "no-cache" so a quality change takes effect at once. The old gwent-assets-v1 saved files are dropped automatically.
- index.html: one script tag for offline.js after online.js (touches only the script list at the end of the file)
- tools/make_assets.py (new): builds img-med/, img-low/ and assets-manifest.json from img/. Run it again whenever pictures in img/ change, then upload the new folders.
- assets-manifest.json (new, generated): list of every file the game needs with its size per quality; used for the download and the progress bar.
- img-med/, img-low/ (new, generated): WebP copies of the pictures (about 42 MB and 16 MB). changes.patch lists these as binary files only; they are in this ZIP in full.

Reason / notes:
- Totals including sounds: High 390 MB, Medium 71 MB, Low 44 MB. img/sm_old (216 MB) is not used by the game and is not downloaded; it can be deleted from the repo.
- Sounds and fonts are the same at every quality (about 31 MB). Low looks visibly blurry on large card previews; Medium is close to High at normal size.
- Tested locally (page served on localhost): first-visit window, medium download of 1992 files with the progress bar, playing offline afterwards, switching to low and to high as-you-go. Not tested on GitHub Pages or Windows 7 Chrome.
- Switching quality removes the saved pictures of the previous one, so going back means downloading again. Clearing site data in the browser removes everything saved.
- If a picture in img/ is ever changed, run tools/make_assets.py and raise gwent-assets-v2 to v3 at the top of sw.js.
- Double-check on the next build: after "Download everything" finishes, a reload with the internet off still shows the deck builder with card pictures.

## 2026-12-12T23:59:10+03:30
Baseline: 2026-12-12T23:47:08+03:30 (picture quality and download entry, changes-1212-2347)

Summary: Pinch-zoom now works on phones, including during a game, with a zoom button for fullscreen.

Changed files:
- zoom.js (new): small 🔍 button, top-left corner, shown on touch devices only. Switching zoom mode on leaves fullscreen and stops the game from re-entering it; switching it off returns to fullscreen. The choice is remembered on the device (localStorage key gwent-zoommode). It also wraps the game's openFullscreen() so the game's own fullscreen calls do nothing while zoom mode is on.
- index.html: the viewport line (touches only the <meta name="viewport"> tag near the top): removed maximum-scale=1.0 and user-scalable=no; one script tag for zoom.js added after offline.js
- style.css: one rule appended at the very end, touch-action: manipulation on html and body, so a double tap does not zoom but pinch does

Reason / notes:
- Two things blocked zoom: the viewport tag forbade it, and the game switches to fullscreen when you press Start, and browsers cannot pinch-zoom a page in fullscreen (confirmed in a phone emulation: pinch works before Start and after leaving fullscreen, not during fullscreen). Removing the viewport restriction alone is therefore not enough, hence the button.
- Fullscreen stays the default; zoom mode is opt-in per device. In zoom mode the browser's address bar stays visible and the screen may rotate to portrait, because the landscape lock only works in fullscreen.
- While zoomed in, the button moves with the page; pinch back out to reach it.
- Tested in a phone emulation (not a real Android phone): button absent on desktop, present on touch; pinch gives 2x zoom in the game; taps on cards still work; a double tap does not zoom; the choice survives a reload and the game does not go fullscreen again.
- Double-check on the next build: on the real phone, tap 🔍, press Start and pinch during a match; tap 🔍 again to return to fullscreen.

## 2026-12-13T08:59:49+03:30
Baseline: 2026-12-13T08:51:00+03:30 (combined picture quality + zoom ZIP; its online.js was not included)

Summary: Adds the online.js update that belongs with the caching/quality changes: the "Play online" button is placed next to "Start PvP game" instead of the top-left corner, and the lobby Close button is styled.

Changed files:
- online.js: touches only the "Play online" button creation and the lobby Close button, both near the top of the lobby section (the section after the "Lobby: create / join a game over PeerJS" comment); no game logic

Reason / notes:
- This change was part of the earlier changes-1212-2005 entry; it was missing from the combined ZIP, and the repo this was applied to had not received it.
- Double-check on the next build: after pressing Start, "Play online" appears to the right of "Start PvP game".

## 2026-12-13T14:45:05+03:30
Baseline: 2026-12-13T08:59:49+03:30 (online.js update after the combined picture quality + zoom ZIP)

Summary: Telegram bot (bot/) and the game-page changes it needs: links from the bot connect by themselves, and the result link now carries factions, leaders and the strongest card.

Changed files:
- online.js: (1) lobby section: createGame(fixed) / joinGame(code, patient) and the new block at the very end of the file that reads ?game=CODE&role=host|guest from the page address and connects without typing; the guest keeps retrying until the host is there; (2) NET.result() / NET.reportLink() (in the "end of game" section): the report link is now r_CODE_winner_<rounds>_f<factions>_l<leaders>_s<card>-<power>, at most 64 characters; (3) trackBest() just above the game.startTurn wrapper records the strongest card; (4) NET.begin() removes the intro screen if the game was opened straight from a bot link. Game rules, input gate and replay code are untouched.
- bot/gwentbot.py (new): the bot, standard library only (Python 3.6+): /gwent challenge with Accept button, private game links, result reports with Confirm / dispute, group result post, /stats, /top, /cancel, expiry and auto-confirm.
- bot/cards_index.json (new, generated by tools/export_cards.js): card and faction names for the result messages.
- bot/config.example.json, bot/start_bot.bat, bot/README.md, bot/.gitignore (new): setup and run files; .gitignore keeps config.json (the token), *.db and bot.log out of git.
- bot/tests/ (new): fake Telegram, 23-check bot test, and e2e_server.py for the browser rehearsal.
- tools/export_cards.js (new): rebuilds bot/cards_index.json when cards or factions change.

Reason / notes:
- The bot never runs the game and the page never holds the token: the page opens https://t.me/<bot>?start=<result>, which is the only way to reach a bot without a server. The 64-character limit is why card and faction ids are packed into 1-2 base-36 characters (positions in card_dict / factions; if cards.js or factions.js change, rerun tools/export_cards.js).
- Each player's link comes in a private chat, so only the two players get theirs. Players who never opened the bot privately cannot be messaged: the confirmation question then goes to the group.
- Tested: 23 bot checks against a fake Telegram; a full rehearsal with the real bot logic, two browsers (fake PeerJS), links from the bot, guest opening first, a complete match without desync, identical result links on both sides, result and stats posted. Not tested: real Telegram, real PeerJS, a real phone.
- Known limits: result messages are in English only; a challenge in a group needs the bot's privacy mode set to Disable (see bot/README.md); the bot must run on one PC at a time.
- Double-check on the next build: after the first real match, the group message shows both leaders and a strongest card, and /stats counts the game.

## 2026-12-13T19:53:41+03:30
Baseline: the Telegram bot entry above (changes-1213-1445)

Summary: Player accounts in the bot: rating, record, streaks, history and saved decks; the chosen deck travels in the player's game link. The whole bot folder is included again.

Changed files:
- bot/gwentbot.py: new tables users and decks (migrates an existing gwent.db automatically); accounts created automatically; deck codes pasted in a private chat are decoded and checked with the deck builder's rules (22+ units, max 10 specials, faction pool, leader, copies); /decks, /deck, /use, /rename, /delete, /me (/stats), /history; /top now by rating; Elo ratings and streaks updated when a result is recorded, and shown in the group message; the private game link carries the chosen deck (&d=...) and offers the other decks as buttons. Touches Bot.on_message / on_callback (dispatch), deliver_link / link_message, finalize (rating line) and the old stats/top section; new helpers decode_deck, validate_deck, elo_change.
- bot/cards_index.json: regenerated; cards now also carry max copies and ability, factions carry unavailable specials (needed to check decks).
- bot/README.md, bot/config.example.json: accounts, decks, commands, new settings max_decks and elo_k.
- bot/tests/test_bot.py: 50 checks (was 23) including deck codes, limits, deck-in-link, ratings, streaks, history.
- bot/start_bot.bat, bot/.gitignore, bot/tests/fake_telegram.py, bot/tests/e2e_server.py: unchanged since the previous entry, included so the folder is complete.
- online.js: deck codes (NET.deckToCode / codeToDeck / deckCode, GWD1. format, in the block right after NET.myDeck), a Copy deck code button next to Play online (in the lobby section, just before "connection"), and loading of a deck from a link parameter ?d=... through the game's own deckFromJSON; the page remembers the bot's username so the button can say where to paste. No change to rules, input gate or replay.
- tools/export_cards.js: also exports max copies, ability and unavailable specials.

Reason / notes:
- A deck code is about 100-130 characters, too long for a Telegram deep link (64), so decks reach the bot by pasting the code in the private chat, and reach the game inside the https link the bot sends (the page link can be long).
- Tested: 50 bot checks against a fake Telegram; a full rehearsal with two browsers where the game page made the deck codes, the bot saved them, both links carried the decks, the pages loaded them (Northern Realms vs Monsters), a complete match played without desync, and the result showed both factions, leaders, strongest card and the rating change; /me and /history answered. Not tested: real Telegram, real PeerJS, a real phone.
- Known limits: decks are chosen by the link, so a player could edit their own link (fine among friends); messages are English only; rating is global, not per group.
- Double-check on the next build: paste a real deck code from the game into the bot, start a challenge, and check that the game opens with that deck already loaded.

## 2026-12-16T09:40:42+03:30
Baseline: the player accounts entry above (changes-1213-1953). This ZIP contains the accounts changes and this change together, so it replaces changes-1213-1953.

Summary: Persian (فارسی) added next to English in the bot and in the game page's online part; the bot asks for the language the first time.

Changed files:
- bot/gwentbot.py: every message now comes from a two-language table (TEXTS, English and Persian) and is sent in the language of the chat: a person's own language in private chats, the group's language in groups. New tables/columns: users.lang and chats(lang), added to an existing gwent.db automatically. New first-time flow in handle() / need_language() / cb_language(): a person's first command (or button, or pasted deck code) in a private chat asks "English / فارسی" and, once answered, carries out what they had asked; the first command in a group asks for the group's language (only admins can answer, checked with getChatMember; if the check fails the question is not blocked) and then creates the challenge as requested. /language changes it later. Deck check messages (validate_deck / decode_deck) now return message keys so they can be shown in either language. Game links carry &lang=en|fa. The five main factions have Persian names (FACTION_FA); card names stay in English. Also fixed a message that contained <number> and would have been rejected by Telegram's HTML mode.
- online.js: NET.lang (from ?lang= in the link, remembered on the device in localStorage gwent-lang) and NET.L2(english, persian); all texts of the online part (lobby window, buttons Play online / Copy deck code, toasts, banners, the "choosing cards" screen, the result box and Report result to Telegram) have Persian versions and switch to right-to-left. Game rules, input gate and replay code are untouched.
- bot/tests/test_bot.py: 78 checks (was 50): first-time language question, Persian answers and buttons, deck messages in Persian, admin-only group language, Persian challenge/result/profile/leaderboard, link language, other bots' commands never trigger the question.
- bot/tests/fake_telegram.py: getChatMember; bot/tests/e2e_server.py: pre-chooses English for the rehearsal players.
- bot/README.md: languages section, /language, test count. bot/ files from the previous entry are included unchanged where not listed.

Reason / notes:
- Telegram groups have no per-person language, so a group has one language (its admins choose); people's private chats use their own. The two can differ.
- The game's own screens (cards, notifications, deck builder) have no Persian; offline.js (Pictures & sounds window) and zoom.js are still English only.
- Tested: 78 bot checks; a Persian page check (lobby, buttons, deck-code message, right-to-left, language remembered, English unchanged); two full end-to-end rehearsals with two browsers and a complete match (one earlier rehearsal stalled because my test driver could not resolve one card preview; no desync, not reproduced in two reruns). Not tested: real Telegram, real PeerJS, a real phone.
- Double-check on the next build: send any command to the bot from a new account and answer the language question; then start a challenge in a group and check the Persian message and buttons look right.

## 2026-12-17T22:23:00+03:30
Baseline: the pop-up-before-play fix above (PR #7)

Summary: change deck, end to end — switch between saved decks in the bot, make a new one in the game, save it to the bot as the default, then play with the computer or online.

Changed files:
- bot/gwentbot.py: private /gwent now offers a third choice, Change deck. It lists the player's saved decks with the usual Use / View / Delete buttons, plus a Make a new deck button that opens the game editor with the current deck loaded (?d=…&edit=1). /decks has the same button. Two new /start payloads: save (the game opened the bot after Save deck to Telegram; the bot asks for the pasted code, and saving it makes it the default deck — re-pasting a deck already saved just makes that deck the default) and play (back from the game; the bot shows the friend picker). The friend picker is now one helper used by both /gwent and /start play.
- online.js: a Save deck to Telegram button next to Copy deck code — it copies the deck code, opens the bot with ?start=save, and then shows a "Your deck is ready — what next?" panel with Play with the computer (the game reloads with ?ai=1 and starts the practice match with that deck) and Play online (back to the bot with ?start=play, which opens the friend picker). ?edit=1 (from the bot) shows a hint to edit the deck and then press Save deck to Telegram.
- bot/tests/test_bot.py: 136 checks (was 126): the three-button menu, the change screen and its editor link, saving from the game as the default, re-pasting as the default without duplicating, switching with Use, /decks carrying the new-deck button, /start play opening the friend picker.
- bot/README.md: the deck and match flows rewritten for the new feature.

Reason / notes:
- A web page cannot push a deck code into the bot by itself: a Telegram deep link carries 64 characters at most and a deck code is about 85, and there is no server between the static page and the bot. So Save deck copies the code, opens the bot, and the player pastes it once — the bot then saves it and makes it the default.
- Tested: bot tests 136/136; node --check on online.js. Not tested in a real browser yet: the Save deck button, the after-save panel, and the computer/online choices from it.

## 2026-12-17T22:10:00+03:30
Baseline: the save-once-or-stream build above (PR #3)

Summary: the "Pictures & sounds" question now actually pops up on the start screen, before the player can hit Play.

Changed files:
- offline.js: the window used to be scheduled on the page's load event from inside the load handler itself — by then the event had already fired, so on a real first visit it never opened (a fresh-browser check confirmed: splash screen only, no dialog, no small button visible). It now opens 0.5s after load, directly. The choice is also mandatory on a first visit (and when a save is broken): the Close button is hidden until the player picks "Save once" or "Stream", so the images are decided before they play; once chosen and saved, or once Stream is picked, the window closes by itself. Opening it later from the small button still allows closing without choosing.
- tests/test_offline.js: the first-visit check no longer fires the load event by hand (that was what hid the bug); it waits for the window to open by itself, checks the Close button is hidden and cannot dismiss it, and checks the window closes once the save finishes.

Reason / notes:
- Tested: node --check on offline.js, storage.js, sw.js; tests/test_storage.js and tests/test_offline.js pass. Not tested in a real browser yet: the folder picker, the service worker reading a picked folder, and the one-tap permission renewal.

## 2026-12-17T21:24:00+03:30
Baseline: the private /gwent entry (play with the computer or a friend, PR #2)

Summary: "Pictures & sounds" rebuilt around the player's own choice: save everything once into a folder called Gwent, or stream as you play and keep nothing.

Changed files:
- storage.js (new): shared helpers used by both the page and the service worker, so both agree on where each file lives: High quality uses the original img/...jpg|png, Medium/Low use the smaller img-med/...webp or img-low/...webp copy; sounds, fonts and other files are the same at every quality. Also the download list (one entry per manifest file, with that quality's size and the original path for fallback), the completion marker, and migration of the old localStorage flag.
- offline.js (rewritten): first visit asks once — "Save once on this device" (quality choice, then a folder picker where the browser has one: Chrome/Edge on Windows and Android; the player picks a place and a Gwent folder is made inside it; Safari/Firefox/iOS have no folder picker, so the files go into the browser's own on-device storage instead) or "Stream as you play" (fetches as needed, keeps nothing). A download only counts as done when every file was written and a marker file (.gwent-complete.json: manifest version, quality, file count, total bytes) was written and read back; every visit checks the real files and re-opens the window in repair mode when the save is incomplete or outdated, instead of trusting a flag. Pausing resumes without re-downloading files already saved. A picked folder needs one tap per visit to allow reading it again (browser rule); the small button offers that tap. Players who downloaded under the old flag keep their files (migrated to a saved set in the browser cache).
- sw.js (rewritten): serves saved files from the picked folder, the on-device storage, or the older browser cache; in stream mode it never saves anything. A missing smaller copy falls back to the original picture and saves it under the smaller copy's path, so the next visit finds it there (the old code cached it under the original URL, so it was fetched again every time). Audio requested in pieces is served from the saved file. Code files (html/js/css) are still fetched fresh when online.
- index.html: storage.js loaded before offline.js.
- tests/test_storage.js (new), tests/test_offline.js (new): storage helpers checked in Node (path mapping, manifest totals, marker matching, legacy migration); the real offline.js exercised with stubbed browser APIs — first visit opens the window, Save once downloads all 1,992 files into a Gwent folder and writes the marker, a second visit with the verified save stays shut, Stream saves nothing, and an old download migrates.

Reason / notes:
- This replaces the mechanism reviewed earlier the same day: the old dialog decided from a localStorage flag that never checked the service worker's cache, so it re-asked after browser cleanup or in a different browser (e.g. Telegram's in-app browser), and "done" meant the fetch had succeeded, not that the files were saved. The single source of truth is now the saved files themselves, checked against the manifest.
- Known limits: a real folder picker does not exist in Safari or Firefox, so there the save is in the browser's private on-device storage, not a visible folder; on Chrome/Edge the browser still asks once per visit to allow reading the picked folder; switching quality downloads the new tier's files and leaves the old tier's files in place (they are not deleted yet).
- Tested: node --check on storage.js, offline.js, sw.js; tests/test_storage.js (manifest totals, marker, migration); tests/test_offline.js (first visit, full download + marker, second visit, stream, migration). Not tested: a real browser — the folder picker, the service worker reading a picked folder, and the one-tap permission renewal need checking on a real phone/desktop.
- Double-check on the next build: open the game in Chrome on Android/Windows, choose Save once, pick a folder, confirm a Gwent folder appears with the files; close and reopen the game and confirm no download prompt and no re-download; try the same in Safari/iOS and confirm it saves on-device instead.

## 2026-12-18T00:10:00+03:30
Baseline: the saved-deck flow (Save deck to Telegram copies a GWD1 code and the player pastes it in the bot)

Summary: "Save deck to Telegram" now opens the bot with the whole deck inside the start link, so one tap on Start saves it as the default deck. No clipboard and no paste. The old copy-and-paste way stays as the fallback.

Changed files:
- decklink.js (new): packs a deck into 15-30 characters (a Telegram start link holds 64 at most). The deck is written inside its faction's own card pool: faction (4 bits), leader number (3), a 12-bit check of the faction's card list, one bit per pool card, and copies-1 for cards that allow several. The text is "1" + the bits as base64url. The check makes a link made for a different card list fail instead of saving the wrong cards. Loadable in Node for tests.
- online.js: "Save deck to Telegram" opens https://t.me/<bot>?start=d_<link> (window.open runs straight from the click, so mobile browsers do not block it), copies the long code as a spare, and shows a note saying to tap Start. With no bot name known, or a deck that cannot be packed, it works as before (copy the code, open the bot, paste). The "what next" box now uses the latest saved deck for "Play with the computer" (before, it kept the first one).
- index.html: decklink.js loaded before online.js.
- bot/gwentbot.py: link_layout / link_encode / link_decode (the same rules as decklink.js); /start d_<text> saves the deck through the same checks as a pasted code (faction pool, copy limits, at least 22 units, at most 10 specials) and makes it the default; a damaged or out-of-date link gets a clear message in English and Persian (er_linkbad); a link never leaves the bot waiting for a paste.
- bot/tests/test_decklink.py (new), bot/tests/decklink_fixtures.json (new), tests/test_decklink.js (new): the game page and the bot are checked against each other on 105 decks (every faction: a full pool at maximum copies, one of everything, random decks, a tiny deck, an empty deck), including that both sides pack the same deck to identical text.
- bot/tests/test_bot.py: 11 new checks (a link saves the default deck, a second link replaces the default, the same link is not duplicated, damaged / too-small / empty links are refused with a reason, a link in a group does nothing).
- bot/README.md: new flow, new command row, and the card-list refresh steps.

Reason / notes:
- The longest link any faction can make is 27 characters (limit 62 after the "d_"), so even a full pool of the largest faction fits.
- Tested: node tests/test_decklink.js (1,767 checks), python bot/tests/test_decklink.py (519), python bot/tests/test_bot.py (147, was 136), the existing storage and offline tests; and in headless Chromium the real button was clicked: it opened https://t.me/TestBot?start=d_1AMP-AL7fc8VcA, and without a bot name it fell back to the old way.
- Not tested: a real Telegram client. Please check on phone and desktop that tapping the link opens the bot and saves the deck, both for a player who has never started the bot and for one who already has (Telegram may show a Start button instead of sending it by itself). python bot/tests/test_proxy.py has one failing check in this build environment (it has proxy variables set); it fails the same way on the commit before this change.
- If the card list changes, links made before the change no longer match (the bot says so); run node tools/export_cards.js and node tests/test_decklink.js --write.
