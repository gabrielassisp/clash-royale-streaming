"""Transforma mensagens do Kafka em linhas para o Postgres (funções puras)."""


def card_row(card: dict) -> tuple:
    return (card["id"], card["name"], card.get("rarity"), card.get("elixirCost"),
            (card.get("iconUrls") or {}).get("medium"))


def battle_rows(ev: dict) -> tuple[tuple, list[tuple], list[tuple]]:
    battle = (ev["battle_id"], ev["battle_time"], ev.get("type"), ev.get("game_mode"), ev.get("draw", False))
    players, decks = [], set()
    for p in ev["players"]:
        players.append((ev["battle_id"], p["tag"], p.get("name"), p.get("crowns"), p.get("won"), p.get("deck_id")))
        if p.get("deck_id"):
            for c in p.get("cards", []):
                decks.add((p["deck_id"], c["id"]))
    return battle, players, sorted(decks)


def ranking_row(r: dict) -> tuple:
    return (r["captured_at"], r["tag"], r.get("name"), r.get("rank"), r.get("score"), r.get("clan"), r.get("source"))
