/* Compact deck links for the Telegram bot.
 *
 * A Telegram start link ( https://t.me/<bot>?start=<text> ) carries at most 64 characters of
 * A-Z a-z 0-9 _ -, so the long GWD1 deck code (about 85 characters) does not fit. This packs a
 * deck into about 15-30 characters by working inside the faction's own card pool:
 *
 *   bits:  faction (4) | leader number (3) | check (12) | one bit per pool card (in the deck or not)
 *          | for each chosen card that allows several copies: copies - 1 (ceil(log2(max)) bits)
 *   text:  "1" (format version) + the bits written as base64url (6 bits per character)
 *
 * The pool, the leader numbers and the check are worked out from the card list itself, so the page
 * and the bot (bot/gwentbot.py: link_layout / link_decode) must use the same rules. The check
 * covers the faction, its leaders and every pool card with its copy limit; if the card list
 * changes, an old link stops matching and the bot says so instead of saving the wrong cards.
 *
 * Loaded by the page (a <script> tag, before online.js) and loadable in Node for tests.
 */
(function (root) {
    "use strict";
    var B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
    var VERSION = "1";
    var MAX_LEN = 62;                                   // 64 minus the "d_" the bot's link adds

    // Cards a faction's deck may hold, in card_dict order, plus its leaders and the check number.
    function layout(factions, card_dict, fi) {
        var fk = Object.keys(factions), ck = Object.keys(card_dict);
        var fkey = fk[fi], unavailable = factions[fkey].unavailableSpecials || [];
        var leaders = [], pool = [], h = fi;
        for (var i = 0; i < ck.length; i++) {
            var c = card_dict[ck[i]];
            if (c.row === "leader") { if (c.deck === fkey) leaders.push(i); continue; }
            var max = Number(c.count) || 0;
            if (max < 1 || unavailable.indexOf(ck[i]) >= 0) continue;
            var words = String(c.deck).split(" ");
            var inPool = c.deck === fkey || c.deck === "neutral" || c.deck === "weather" || c.deck === "special" ||
                ((words[0] === "weather" || words[0] === "special") && words.indexOf(fkey) >= 0);
            if (inPool) pool.push({ i: i, max: max });
        }
        for (var l = 0; l < leaders.length; l++) h = (h * 31 + leaders[l]) % 4096;
        for (var p = 0; p < pool.length; p++) h = (h * 31 + pool[p].i) % 4096, h = (h * 31 + pool[p].max) % 4096;
        return { leaders: leaders, pool: pool, check: h };
    }

    function widthFor(max) { var w = 0; while ((1 << w) < max) w++; return w; }   // bits to hold 0..max-1

    // deck = { faction: key, leader: key, cards: [[key, copies], ...] }  (what NET.myDeck() returns)
    // Returns the link text, or null when the deck cannot be packed (the caller then falls back to the GWD1 code).
    function encode(factions, card_dict, deck) {
        var fk = Object.keys(factions), ck = Object.keys(card_dict);
        var fi = fk.indexOf(deck.faction);
        if (fi < 0 || fi > 15) return null;
        var L = layout(factions, card_dict, fi);
        var li = L.leaders.indexOf(ck.indexOf(deck.leader));
        if (li < 0 || li > 7) return null;
        var want = {};
        for (var k = 0; k < deck.cards.length; k++) {
            var gi = ck.indexOf(deck.cards[k][0]), n = Number(deck.cards[k][1]);
            if (gi < 0 || !(n >= 1)) return null;
            want[gi] = (want[gi] || 0) + n;
        }
        var bits = [];
        function put(value, width) { for (var b = width - 1; b >= 0; b--) bits.push((value >> b) & 1); }
        put(fi, 4); put(li, 3); put(L.check, 12);
        var seen = 0, extra = [];
        for (var p = 0; p < L.pool.length; p++) {
            var n2 = want[L.pool[p].i] || 0;
            if (n2 > L.pool[p].max) return null;
            put(n2 > 0 ? 1 : 0, 1);
            if (n2 > 0) { seen += n2; if (L.pool[p].max > 1) extra.push([n2 - 1, widthFor(L.pool[p].max)]); }
        }
        for (var e = 0; e < extra.length; e++) put(extra[e][0], extra[e][1]);
        var used = {}; L.pool.forEach(function (x) { used[x.i] = 1; });
        for (var g in want) if (!used[g]) return null;     // a card this faction cannot hold
        while (bits.length % 6) bits.push(0);
        var out = VERSION;
        for (var q = 0; q < bits.length; q += 6) {
            var v = 0; for (var r = 0; r < 6; r++) v = v * 2 + bits[q + r];
            out += B64.charAt(v);
        }
        return out.length <= MAX_LEN ? out : null;
    }

    // Returns { faction, title: null, leader, cards: [[key, copies], ...] } or null when the text is not a valid link.
    function decode(factions, card_dict, text) {
        text = String(text || "");
        if (text.charAt(0) !== VERSION || text.length < 3 || text.length > MAX_LEN) return null;
        var bits = [];
        for (var i = 1; i < text.length; i++) {
            var v = B64.indexOf(text.charAt(i));
            if (v < 0) return null;
            for (var b = 5; b >= 0; b--) bits.push((v >> b) & 1);
        }
        var pos = 0;
        function take(width) {
            if (pos + width > bits.length) throw new Error("short");
            var x = 0; for (var k = 0; k < width; k++) x = x * 2 + bits[pos++];
            return x;
        }
        try {
            var fk = Object.keys(factions), ck = Object.keys(card_dict);
            var fi = take(4), li = take(3), check = take(12);
            if (fi >= fk.length) return null;
            var L = layout(factions, card_dict, fi);
            if (check !== L.check || li >= L.leaders.length) return null;
            var chosen = [];
            for (var p = 0; p < L.pool.length; p++) if (take(1)) chosen.push(L.pool[p]);
            var cards = [];
            for (var c = 0; c < chosen.length; c++) {
                var n = chosen[c].max > 1 ? take(widthFor(chosen[c].max)) + 1 : 1;
                if (n > chosen[c].max) return null;
                cards.push([ck[chosen[c].i], n]);
            }
            if (bits.length - pos >= 6) return null;       // more text than the deck needs
            while (pos < bits.length) if (bits[pos++]) return null;
            return { faction: fk[fi], title: null, leader: ck[L.leaders[li]], cards: cards };
        } catch (e) { return null; }
    }

    root.GwentDeckLink = { encode: encode, decode: decode, layout: layout, VERSION: VERSION, MAX_LEN: MAX_LEN };
})(typeof globalThis !== "undefined" ? globalThis : this);
