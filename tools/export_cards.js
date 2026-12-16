// Writes bot/cards_index.json: the card and faction lists the Telegram bot uses to turn the short ids in a
// result link back into names. Run from the repo root after cards.js / factions.js change:  node tools/export_cards.js
const fs = require("fs"), vm = require("vm");
const ctx = { window: {}, console, Math }; vm.createContext(ctx);
for (const f of ["cards.js", "abilities.js", "factions.js"]) vm.runInContext(fs.readFileSync(f, "utf8") + "\n;", ctx, { filename: f });
const keys = Object.keys(ctx.card_dict);          // same order the game page uses (position = id)
const cards = {};
for (const k of keys) { const c = ctx.card_dict[k]; cards[k] = [c.name, c.deck, c.strength === "" ? 0 : Number(c.strength), c.row, Number(c.count) || 0, c.ability || ""]; }
const facs = Object.keys(ctx.factions).map(k => [k, ctx.factions[k].name, ctx.factions[k].unavailableSpecials || []]);
fs.writeFileSync("bot/cards_index.json", JSON.stringify({ keys, cards, factions: facs }));
console.log("cards:", keys.length, "factions:", facs.length);
