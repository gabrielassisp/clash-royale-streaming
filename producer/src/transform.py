"""Funções puras: transformam a resposta da API em eventos. Sem rede, fáceis de testar."""
import hashlib
from datetime import datetime, timezone

# Tipos de partida que entram nas métricas (1x1 competitivo)
COMPETITIVE_TYPES = {"pathOfLegend", "PvP"}


def deck_id(cards: list[dict]) -> str:
    """Mesmas 8 cartas, em qualquer ordem, geram sempre o mesmo id."""
    ids = sorted(str(c["id"]) for c in cards)
    return hashlib.sha1("-".join(ids).encode()).hexdigest()[:16]


def battle_id(battle: dict) -> str:
    """A mesma partida aparece no battlelog dos dois players: o id usa o horário e as tags ordenadas."""
    tags = sorted([battle["team"][0]["tag"], battle["opponent"][0]["tag"]])
    raw = f'{battle["battleTime"]}|{tags[0]}|{tags[1]}'
    return hashlib.sha1(raw.encode()).hexdigest()[:20]


def parse_battle_time(value: str) -> str:
    """'20261221T183005.000Z' -> ISO 8601 em UTC."""
    dt = datetime.strptime(value, "%Y%m%dT%H%M%S.%fZ").replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _side(player: dict, won: bool) -> dict:
    cards = player.get("cards", [])
    return {
        "tag": player["tag"],
        "name": player.get("name"),
        "crowns": player.get("crowns", 0),
        "won": won,
        "deck_id": deck_id(cards) if len(cards) == 8 else None,
        "cards": [{"id": c["id"], "name": c.get("name"), "level": c.get("level")} for c in cards],
    }


def battle_event(battle: dict) -> dict | None:
    """Converte uma partida do battlelog em evento; devolve None se não for 1x1 competitivo."""
    if battle.get("type") not in COMPETITIVE_TYPES:
        return None
    if len(battle.get("team", [])) != 1 or len(battle.get("opponent", [])) != 1:
        return None
    team, opp = battle["team"][0], battle["opponent"][0]
    tc, oc = team.get("crowns", 0), opp.get("crowns", 0)
    return {
        "battle_id": battle_id(battle),
        "battle_time": parse_battle_time(battle["battleTime"]),
        "type": battle["type"],
        "game_mode": battle.get("gameMode", {}).get("name"),
        "draw": tc == oc,
        "players": [_side(team, tc > oc), _side(opp, oc > tc)],
    }


def ranking_event(items: list[dict], source: str, captured_at: str) -> list[dict]:
    """Uma linha por player, todas com o mesmo instante de captura (snapshot)."""
    return [
        {
            "captured_at": captured_at,
            "source": source,
            "tag": p["tag"],
            "name": p.get("name"),
            "rank": p.get("rank"),
            "score": p.get("eloRating", p.get("trophies")),
            "clan": (p.get("clan") or {}).get("name"),
        }
        for p in items
    ]
