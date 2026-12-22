"""Consumidor: lê battles, ranking e cards do Kafka e grava no Postgres em lotes, sem duplicar."""
import json
import logging
import os
import time

import psycopg
from confluent_kafka import Consumer

from load import battle_rows, card_row, ranking_row

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("processor")

BROKERS = os.getenv("KAFKA_BROKERS", "localhost:19092")
DSN = os.getenv("PG_DSN", "postgresql://clash:clash@localhost:5433/clash")
BATCH = int(os.getenv("BATCH_SIZE", "500"))
FLUSH_SEC = float(os.getenv("FLUSH_SEC", "5"))
RETENTION_DAYS = int(os.getenv("RETENTION_DAYS", "7"))
CLEANUP_EVERY = 3600  # segundos

SQL = {
    "card": """INSERT INTO cards VALUES (%s,%s,%s,%s,%s)
               ON CONFLICT (card_id) DO UPDATE SET name=EXCLUDED.name, rarity=EXCLUDED.rarity,
               elixir=EXCLUDED.elixir, icon_url=EXCLUDED.icon_url""",
    "battle": "INSERT INTO battles (battle_id,battle_time,type,game_mode,draw) VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
    "player": "INSERT INTO battle_players VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
    "deck": "INSERT INTO deck_cards VALUES (%s,%s) ON CONFLICT DO NOTHING",
    "ranking": "INSERT INTO ranking_snapshots VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
}


def flush(conn, buf: dict) -> int:
    with conn.cursor() as cur:
        for kind in ("card", "battle", "player", "deck", "ranking"):  # partidas antes dos lados (chave estrangeira)
            if buf[kind]:
                cur.executemany(SQL[kind], buf[kind])
    conn.commit()
    n = len(buf["battle"])
    for v in buf.values():
        v.clear()
    return n


def cleanup(conn):
    """Mantém o banco pequeno (plano grátis): apaga partidas e snapshots antigos e decks órfãos."""
    with conn.cursor() as cur:
        cur.execute("DELETE FROM battles WHERE battle_time < now() - make_interval(days => %s)", (RETENTION_DAYS,))
        b = cur.rowcount
        cur.execute("DELETE FROM ranking_snapshots WHERE captured_at < now() - make_interval(days => %s)", (RETENTION_DAYS,))
        cur.execute("DELETE FROM deck_cards dc WHERE NOT EXISTS (SELECT 1 FROM battle_players bp WHERE bp.deck_id = dc.deck_id)")
    conn.commit()
    log.info("Limpeza: %s partidas com mais de %s dias removidas", b, RETENTION_DAYS)


def main():
    consumer = Consumer({
        "bootstrap.servers": BROKERS,
        "group.id": "postgres-loader",
        "auto.offset.reset": "earliest",
        "enable.auto.commit": False,  # só confirma o offset depois de gravar no banco
    })
    consumer.subscribe(["cards", "battles", "ranking"])
    conn = psycopg.connect(DSN)
    buf = {k: [] for k in SQL}
    pending, last_flush, last_cleanup = 0, time.monotonic(), 0.0

    while True:
        msg = consumer.poll(1.0)
        if msg is not None and not msg.error():
            data = json.loads(msg.value())
            topic = msg.topic()
            if topic == "cards":
                buf["card"].append(card_row(data))
            elif topic == "ranking":
                buf["ranking"].append(ranking_row(data))
            else:
                b, players, decks = battle_rows(data)
                buf["battle"].append(b)
                buf["player"].extend(players)
                buf["deck"].extend(decks)
            pending += 1
        elif msg is not None:
            log.warning("Erro do Kafka: %s", msg.error())

        if pending and (pending >= BATCH or time.monotonic() - last_flush > FLUSH_SEC):
            n = flush(conn, buf)
            consumer.commit(asynchronous=False)
            log.info("Gravadas %s mensagens (%s partidas)", pending, n)
            pending, last_flush = 0, time.monotonic()

        if time.monotonic() - last_cleanup > CLEANUP_EVERY:
            cleanup(conn)
            last_cleanup = time.monotonic()


if __name__ == "__main__":
    main()
