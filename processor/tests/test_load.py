import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from load import battle_rows, card_row  # noqa: E402


def test_battle_rows():
    ev = {"battle_id": "x", "battle_time": "2026-12-21T18:30:05+00:00", "type": "PvP", "draw": False,
          "players": [{"tag": "#A", "won": True, "crowns": 3, "deck_id": "d1", "cards": [{"id": i} for i in range(8)]},
                      {"tag": "#B", "won": False, "crowns": 1, "deck_id": "d2", "cards": [{"id": i} for i in range(8, 16)]}]}
    battle, players, decks = battle_rows(ev)
    assert battle[0] == "x" and len(players) == 2 and len(decks) == 16


def test_card_row():
    assert card_row({"id": 1, "name": "Hog", "elixirCost": 4, "iconUrls": {"medium": "u"}})[3:] == (4, "u")
