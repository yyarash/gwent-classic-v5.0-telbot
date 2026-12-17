/* Online play for gwent-classic (two players, browser to browser).
 *
 * How it works ("lockstep"): both browsers run the whole game, in the game's own
 * Player-vs-Player mode, from the same random seed and the same two decks. Only the
 * human choices travel between the browsers (play card 4, pick row 2, pass ...).
 * Each browser applies the other player's choices to its own copy of the game.
 * After every turn the browsers compare a short fingerprint of the game state, and
 * show a warning if the two copies ever disagree.
 *
 * Host plays Player 1 (bottom of the board), guest plays Player 2 (top of the board).
 */
(function () {
    "use strict";

    const NET = window.NET = {
        on: false,
        role: null,          // "host" | "guest"
        code: "",
        seed: 0,
        replaying: false,
        local: null,         // Player controlled by this browser
        remote: null,
        send: null,          // set by the transport
        config: { botUsername: "" },   // Telegram bot username (without @) for result reports
        _rng: 0,
        desync: false,
        log: [],
        orig: {},
        rand() {             // mulberry32: same seed -> same sequence on both browsers
            let t = this._rng = (this._rng + 0x6D2B79F5) | 0;
            t = Math.imul(t ^ (t >>> 15), t | 1);
            t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
            return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
        }
    };

    // language of the online texts: ?lang=fa|en in the link (the bot adds it), else what this device used last, else English
    try {
        const q = new URLSearchParams(location.search).get("lang");
        if (q === "fa" || q === "en") localStorage.setItem("gwent-lang", q);
        NET.lang = localStorage.getItem("gwent-lang") === "fa" ? "fa" : "en";
    } catch (e) { NET.lang = "en"; }
    NET.L2 = (en, fa) => (NET.lang === "fa" ? fa : en);      // pick the English or the Persian text
    const L2 = NET.L2;

    const dbg = (...a) => { NET.log.push(a.join(" ")); if (NET.log.length > 300) NET.log.shift(); };

    // ---------- quiet detection: are animations / awaited actions finished? ----------
    let activeSleeps = 0, lastBusy = Date.now();
    const origSleep = window.sleep;
    window.sleep = function (ms) {
        activeSleeps++;
        return origSleep(ms).then(v => { activeSleeps--; lastBusy = Date.now(); return v; });
    };
    function quiet() { return activeSleeps === 0 && Date.now() - lastBusy > 250; }
    NET.quiet = quiet;

    // ---------- who may act right now ----------
    function actor() {
        if (typeof Carousel !== "undefined" && Carousel.curr && !game.currPlayer &&
            Carousel.curr.container && Carousel.curr.container.player)
            return Carousel.curr.container.player;   // opening redraw: carousel belongs to a hand
        return game.currPlayer;
    }
    function mine() { return !!NET.local && actor() === NET.local; }
    NET.mine = mine;

    // ---------- locating cards and rows identically on both browsers ----------
    function locate(card) {
        for (const p of [player_me, player_op]) {
            for (const k of ["hand", "grave", "deck"]) {
                const i = p[k].cards.indexOf(card);
                if (i >= 0) return { k, p: p.tag, i };
            }
            if (p.leader === card) return { k: "leader", p: p.tag };
        }
        for (let r = 0; r < board.row.length; r++) {
            let i = board.row[r].cards.indexOf(card);
            if (i >= 0) return { k: "row", r, i };
            i = board.row[r].special.cards.indexOf(card);
            if (i >= 0) return { k: "special", r, i };
        }
        const w = weather.cards.indexOf(card);
        if (w >= 0) return { k: "weather", i: w };
        return null;
    }
    function resolve(loc) {
        if (!loc) return null;
        const P = t => (t === "me" ? player_me : player_op);
        switch (loc.k) {
            case "hand": case "grave": case "deck": return P(loc.p)[loc.k].cards[loc.i];
            case "leader": return P(loc.p).leader;
            case "row": return board.row[loc.r].cards[loc.i];
            case "special": return board.row[loc.r].special.cards[loc.i];
            case "weather": return weather.cards[loc.i];
        }
        return null;
    }
    const rowId = r => (r === weather ? "w" : board.row.indexOf(r));
    const rowFrom = id => (id === "w" ? weather : board.row[id]);

    // ---------- hooking human input ----------
    let depth = 0;
    function human() { return NET.on && !NET.replaying && depth === 0 && window.event && window.event.isTrusted; }
    function run(fn) {
        depth++;
        lastBusy = Date.now();
        try { return fn(); } finally { depth--; }
    }

    // label -> { orig, call(args) -> replay function }
    const HOOKS = {};
    function hook(label, obj, name, encode, opts = {}) {
        const orig = obj[name];
        HOOKS[label] = { orig, obj, opts };
        obj[name] = function (...args) {
            if (!human()) return orig.apply(this, args);
            // carousels opened only for looking (grave/deck) stay local
            if (opts.carousel && this._local) return orig.apply(this, args);
            if (opts.view) {            // looking at a pile or a card: local only
                const r = run(() => orig.apply(this, args));
                const c = Carousel.curr;
                if (c && !NET.syncedClick && !c._local && !c._marked) { c._local = true; c._marked = true; }
                return r;
            }
            // several handlers may react to one click/key press: the quiet check applies once per event
            const ev = window.event, sameEvent = ev === NET.lastEv;
            if (!mine() || (!sameEvent && !quiet())) { dbg("blocked", label); return; }
            NET.lastEv = ev;
            NET.send({ t: "in", k: label, a: encode ? encode.apply(this, args) : null });
            return run(() => orig.apply(this, args));
        };
    }

    hook("selectCard", ui, "selectCard", card => locate(card));
    hook("selectRow", ui, "selectRow", (row, sp) => ({ r: rowId(row), sp: !!sp }));
    hook("cancel", ui, "cancel");
    hook("view", ui, "viewCardsInContainer", null, { view: true });
    hook("viewCard", ui, "viewCard", null, { view: true });
    hook("cSelect", Carousel.prototype, "select", null, { carousel: true });
    hook("cShift", Carousel.prototype, "shift", (e, n) => n, { carousel: true });
    hook("cCancel", Carousel.prototype, "cancel", null, { carousel: true });
    hook("yes", Popup.prototype, "selectYes");
    hook("no", Popup.prototype, "selectNo");
    hook("num", NumberValuePopup.prototype, "done", function () { return this.numberElem.value; });
    // Re-ordering the top of the deck (Sage etc.): only the final top/bottom order is sent
    hook("sort", DeckSorter.prototype, "applyChanges", function () {
        const pos = id => Array.from(document.getElementById(id).querySelectorAll(".drop-item")).map(e => parseInt(e.dataset.pos));
        return { top: pos("drop-deck-top"), bottom: pos("drop-deck-bottom") };
    });

    // Passing (hold-to-pass or tap) goes through netPass() in gwent.js
    NET.humanPass = function () {
        if (NET.replaying) return game.currPlayer.passRound();
        if (!mine() || !quiet()) { dbg("blocked pass"); return; }
        NET.send({ t: "in", k: "pass" });
        return run(() => game.currPlayer.passRound());
    };

    // Leader, faction ability and give-up buttons: replicate the click on the same element
    const STATIC_SEL = "#leader-me, #leader-op, #faction-ability-me, #faction-ability-op, #giveup-button";
    function idPath(el) {
        const root = el.closest(STATIC_SEL);
        if (!root) return null;
        const path = [];
        for (let e = el; e && e !== root; e = e.parentElement)
            path.unshift(Array.prototype.indexOf.call(e.parentElement.children, e));
        return { id: root.id, path };
    }
    function fromIdPath(p) {
        let e = document.getElementById(p.id);
        for (const i of p.path) { e = e && e.children[i]; }
        return e;
    }
    document.addEventListener("click", ev => {
        if (!NET.on || NET.replaying || !ev.isTrusted) return;
        const t = ev.target.closest && ev.target.closest(STATIC_SEL);
        if (!t) return;
        const allowed = mine() && quiet() &&
            (t.id === "giveup-button" || t.id.endsWith("-" + NET.local.tag));
        if (!allowed) {
            // looking at the other player's leader is fine, acting is not
            if (t.id === "giveup-button" || t.id.startsWith("faction-ability")) {
                ev.stopImmediatePropagation(); ev.preventDefault();
            } else {
                NET.syncedClick = false;
            }
            return;
        }
        NET.syncedClick = true;
        setTimeout(() => { NET.syncedClick = false; }, 0);
        NET.send({ t: "in", k: "dom", a: idPath(ev.target) });
    }, true);

    // ---------- replaying the other player's choices ----------
    const queue = [];
    let busyUntil = 0;
    const REPLAY = {
        selectCard: a => HOOKS.selectCard.orig.call(ui, resolve(a)),
        selectRow: a => HOOKS.selectRow.orig.call(ui, rowFrom(a.r), a.sp),
        cancel: () => HOOKS.cancel.orig.call(ui),
        cSelect: () => HOOKS.cSelect.orig.call(Carousel.curr, null),
        cShift: a => HOOKS.cShift.orig.call(Carousel.curr, null, a),
        cCancel: () => HOOKS.cCancel.orig.call(Carousel.curr),
        yes: () => HOOKS.yes.orig.call(Popup.curr),
        no: () => HOOKS.no.orig.call(Popup.curr),
        num: a => { NumberValuePopup.curr.numberElem.value = a; return HOOKS.num.orig.call(NumberValuePopup.curr); },
        sort: a => {
            const d = DeckSorter.curr;
            const rest = d.player.deck.cards.slice(d.cards.length);
            rest.unshift(...a.top.map(p => d.cards[p]));
            a.bottom.forEach(p => rest.push(d.cards[p]));
            d.player.deck.cards = rest; d.completed = true; d.exit();
        },
        pass: () => game.currPlayer.passRound(),
        dom: a => { const el = fromIdPath(a); if (el) el.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true })); }
    };
    const NEEDS = {
        selectCard: () => !synced(Carousel.curr) && !Popup.curr && !NumberValuePopup.curr,
        selectRow: () => !synced(Carousel.curr) && !Popup.curr && !NumberValuePopup.curr,
        cSelect: () => synced(Carousel.curr), cShift: () => synced(Carousel.curr), cCancel: () => synced(Carousel.curr),
        yes: () => !!Popup.curr, no: () => !!Popup.curr, num: () => !!NumberValuePopup.curr,
        sort: () => !!DeckSorter.curr
    };
    function synced(c) { return !!c && !c._local; }

    function pump() {
        if (!queue.length || Date.now() < busyUntil || !quiet()) return;
        const m = queue[0];
        // a local look-only viewer must not block the other player's action
        if (Carousel.curr && Carousel.curr._local && m.k !== "cCancel") {
            try { HOOKS.cCancel.orig.call(Carousel.curr); } catch (e) { }
            if (Carousel.curr && Carousel.curr._local) { try { Carousel.curr.exit(); } catch (e) { } }
            return;
        }
        if (NEEDS[m.k] && !NEEDS[m.k]()) {
            // never let one message that cannot be applied block the ones behind it
            m._wait = (m._wait || 0) + 1;
            const harmless = m.k === "cCancel" || m.k === "cShift" || m.k === "cancel";
            if (m._wait > (harmless ? 60 : 400)) { queue.shift(); dbg("dropped", m.k, "(nothing to apply it to)"); }
            return;
        }
        queue.shift();
        NET.replaying = true;
        try { const r = REPLAY[m.k](m.a); if (r && r.then) r.catch(e => dbg("replay error", e)); }
        catch (e) { dbg("replay error", m.k, e && e.message); console.error(e); }
        finally { NET.replaying = false; }
        busyUntil = Date.now() + 200; lastBusy = Date.now();
    }
    setInterval(pump, 50);

    // ---------- hidden information ----------
    const veil = document.createElement("div");
    veil.style.cssText = "position:fixed;inset:0;z-index:99998;background:rgba(10,8,5,.96);color:#e8c26a;" +
        "display:none;align-items:center;justify-content:center;font:600 2.4vw/1.3 sans-serif;text-align:center";
    veil.textContent = L2("Your opponent is choosing cards…", "حریف شما در حال انتخاب کارت است…");
    if (NET.lang === "fa") veil.dir = "rtl";
    document.addEventListener("DOMContentLoaded", () => document.body.appendChild(veil));
    if (document.body) document.body.appendChild(veil);

    setInterval(() => {
        if (!NET.on || !NET.local) return;
        try {
            NET.local.hand.show(); NET.remote.hand.hide();
            const c = Carousel.curr;
            const secret = c && !c._local && c.container &&
                (c.container instanceof Hand || c.container instanceof Deck) &&
                c.container.player !== NET.local && actor() !== NET.local;
            const sorting = DeckSorter.curr && actor() !== NET.local;
            veil.style.display = (secret || sorting) ? "flex" : "none";
        } catch (e) { }
    }, 100);

    // ---------- keeping the two games honest ----------
    function fingerprint() {
        const rows = board.row.map(r => r.cards.map(c => c.key + ":" + c.power).join(",") + "|" +
            r.special.cards.map(c => c.key).join(",") + "|" + r.total);
        const pl = [player_me, player_op].map(p => [p.hand.cards.length, p.deck.cards.length, p.grave.cards.length,
            p.health, p.passed ? 1 : 0].join("."));
        const s = [game.roundCount, game.currPlayer && game.currPlayer.tag, rows.join("#"),
            weather.cards.map(c => c.key).join(","), pl.join("/"), NET._rng].join("~");
        let h = 5381; for (let i = 0; i < s.length; i++) h = ((h * 33) ^ s.charCodeAt(i)) >>> 0;
        return h.toString(36);
    }
    const mine_fp = {}, their_fp = {};
    let turnNo = 0;
    function check(n) {
        if (mine_fp[n] !== undefined && their_fp[n] !== undefined && mine_fp[n] !== their_fp[n]) {
            NET.desync = true;
            dbg("DESYNC at turn", n, mine_fp[n], their_fp[n]);
            banner(L2("⚠ The two games no longer match (turn " + n + "). Results may be wrong.", "⚠ دو بازی دیگر با هم یکسان نیستند (نوبت " + n + "). ممکن است نتیجه نادرست باشد."));
        }
    }
    function banner(text) {
        let b = document.getElementById("net-banner");
        if (!b) {
            b = document.createElement("div"); b.id = "net-banner"; if (NET.lang === "fa") b.dir = "rtl";
            b.style.cssText = "position:fixed;top:0;left:0;right:0;z-index:99999;background:#7a1f1f;color:#fff;" +
                "font:600 14px sans-serif;padding:8px;text-align:center";
            document.body.appendChild(b);
        }
        b.textContent = text; b.style.display = "block";
    }
    NET.banner = banner;

    // ---------- starting an online game ----------
    function serializeDeck(d) {
        return { faction: d.faction, title: d.title || null, leader: d.leader.index,
            cards: d.cards.map(c => [c.index, c.count]) };
    }
    function buildDeck(s) {
        return { faction: s.faction, title: s.title, leader: { index: s.leader, card: card_dict[s.leader] },
            cards: s.cards.map(c => ({ index: c[0], count: c[1] })) };
    }
    NET.myDeck = function () {
        if (dm.stats.units < 22) throw new Error(getUIText("gw_err_min_units", "Your deck must have at least 22 unit cards."));
        if (dm.stats.special > 10) throw new Error(getUIText("gw_err_max_specials", "Your deck must have no more than 10 special cards."));
        return serializeDeck({ faction: dm.faction, leader: dm.leader, cards: dm.deck.filter(x => x.count > 0), title: dm.me_deck_title });
    };

    // ---------- deck codes: GWD1.<faction 1><leader 2>{<card 2><count 1>}*<check 2>  (all base 36; ids = positions in factions / card_dict)
    const b36 = (n, l) => String(Math.max(0, n).toString(36)).padStart(l, "0");
    function codeCheck(s) { let h = 0; for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) % 1296; return b36(h, 2); }
    NET.deckToCode = function (d) {
        const fk = Object.keys(factions), ck = Object.keys(card_dict);
        let s = "GWD1." + b36(fk.indexOf(d.faction), 1) + b36(ck.indexOf(d.leader), 2);
        for (const c of d.cards) s += b36(ck.indexOf(c[0]), 2) + b36(c[1], 1);
        return s + codeCheck(s);
    };
    NET.codeToDeck = function (code) {
        code = String(code || "").trim();
        if (!/^GWD1\.[0-9a-z]+$/.test(code) || (code.length - 5 - 3 - 2) % 3 !== 0 || code.length < 5 + 3 + 3 + 2) return null;
        if (codeCheck(code.slice(0, -2)) !== code.slice(-2)) return null;
        const fk = Object.keys(factions), ck = Object.keys(card_dict), body = code.slice(5, -2);
        const faction = fk[parseInt(body[0], 36)], leader = ck[parseInt(body.slice(1, 3), 36)];
        if (!faction || !leader) return null;
        const cards = [];
        for (let i = 3; i < body.length; i += 3) {
            const k = ck[parseInt(body.slice(i, i + 2), 36)], n = parseInt(body[i + 2], 36);
            if (!k || !n) return null;
            cards.push([k, n]);
        }
        return { faction, title: null, leader, cards };
    };
    NET.deckCode = function () { return NET.deckToCode(NET.myDeck()); };

    // small message at the bottom of the screen
    NET.toast = function (text, ms) {
        let t = document.getElementById("net-toast");
        if (!t) {
            t = document.createElement("div"); t.id = "net-toast"; if (NET.lang === "fa") t.dir = "rtl";
            t.style.cssText = "position:fixed;left:50%;bottom:6%;transform:translateX(-50%);z-index:99995;background:rgba(28,23,16,.95);" +
                "color:#e8c26a;border:1px solid #8a6a22;border-radius:8px;padding:9px 16px;font:600 14px sans-serif;text-align:center;max-width:86vw";
            document.body.appendChild(t);
        }
        t.textContent = text; t.style.display = "block";
        clearTimeout(t._t); t._t = setTimeout(() => { t.style.display = "none"; }, ms || 5000);
    };

    // load a deck (e.g. from the Telegram bot's link) into the deck builder, using the game's own import
    NET.loadDeckCode = function (code) {
        const d = NET.codeToDeck(code);
        if (!d) return false;
        try { dm.deckFromJSON(d, false); return true; } catch (e) { return false; }
    };

    NET.begin = function (role, hostDeck, guestDeck, seed, code) {
        NET.role = role; NET.seed = seed >>> 0; NET._rng = NET.seed; NET.code = code || "";
        NET.on = true; NET.desync = false;
        Object.keys(mine_fp).forEach(k => delete mine_fp[k]); Object.keys(their_fp).forEach(k => delete their_fp[k]);
        turnNo = 0; queue.length = 0; NET.best = null;
        game.mode = 3;
        game.randomOPDeck = false;
        game.over = false;
        const n1 = getUIText("gw_player_1", "Player 1"), n2 = getUIText("gw_player_2", "Player 2");
        player_me = new Player(0, role === "host" ? "You" : "Opponent", buildDeck(hostDeck), false);
        player_op = new Player(1, role === "guest" ? "You" : "Opponent", buildDeck(guestDeck), false);
        NET.local = role === "host" ? player_me : player_op;
        NET.remote = role === "host" ? player_op : player_me;
        document.getElementById("name-me").innerHTML = role === "host" ? "You" : "Opponent";
        document.getElementById("name-op").innerHTML = role === "guest" ? "You" : "Opponent";
        dm.elem.classList.add("hide");
        const lobby = document.getElementById("net-lobby"); if (lobby) lobby.style.display = "none";
        // opened straight from a bot link and never pressed the game's own LET'S PLAY: remove the intro screen
        try { if (typeof iniciou !== "undefined" && !iniciou && typeof inicio === "function") inicio(); } catch (e) { }
        tocar("game_opening", false);
        game.startGame();
    };

    // strongest single card seen on the board (checked at every turn start; identical in both browsers)
    NET.best = null;
    function trackBest() {
        try {
            for (const r of board.row) for (const c of r.cards)
                if (!NET.best || c.power > NET.best.power) NET.best = { key: c.key, power: c.power };
        } catch (e) { }
    }

    // one fingerprint per turn
    const origStartTurn = game.startTurn.bind(game);
    game.startTurn = function (...a) {
        if (NET.on) {
            trackBest();
            const n = ++turnNo, h = fingerprint();
            mine_fp[n] = h; NET.send({ t: "fp", n, h }); check(n);
        }
        return origStartTurn(...a);
    };

    // ---------- end of game: result + report ----------
    const origEndGame = game.endGame.bind(game);
    game.endGame = async function (...a) {
        const r = await origEndGame(...a);
        if (NET.on) showResult();
        return r;
    };
    NET.result = function () {
        trackBest();
        const sc = game.roundHistory.map(r => r.score_me + "-" + r.score_op);
        const w = player_op.health <= 0 && player_me.health <= 0 ? "D" : (player_op.health <= 0 ? "H" : "G");
        return { code: NET.code, winner: w, rounds: sc,
            host: { faction: player_me.deck.faction, leader: player_me.leader.key, leaderName: player_me.leader.name },
            guest: { faction: player_op.deck.faction, leader: player_op.leader.key, leaderName: player_op.leader.name },
            best: NET.best };
    };
    NET.reportText = function () {
        const r = NET.result();
        const who = r.winner === "D" ? L2("Draw", "مساوی") : (r.winner === "H" ? L2("Host wins", "میزبان برنده شد") : L2("Guest wins", "مهمان برنده شد"));
        return L2("Gwent ", "گوئنت ") + r.code + ": " + who + " (" + r.rounds.join(", ") + ")";
    };
    // Link that opens the bot with the result inside it. Telegram allows 64 characters of [A-Za-z0-9_-], so
    // everything is packed small: r_CODE_winner_<rounds>_f<hostFaction><guestFaction>_l<hostLeader><guestLeader>_s<card>-<power>
    // (faction = 1 character, card/leader = 2 characters, both base 36 and positions in factions / card_dict).
    NET.reportLink = function () {
        if (!NET.config.botUsername) return "";
        const r = NET.result();
        const b36 = (n, l) => String(Math.max(0, n).toString(36)).padStart(l, "0");
        const fk = Object.keys(factions), ck = Object.keys(card_dict);
        const parts = ["r", r.code, r.winner].concat(r.rounds.map(x => x.replace("-", "x")));
        parts.push("f" + b36(fk.indexOf(r.host.faction), 1) + b36(fk.indexOf(r.guest.faction), 1));
        parts.push("l" + b36(ck.indexOf(r.host.leader), 2) + b36(ck.indexOf(r.guest.leader), 2));
        if (r.best) parts.push("s" + b36(ck.indexOf(r.best.key), 2) + "-" + r.best.power);
        const payload = parts.join("_").replace(/[^A-Za-z0-9_-]/g, "").slice(0, 64);
        return "https://t.me/" + NET.config.botUsername + "?start=" + payload;
    };
    function showResult() {
        const es = document.getElementById("end-screen");
        if (!es || document.getElementById("net-report")) return;
        const guest = NET.role === "guest", r = NET.result();
        // the game's own banner is written from Player 1's point of view: flip it for the guest
        const el = es.children[0];
        if (guest && el) {
            if (el.classList.contains("end-win")) el.classList.replace("end-win", "end-lose");
            else if (el.classList.contains("end-lose")) el.classList.replace("end-lose", "end-win");
        }
        const iWon = r.winner !== "D" && (r.winner === "H") === !guest;
        const rounds = r.rounds.map(x => guest ? x.split("-").reverse().join("-") : x).join(", ");
        const box = document.createElement("div");
        box.id = "net-report";
        box.style.cssText = "position:fixed;left:0;right:0;bottom:16%;text-align:center;font:600 1.5vw sans-serif;color:#e8c26a;z-index:5";
        const link = NET.reportLink();
        if (NET.lang === "fa") box.dir = "rtl";
        box.innerHTML = "<div>" + (r.winner === "D" ? L2("Draw", "مساوی") : (iWon ? L2("You won", "شما بردید") : L2("You lost", "شما باختید"))) +
            L2(" — rounds ", " — راندها ") + rounds + "</div>" +
            (link ? '<a style="color:#e8c26a" target="_blank" href="' + link + '">' + L2("Report result to Telegram", "گزارش نتیجه به تلگرام") + '</a>' :
                '<button id="net-copy" style="margin-top:.4vw;font-size:1.2vw">' + L2("Copy result", "کپی نتیجه") + '</button>');
        es.appendChild(box);
        const bt = document.getElementById("net-copy");
        if (bt) bt.onclick = () => navigator.clipboard && navigator.clipboard.writeText(NET.reportText());
    }

    // ---------- incoming messages ----------
    NET.receive = function (m) {
        if (!m) return;
        if (m.t === "in") queue.push({ k: m.k, a: m.a });
        else if (m.t === "fp") { their_fp[m.n] = m.h; check(m.n); }
    };

    // test / debug helpers
    NET.debugState = () => ({ turnNo, queue: queue.length, quiet: quiet(), actor: actor() && actor().tag,
        fp: fingerprint(), rng: NET._rng, desync: NET.desync, log: NET.log.slice(-15) });
})();

/* ---------------- Lobby: create / join a game over PeerJS ---------------- */
(function () {
    "use strict";
    const NET = window.NET;
    const L2 = NET.L2;
    const PREFIX = "gwentclassic-";
    const qs = new URLSearchParams(location.search);
    if (qs.get("bot")) NET.config.botUsername = qs.get("bot").replace(/[^A-Za-z0-9_]/g, "");
    // remember which bot the player uses, so the deck-code button can say where to paste the code
    try {
        if (NET.config.botUsername) localStorage.setItem("gwent-bot", NET.config.botUsername);
        NET.config.botName = NET.config.botUsername || localStorage.getItem("gwent-bot") || "";
    } catch (e) { NET.config.botName = NET.config.botUsername || ""; }

    let peer = null, conn = null, role = null, code = "";
    let myDeck = null, theirDeck = null, readyMe = false, readyThem = false, started = false;
    const CHUNK = 4000, inbox = {};

    // --- messages bigger than ~16 KB do not fit in one JSON message: split and rejoin ---
    function sendRaw(obj) {
        if (!conn || !conn.open) return;
        const s = JSON.stringify(obj);
        if (s.length <= CHUNK) { conn.send(obj); return; }
        const id = Math.random().toString(36).slice(2), n = Math.ceil(s.length / CHUNK);
        for (let i = 0; i < n; i++) conn.send({ t: "_chunk", id, i, n, d: s.slice(i * CHUNK, (i + 1) * CHUNK) });
    }
    function unchunk(m) {
        if (!m || m.t !== "_chunk") return m;
        const e = inbox[m.id] || (inbox[m.id] = { parts: [], got: 0 });
        if (e.parts[m.i] == null) { e.parts[m.i] = m.d; e.got++; }
        if (e.got < m.n) return null;
        delete inbox[m.id];
        return JSON.parse(e.parts.join(""));
    }
    NET.send = sendRaw;

    // --- UI ---
    const box = document.createElement("div");
    box.id = "net-lobby";
    box.style.cssText = "display:none;position:fixed;inset:0;z-index:99990;background:rgba(0,0,0,.82);" +
        "align-items:center;justify-content:center;font-family:sans-serif;color:#e8c26a";
    box.innerHTML =
        '<div style="background:#1c1710;border:2px solid #8a6a22;border-radius:12px;padding:22px 26px;min-width:320px;max-width:92vw;text-align:center">' +
        '<h2 style="margin:0 0 12px;font-size:22px">' + L2("Play online", "بازی آنلاین") + '</h2>' +
        '<div id="net-body"></div>' +
        '<div id="net-status" style="margin:12px 0 4px;min-height:1.3em;color:#cdbb8a;font-size:14px"></div>' +
        '<button id="net-close" style="margin-top:8px">' + L2("Close", "بستن") + '</button></div>';
    if (NET.lang === "fa") box.dir = "rtl";
    document.body.appendChild(box);
    const body = box.querySelector("#net-body"), status = box.querySelector("#net-status");
    const btnCss = "background:#e1b95a;color:#1c1710;border:0;border-radius:8px;padding:9px 16px;font:700 15px sans-serif;margin:4px;cursor:pointer";
    const say = t => { status.textContent = t; };
    box.querySelector("#net-close").onclick = () => { box.style.display = "none"; };
    box.querySelector("#net-close").style.cssText = "background:#3a3122;color:#e8c26a;border:1px solid #8a6a22;border-radius:8px;padding:6px 14px;font:600 13px sans-serif;margin-top:8px;cursor:pointer";

    function html(h) { body.innerHTML = h; body.querySelectorAll("button").forEach(b => b.style.cssText = btnCss); }
    function showStart() {
        html('<button id="net-create">' + L2("Create game", "ساخت بازی") + '</button><div style="margin:8px 0;color:#9a8756">' + L2("or join a friend", "یا به دوستتان بپیوندید") + '</div>' +
            '<input id="net-code" maxlength="5" placeholder="' + L2("CODE", "کد") + '" dir="ltr" style="width:90px;text-align:center;font:700 18px sans-serif;text-transform:uppercase;padding:6px">' +
            '<button id="net-join">' + L2("Join", "پیوستن") + '</button>');
        body.querySelector("#net-create").onclick = () => createGame();
        body.querySelector("#net-join").onclick = () => joinGame(body.querySelector("#net-code").value);
        const pre = qs.get("game"); if (pre) body.querySelector("#net-code").value = pre.toUpperCase();
    }
    function showWaiting() {
        const link = location.origin + location.pathname + "?game=" + code;
        html('<div style="font-size:30px;letter-spacing:6px;font-weight:700">' + code + '</div>' +
            '<div style="font-size:12px;margin:8px 0;word-break:break-all;color:#cdbb8a">' + link + '</div>' +
            '<button id="net-copylink">' + L2("Copy invite link", "کپی لینک دعوت") + '</button>');
        body.querySelector("#net-copylink").onclick = () => navigator.clipboard && navigator.clipboard.writeText(link).then(() => say(L2("Link copied.", "لینک کپی شد.")));
        say(L2("Waiting for your opponent to join…", "منتظر پیوستن حریف…"));
    }
    function showReady() {
        html('<div>' + L2("Connected. Press <b>Ready</b> to play with the deck currently selected in the deck builder.",
                "متصل شد. برای بازی با دکی که اکنون در سازندهٔ دک انتخاب شده، <b>آماده</b> را بزنید.") + '</div>' +
            '<div style="font-size:12px;color:#9a8756;margin:6px 0">' + L2("To change it first: Close this window, press LET\'S PLAY, pick your deck, then press Play online.",
                "برای تغییر دک: این پنجره را ببندید، «LET\'S PLAY» را بزنید، دکتان را انتخاب کنید و سپس «بازی آنلاین» را بزنید.") + '</div>' +
            '<button id="net-ready">' + L2("Ready", "آماده") + '</button>');
        body.querySelector("#net-ready").onclick = ready;
        say(readyThem ? L2("Your opponent is ready.", "حریف شما آماده است.") : "");
    }
    window.NET.openLobby = () => {
        box.style.display = "flex";
        if (conn && conn.open) showReady(); else showStart();
    };

    // --- button next to "Start PvP game" ---
    const anchor = document.getElementById("start-pvp-game");
    if (anchor) {
        const b = document.createElement("button");
        b.id = "start-online-game"; b.className = anchor.className; b.textContent = L2("Play online", "بازی آنلاین");
        // the game places each start button by its id: put this one right of "Start PvP game"
        b.style.cssText = "position:absolute;top:94%;left:54.4%;height:3.5%;font-size:.98vw;border-radius:.5vw";
        b.onclick = NET.openLobby;
        anchor.parentNode.insertBefore(b, anchor.nextSibling);
    }

    // --- "Copy deck code": a deck of this player can be saved in their account on the Telegram bot ---
    if (anchor) {
        const cb = document.createElement("button");
        cb.id = "copy-deck-code"; cb.className = anchor.className; cb.textContent = L2("Copy deck code", "کپی کد دک");
        cb.style.cssText = "position:absolute;top:94%;left:61.6%;height:3.5%;font-size:.98vw;border-radius:.5vw";
        cb.onclick = async () => {
            let code;
            try { code = NET.deckCode(); } catch (e) { return NET.toast(e.message, 6000); }
            const where = NET.config.botName ? L2("your private chat with @" + NET.config.botName, "چت خصوصی‌تان با @" + NET.config.botName)
                                             : L2("your private chat with the Gwent bot", "چت خصوصی‌تان با ربات گوئنت");
            try { await navigator.clipboard.writeText(code); NET.toast(L2("Deck code copied. Paste it in " + where + " to save the deck.", "کد دک کپی شد. آن را در " + where + " بفرستید تا دک ذخیره شود."), 7000); }
            catch (e) { window.prompt(L2("Copy this deck code, then paste it in " + where + ":", "این کد دک را کپی کنید و در " + where + " بفرستید:"), code); }
        };
        anchor.parentNode.insertBefore(cb, anchor.nextSibling.nextSibling);
    }

    // --- "Save deck to Telegram": open the bot with the whole deck inside the start link (decklink.js, about
    // 15-30 characters), so one tap on Start saves it; then offer what to play next — computer right here, or
    // online back in the bot ---
    // (the long GWD1 code is about 85 characters and a start link holds 64, so it cannot ride in the link: it is
    // still copied, and the old way — paste it in the bot chat — is used when no bot name is known or the deck
    // cannot be packed)
    function showAfterSave(code, linked) {
        let p = document.getElementById("deck-after-save");
        if (!p) {
            p = document.createElement("div");
            p.id = "deck-after-save";
            p.style.cssText = "display:none;position:fixed;inset:0;z-index:99993;background:rgba(0,0,0,.82);align-items:center;justify-content:center;font-family:sans-serif;color:#e8c26a";
            p.innerHTML = "<div style='background:#241d12;border:1px solid #8a6a22;border-radius:12px;padding:22px 26px;max-width:88vw;text-align:center'>" +
                "<h3 style='margin:0 0 6px 0;color:#e8c26a'>" + L2("Your deck is ready — what next?", "دک شما آماده است — بعد چه؟") + "</h3>" +
                "<p id='das-note' style='margin:0 0 14px 0;color:#cbb26a;font-size:14px'></p>" +
                "<button id='das-ai' style='background:#e1b95a;color:#1c1710;border:0;border-radius:8px;padding:10px 18px;font:700 15px sans-serif;margin:4px;cursor:pointer'>" + L2("🤖 Play with the computer", "🤖 بازی با کامپیوتر") + "</button>" +
                "<button id='das-online' style='background:#e1b95a;color:#1c1710;border:0;border-radius:8px;padding:10px 18px;font:700 15px sans-serif;margin:4px;cursor:pointer'>" + L2("⚔️ Play online", "⚔️ بازی آنلاین") + "</button><br>" +
                "<button id='das-close' style='background:#3a3122;color:#e8c26a;border:1px solid #8a6a22;border-radius:8px;padding:8px 16px;font:600 14px sans-serif;margin:8px 4px 0 4px;cursor:pointer'>" + L2("Keep editing", "ادامهٔ ویرایش") + "</button></div>";
            document.body.appendChild(p);
            p.querySelector("#das-ai").onclick = () => {
                const q = new URLSearchParams(location.search);
                q.set("ai", "1"); q.set("d", p._code); q.delete("edit");
                location.href = location.pathname + "?" + q.toString();
            };
            p.querySelector("#das-online").onclick = () => {
                const bot = NET.config.botName;
                if (bot) window.open("https://t.me/" + bot + "?start=play", "_blank");
                else NET.toast(L2("Open the Gwent bot and send /gwent to play online.", "ربات گوئنت را باز کنید و /gwent بفرستید تا آنلاین بازی کنید."), 6000);
                p.style.display = "none";
            };
            p.querySelector("#das-close").onclick = () => { p.style.display = "none"; };
        }
        p._code = code;                                   // the latest saved deck, for "Play with the computer"
        p.querySelector("#das-note").textContent = linked
            ? L2("In the bot chat, tap Start so it saves this as your default deck.", "در چت ربات روی Start بزنید تا این دک، دک پیش‌فرض‌تان شود.")
            : L2("Paste the code in the bot chat to save it as your default deck.", "کد را در چت ربات بفرستید تا دک پیش‌فرض‌تان شود.");
        p.style.display = "flex";
    }
    if (anchor) {
        const sb = document.createElement("button");
        sb.id = "save-deck-telegram"; sb.className = anchor.className; sb.textContent = L2("Save deck to Telegram", "ذخیرهٔ دک در تلگرام");
        sb.style.cssText = "position:absolute;top:94%;left:68.8%;height:3.5%;font-size:.98vw;border-radius:.5vw";
        sb.onclick = async () => {
            let code, deck;
            try { deck = NET.myDeck(); code = NET.deckToCode(deck); } catch (e) { return NET.toast(e.message, 6000); }
            const bot = NET.config.botName;
            // the whole deck fits in a Telegram start link (decklink.js): open the bot with it, one tap, no paste.
            // window.open comes first, straight from the click, so browsers do not block it; the long code is only
            // copied as a spare in case the bot does not answer.
            const link = bot && window.GwentDeckLink ? GwentDeckLink.encode(factions, card_dict, deck) : null;
            if (link) {
                window.open("https://t.me/" + bot + "?start=d_" + link, "_blank");
                try { navigator.clipboard.writeText(code).catch(() => { }); } catch (e) { }
                NET.toast(L2("Opening Telegram: tap Start so the bot saves your deck. (If nothing happens, paste the copied code in the bot chat.)",
                             "تلگرام باز می‌شود: روی Start بزنید تا ربات دک را ذخیره کند. (اگر اتفاقی نیفتاد، کد کپی‌شده را در چت ربات بفرستید.)"), 8000);
                return showAfterSave(code, true);
            }
            const openBot = () => { if (bot) window.open("https://t.me/" + bot + "?start=save", "_blank"); };
            const where = bot ? L2("your private chat with @" + bot, "چت خصوصی‌تان با @" + bot)
                              : L2("your private chat with the Gwent bot", "چت خصوصی‌تان با ربات گوئنت");
            try { await navigator.clipboard.writeText(code); NET.toast(L2("Deck code copied. Paste it in " + where + " to save it as your default deck.", "کد دک کپی شد. آن را در " + where + " بفرستید تا دک پیش‌فرض‌تان شود."), 7000); }
            catch (e) { window.prompt(L2("Copy this deck code, then paste it in " + where + ":", "این کد دک را کپی کنید و در " + where + " بفرستید:"), code); }
            openBot();
            showAfterSave(code);
        };
        anchor.parentNode.insertBefore(sb, anchor.nextSibling.nextSibling.nextSibling);
    }
    // a link from the bot can carry the player's chosen deck (?d=GWD1....): load it into the deck builder
    const pDeck = qs.get("d");
    // ?ai=1 (and no online game) is a solo game against the computer: start it by itself once the deck is in
    const wantAI = qs.get("ai") === "1" && !qs.get("game");
    const startAI = () => setTimeout(() => {
        const b = document.getElementById("start-game");
        if (b) { NET.toast(L2("Playing against the computer.", "بازی با کامپیوتر."), 4000); b.click(); }
    }, 700);
    if (pDeck) {
        const loadIt = () => setTimeout(() => {
            if (NET.loadDeckCode(pDeck)) NET.toast(L2("Your deck from Telegram is loaded.", "دک شما از تلگرام بارگذاری شد."), 6000);
            else NET.toast(L2("The deck in this link could not be loaded; pick a deck in the deck builder.", "دک این لینک بارگذاری نشد؛ از سازندهٔ دک یکی انتخاب کنید."), 8000);
            if (wantAI) startAI();
        }, 900);
        if (document.readyState === "complete") loadIt(); else window.addEventListener("load", loadIt);
    } else if (wantAI) {
        if (document.readyState === "complete") startAI(); else window.addEventListener("load", startAI);
    }
    // ?edit=1: the player came from the bot to make a deck — point them at the save button
    if (qs.get("edit") === "1") {
        setTimeout(() => NET.toast(L2("Edit your deck, then press “Save deck to Telegram”.", "دک خود را ویرایش کنید، سپس «ذخیرهٔ دک در تلگرام» را بزنید."), 8000), 7500);
    }

    // --- connection ---
    function cleanup() { try { if (conn) conn.close(); } catch (e) { } try { if (peer) peer.destroy(); } catch (e) { } conn = peer = null; }
    function mkCode() { const a = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"; let s = ""; for (let i = 0; i < 5; i++) s += a[Math.floor(Math.random() * a.length)]; return s; }

    // fixed = a code handed out by the bot (a 5-letter string); otherwise a random code is made
    function createGame(fixed) {
        fixed = typeof fixed === "string" ? fixed : "";
        let tries = 0;
        const go = () => {
            cleanup(); role = "host"; code = fixed || mkCode(); started = false; readyMe = readyThem = false; myDeck = theirDeck = null;
            say(L2("Connecting to the matchmaking server…", "در حال اتصال به سرور بازی…"));
            peer = new Peer(PREFIX + code, { debug: 0 });
            peer.on("open", () => showWaiting());
            peer.on("connection", c => { if (conn && conn.open) { c.close(); return; } wire(c); });
            peer.on("error", e => {
                if (e.type === "unavailable-id" && tries++ < 20) {          // code still held by an earlier session: wait and retry
                    say(L2("Waiting for the table to be free…", "منتظر آزاد شدن میز…")); return setTimeout(go, fixed ? 3000 : 0);
                }
                say(L2("Could not reach the matchmaking server (", "اتصال به سرور بازی ممکن نشد (") + (e.type || e) + ").");
            });
        };
        go();
    }
    function joinGame(c, patient) {
        c = (c || "").trim().toUpperCase(); if (!c) return say(L2("Type the 5-letter code first.", "ابتدا کد ۵ حرفی را بنویسید."));
        let tries = 0;
        const go = () => {
            cleanup(); role = "guest"; code = c; started = false; readyMe = readyThem = false; myDeck = theirDeck = null;
            say(tries ? L2("Waiting for the host to open the table…", "منتظر باز شدن میز توسط میزبان…") : L2("Connecting…", "در حال اتصال…"));
            peer = new Peer({ debug: 0 });
            const timer = setTimeout(() => { if (patient) retry(); else say(L2("No answer. Check the code, and that the host is still waiting.", "پاسخی نیامد. کد را بررسی کنید و ببینید میزبان هنوز منتظر است.")); }, 20000);
            const retry = () => { clearTimeout(timer); if (!(conn && conn.open) && tries++ < 300) setTimeout(go, 3000); else say(L2("The host did not open the table. Ask them to reload their link.", "میزبان میز را باز نکرد. از او بخواهید لینکش را دوباره باز کند.")); };
            peer.on("open", () => { const cn = peer.connect(PREFIX + code, { serialization: "json", reliable: true }); cn.on("open", () => clearTimeout(timer)); wire(cn); });
            peer.on("error", e => {
                clearTimeout(timer);
                if (patient && (e.type === "peer-unavailable" || e.type === "network" || e.type === "server-error")) return retry();
                say(e.type === "peer-unavailable" ? L2("No game with that code.", "بازی‌ای با این کد نیست.") : L2("Connection problem (", "مشکل اتصال (") + (e.type || e) + ").");
            });
        };
        go();
    }
    function wire(c) {
        conn = c;
        const opened = () => { say(""); showReady(); box.style.display = "flex"; };
        if (c.open) opened(); else c.on("open", opened);
        c.on("data", raw => { const m = unchunk(raw); if (m) onMsg(m); });
        c.on("close", () => {
            if (NET.on && !game.over) NET.banner(L2("Your opponent disconnected.", "حریف شما قطع شد."));
            else say(L2("Your opponent left.", "حریف شما رفت."));
            conn = null;
        });
        c.on("error", e => say(L2("Connection error: ", "خطای اتصال: ") + (e && e.type || e)));
    }

    // --- handshake ---
    function ready() {
        try { myDeck = NET.myDeck(); } catch (e) { return say(e.message); }
        readyMe = true; sendRaw({ t: "deck", d: myDeck });
        say(readyThem ? L2("Starting…", "در حال شروع…") : L2("Waiting for your opponent to press Ready…", "منتظر زدن دکمهٔ آماده توسط حریف…"));
        tryStart();
    }
    function tryStart() {
        if (role !== "host" || started || !readyMe || !readyThem) return;
        started = true;
        const seed = (Math.random() * 4294967296) >>> 0;
        sendRaw({ t: "start", seed, hostDeck: myDeck, guestDeck: theirDeck, code });
        box.style.display = "none";
        NET.begin("host", myDeck, theirDeck, seed, code);
    }
    function onMsg(m) {
        if (m.t === "deck") { theirDeck = m.d; readyThem = true; say(readyMe ? L2("Starting…", "در حال شروع…") : L2("Your opponent is ready.", "حریف شما آماده است.")); tryStart(); }
        else if (m.t === "start" && role === "guest") {
            started = true; box.style.display = "none";
            NET.begin("guest", m.hostDeck, m.guestDeck, m.seed, m.code || code);
        } else NET.receive(m);
    }

    // --- back to the deck builder after a game: ready for a rematch ---
    function backToLobby() {
        NET.on = false; NET.local = NET.remote = null; started = false; readyMe = readyThem = false; myDeck = theirDeck = null;
        const r = document.getElementById("net-report"); if (r) r.remove();
        const bn = document.getElementById("net-banner"); if (bn) bn.style.display = "none";
        if (conn && conn.open) setTimeout(() => { showReady(); say(L2("Rematch: pick a deck and press Ready.", "بازی دوباره: یک دک انتخاب کنید و «آماده» را بزنید.")); box.style.display = "flex"; }, 400);
    }
    const origReturn = game.returnToCustomization.bind(game);
    game.returnToCustomization = function (...a) { const was = NET.on; const r = origReturn(...a); if (was) backToLobby(); return r; };
    const origRestart = game.restartGame.bind(game);
    game.restartGame = function (...a) { if (NET.on) { game.returnToCustomization(); return; } return origRestart(...a); };

    // Link handed out by the Telegram bot: ?game=CODE&role=host|guest  -> connect by itself, no typing.
    const pRole = qs.get("role"), pGame = (qs.get("game") || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
    if (pGame && (pRole === "host" || pRole === "guest")) {
        const startAuto = () => {
            box.style.display = "flex";
            html('<div style="font-size:30px;letter-spacing:6px;font-weight:700">' + pGame + '</div><div style="margin-top:6px">' + (pRole === "host" ? L2("You are the <b>host</b>.", "شما <b>میزبان</b> هستید.") : L2("You are the <b>guest</b>.", "شما <b>مهمان</b> هستید.")) + '</div>');
            if (pRole === "host") createGame(pGame); else joinGame(pGame, true);
        };
        if (document.readyState === "complete") setTimeout(startAuto, 300);
        else window.addEventListener("load", () => setTimeout(startAuto, 300));
    } else if (qs.get("game")) {
        // plain invite link (no role): open the lobby with the code filled in
        document.addEventListener("click", function once() {
            document.removeEventListener("click", once, true);
            setTimeout(() => { if (!conn) { box.style.display = "flex"; showStart(); } }, 1500);
        }, true);
    }
})();
