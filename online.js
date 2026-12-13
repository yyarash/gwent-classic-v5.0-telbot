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
    veil.textContent = "Your opponent is choosing cards…";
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
            banner("⚠ The two games no longer match (turn " + n + "). Results may be wrong.");
        }
    }
    function banner(text) {
        let b = document.getElementById("net-banner");
        if (!b) {
            b = document.createElement("div"); b.id = "net-banner";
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

    NET.begin = function (role, hostDeck, guestDeck, seed, code) {
        NET.role = role; NET.seed = seed >>> 0; NET._rng = NET.seed; NET.code = code || "";
        NET.on = true; NET.desync = false;
        Object.keys(mine_fp).forEach(k => delete mine_fp[k]); Object.keys(their_fp).forEach(k => delete their_fp[k]);
        turnNo = 0; queue.length = 0;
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
        tocar("game_opening", false);
        game.startGame();
    };

    // one fingerprint per turn
    const origStartTurn = game.startTurn.bind(game);
    game.startTurn = function (...a) {
        if (NET.on) {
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
        const sc = game.roundHistory.map(r => r.score_me + "-" + r.score_op);
        const w = player_op.health <= 0 && player_me.health <= 0 ? "D" : (player_op.health <= 0 ? "H" : "G");
        return { code: NET.code, winner: w, rounds: sc,
            host: { faction: player_me.deck.faction, leader: player_me.leader.name },
            guest: { faction: player_op.deck.faction, leader: player_op.leader.name } };
    };
    NET.reportText = function () {
        const r = NET.result();
        const who = r.winner === "D" ? "Draw" : (r.winner === "H" ? "Host wins" : "Guest wins");
        return "Gwent " + r.code + ": " + who + " (" + r.rounds.join(", ") + ")";
    };
    NET.reportLink = function () {
        if (!NET.config.botUsername) return "";
        const r = NET.result();
        const payload = "r_" + r.code + "_" + r.winner + "_" + r.rounds.map(s => s.replace("-", "x")).join("_");
        return "https://t.me/" + NET.config.botUsername + "?start=" + payload.replace(/[^A-Za-z0-9_-]/g, "").slice(0, 64);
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
        box.innerHTML = "<div>" + (r.winner === "D" ? "Draw" : (iWon ? "You won" : "You lost")) + " — rounds " + rounds + "</div>" +
            (link ? '<a style="color:#e8c26a" target="_blank" href="' + link + '">Report result to Telegram</a>' :
                '<button id="net-copy" style="margin-top:.4vw;font-size:1.2vw">Copy result</button>');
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
    const PREFIX = "gwentclassic-";
    const qs = new URLSearchParams(location.search);
    if (qs.get("bot")) NET.config.botUsername = qs.get("bot").replace(/[^A-Za-z0-9_]/g, "");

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
        '<h2 style="margin:0 0 12px;font-size:22px">Play online</h2>' +
        '<div id="net-body"></div>' +
        '<div id="net-status" style="margin:12px 0 4px;min-height:1.3em;color:#cdbb8a;font-size:14px"></div>' +
        '<button id="net-close" style="margin-top:8px">Close</button></div>';
    document.body.appendChild(box);
    const body = box.querySelector("#net-body"), status = box.querySelector("#net-status");
    const btnCss = "background:#e1b95a;color:#1c1710;border:0;border-radius:8px;padding:9px 16px;font:700 15px sans-serif;margin:4px;cursor:pointer";
    const say = t => { status.textContent = t; };
    box.querySelector("#net-close").onclick = () => { box.style.display = "none"; };
    box.querySelector("#net-close").style.cssText = "background:#3a3122;color:#e8c26a;border:1px solid #8a6a22;border-radius:8px;padding:6px 14px;font:600 13px sans-serif;margin-top:8px;cursor:pointer";

    function html(h) { body.innerHTML = h; body.querySelectorAll("button").forEach(b => b.style.cssText = btnCss); }
    function showStart() {
        html('<button id="net-create">Create game</button><div style="margin:8px 0;color:#9a8756">or join a friend</div>' +
            '<input id="net-code" maxlength="5" placeholder="CODE" style="width:90px;text-align:center;font:700 18px sans-serif;text-transform:uppercase;padding:6px">' +
            '<button id="net-join">Join</button>');
        body.querySelector("#net-create").onclick = createGame;
        body.querySelector("#net-join").onclick = () => joinGame(body.querySelector("#net-code").value);
        const pre = qs.get("game"); if (pre) body.querySelector("#net-code").value = pre.toUpperCase();
    }
    function showWaiting() {
        const link = location.origin + location.pathname + "?game=" + code;
        html('<div style="font-size:30px;letter-spacing:6px;font-weight:700">' + code + '</div>' +
            '<div style="font-size:12px;margin:8px 0;word-break:break-all;color:#cdbb8a">' + link + '</div>' +
            '<button id="net-copylink">Copy invite link</button>');
        body.querySelector("#net-copylink").onclick = () => navigator.clipboard && navigator.clipboard.writeText(link).then(() => say("Link copied."));
        say("Waiting for your opponent to join…");
    }
    function showReady() {
        html('<div>Connected. Pick your deck in the deck builder, then press Ready.</div><button id="net-ready">Ready</button>');
        body.querySelector("#net-ready").onclick = ready;
        say(readyThem ? "Your opponent is ready." : "");
    }
    window.NET.openLobby = () => {
        box.style.display = "flex";
        if (conn && conn.open) showReady(); else showStart();
    };

    // --- button next to "Start PvP game" ---
    const anchor = document.getElementById("start-pvp-game");
    if (anchor) {
        const b = document.createElement("button");
        b.id = "start-online-game"; b.className = anchor.className; b.textContent = "Play online";
        // the game places each start button by its id: put this one right of "Start PvP game"
        b.style.cssText = "position:absolute;top:94%;left:54.4%;height:3.5%;font-size:.98vw;border-radius:.5vw";
        b.onclick = NET.openLobby;
        anchor.parentNode.insertBefore(b, anchor.nextSibling);
    }

    // --- connection ---
    function cleanup() { try { if (conn) conn.close(); } catch (e) { } try { if (peer) peer.destroy(); } catch (e) { } conn = peer = null; }
    function mkCode() { const a = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"; let s = ""; for (let i = 0; i < 5; i++) s += a[Math.floor(Math.random() * a.length)]; return s; }

    function createGame(attempt = 0) {
        cleanup(); role = "host"; code = mkCode(); started = false; readyMe = readyThem = false; myDeck = theirDeck = null;
        say("Connecting to the matchmaking server…");
        peer = new Peer(PREFIX + code, { debug: 0 });
        peer.on("open", () => showWaiting());
        peer.on("connection", c => { if (conn && conn.open) { c.close(); return; } wire(c); });
        peer.on("error", e => {
            if (e.type === "unavailable-id" && attempt < 4) return createGame(attempt + 1);
            say("Could not reach the matchmaking server (" + (e.type || e) + ").");
        });
    }
    function joinGame(c) {
        c = (c || "").trim().toUpperCase(); if (!c) return say("Type the 5-letter code first.");
        cleanup(); role = "guest"; code = c; started = false; readyMe = readyThem = false; myDeck = theirDeck = null;
        say("Connecting…");
        peer = new Peer({ debug: 0 });
        const timer = setTimeout(() => say("No answer. Check the code, and that the host is still waiting."), 20000);
        peer.on("open", () => { const cn = peer.connect(PREFIX + code, { serialization: "json", reliable: true }); cn.on("open", () => clearTimeout(timer)); wire(cn); });
        peer.on("error", e => { clearTimeout(timer); say(e.type === "peer-unavailable" ? "No game with that code." : "Connection problem (" + (e.type || e) + ")."); });
    }
    function wire(c) {
        conn = c;
        const opened = () => { say(""); showReady(); box.style.display = "flex"; };
        if (c.open) opened(); else c.on("open", opened);
        c.on("data", raw => { const m = unchunk(raw); if (m) onMsg(m); });
        c.on("close", () => {
            if (NET.on && !game.over) NET.banner("Your opponent disconnected.");
            else say("Your opponent left.");
            conn = null;
        });
        c.on("error", e => say("Connection error: " + (e && e.type || e)));
    }

    // --- handshake ---
    function ready() {
        try { myDeck = NET.myDeck(); } catch (e) { return say(e.message); }
        readyMe = true; sendRaw({ t: "deck", d: myDeck });
        say(readyThem ? "Starting…" : "Waiting for your opponent to press Ready…");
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
        if (m.t === "deck") { theirDeck = m.d; readyThem = true; say(readyMe ? "Starting…" : "Your opponent is ready."); tryStart(); }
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
        if (conn && conn.open) setTimeout(() => { showReady(); say("Rematch: pick a deck and press Ready."); box.style.display = "flex"; }, 400);
    }
    const origReturn = game.returnToCustomization.bind(game);
    game.returnToCustomization = function (...a) { const was = NET.on; const r = origReturn(...a); if (was) backToLobby(); return r; };
    const origRestart = game.restartGame.bind(game);
    game.restartGame = function (...a) { if (NET.on) { game.returnToCustomization(); return; } return origRestart(...a); };

    // invite link: open the lobby straight away with the code filled in
    if (qs.get("game")) {
        document.addEventListener("click", function once() {
            document.removeEventListener("click", once, true);
            setTimeout(() => { if (!conn) { box.style.display = "flex"; showStart(); } }, 1500);
        }, true);
    }
})();
