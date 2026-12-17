"""Checks that the bot and the game page agree on compact deck links. Run:  python tests/test_decklink.py

bot/tests/decklink_fixtures.json is written by the game's own test (node tests/test_decklink.js --write):
for every faction, decks packed by decklink.js. Here the bot must read each one as the same deck and,
packing that deck again, produce exactly the same text. If the card list changed, run in the repo root:
    node tools/export_cards.js          (copies the new card list to bot/cards_index.json)
    node tests/test_decklink.js --write (writes new fixtures)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import gwentbot  # noqa: E402

ok_count = 0


def check(cond, msg):
    global ok_count
    if not cond:
        print("FAIL:", msg)
        raise SystemExit(1)
    ok_count += 1


def main():
    cards = gwentbot.Cards(os.path.join(HERE, "..", "cards_index.json"))
    with open(os.path.join(HERE, "decklink_fixtures.json"), encoding="utf-8") as fh:
        fixtures = json.load(fh)["fixtures"]
    check(len(fixtures) > 50, "fixtures are present (%d)" % len(fixtures))
    fkeys = [f[0] for f in cards.factions]
    for fx in fixtures:
        code = fx["code"]
        deck, err = gwentbot.link_decode(cards, code)
        check(err is None, "%s: the bot reads the game's link (%s) %s" % (fx["faction"], code, err or ""))
        check(fkeys[deck["faction"]] == fx["faction"] and cards.keys[deck["leader"]] == fx["leader"],
              "%s: same faction and leader" % fx["faction"])
        check([[cards.keys[i], n] for i, n in deck["cards"]] == fx["cards"], "%s: same cards and copies" % fx["faction"])
        check(gwentbot.link_encode(cards, deck) == code, "%s: the bot packs the same deck to the identical text" % fx["faction"])
        if deck["cards"]:                        # (the long code cannot hold an empty deck)
            again, _ = gwentbot.decode_deck(gwentbot.encode_deck(deck))
            check(again["cards"] == deck["cards"], "%s: the same deck also survives the long GWD1 code" % fx["faction"])

    # things the bot must refuse
    good = fixtures[0]["code"]
    for bad, why in (("", "empty"), ("2" + good[1:], "unknown version"), (good[:-2], "cut off"), (good + "AAAAAAAA", "extra text"),
                     (good[:3] + "!" + good[4:], "bad character"),
                     (good[:2] + ("B" if good[2] == "A" else "A") + good[3:], "damaged check"), ("1" + "A" * 61, "all zero bits")):
        deck, err = gwentbot.link_decode(cards, bad)
        check(deck is None and err == "er_linkbad", "refused: %s" % why)
    check(gwentbot.link_encode(cards, {"faction": 0, "leader": 0, "cards": []}) is None, "a non-leader card as leader is not packed")
    print("ALL %d CHECKS PASSED" % ok_count)


if __name__ == "__main__":
    main()
