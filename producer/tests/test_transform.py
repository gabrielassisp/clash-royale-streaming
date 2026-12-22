import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from transform import battle_event, battle_id, deck_id, ranking_event  # noqa: E402


def cards(ids):
    return [{"id": i, "name": f"c{i}", "level": 14} for i in ids]


def battle(team_tag="#A", opp_tag="#B", tc=3, oc=1, kind="pathOfLegend"):
    return {
        "type": kind,
        "battleTime": "20261221T183005.000Z",
        "gameMode": {"name": "Ranked1v1"},
        "team": [{"tag": team_tag, "name": "a", "crowns": tc, "cards": cards(range(1, 9))}],
        "opponent": [{"tag": opp_tag, "name": "b", "crowns": oc, "cards": cards(range(11, 19))}],
    }


def test_deck_id_ignora_ordem():
    assert deck_id(cards([1, 2, 3, 4, 5, 6, 7, 8])) == deck_id(cards([8, 7, 6, 5, 4, 3, 2, 1]))


def test_deck_id_muda_com_carta_diferente():
    assert deck_id(cards(range(1, 9))) != deck_id(cards(range(2, 10)))


def test_battle_id_igual_nos_dois_battlelogs():
    visto_por_a = battle("#A", "#B")
    visto_por_b = battle("#B", "#A", tc=1, oc=3)
    assert battle_id(visto_por_a) == battle_id(visto_por_b)


def test_battle_event_vencedor_e_horario():
    ev = battle_event(battle(tc=3, oc=1))
    assert ev["players"][0]["won"] and not ev["players"][1]["won"]
    assert ev["battle_time"] == "2026-12-21T18:30:05+00:00"
    assert not ev["draw"]


def test_empate():
    ev = battle_event(battle(tc=1, oc=1))
    assert ev["draw"] and not any(p["won"] for p in ev["players"])


def test_ignora_partida_nao_competitiva():
    assert battle_event(battle(kind="clanMate")) is None


def test_ranking_usa_elo_ou_trofeus():
    rows = ranking_event([{"tag": "#A", "rank": 1, "eloRating": 3000}, {"tag": "#B", "rank": 2, "trophies": 9000}],
                         "x", "2026-12-21T00:00:00+00:00")
    assert [r["score"] for r in rows] == [3000, 9000]
