"""Produtor: acompanha os top players e publica partidas novas e snapshots do ranking no Kafka."""
import json
import logging
import os
import time
from collections import OrderedDict
from datetime import datetime, timezone

from confluent_kafka import Producer

from api import ClashApi
from transform import battle_event, ranking_event

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("producer")

TOKEN = os.environ["CR_TOKEN"]
BROKERS = os.getenv("KAFKA_BROKERS", "localhost:19092")
LOCATION = os.getenv("CR_LOCATION", "global")
TOP_N = int(os.getenv("TOP_N", "200"))
RANKING_EVERY = int(os.getenv("RANKING_EVERY_SEC", "600"))
RATE = float(os.getenv("API_RATE_PER_SEC", "5"))
TOPIC_BATTLES = os.getenv("TOPIC_BATTLES", "battles")
TOPIC_RANKING = os.getenv("TOPIC_RANKING", "ranking")
TOPIC_CARDS = os.getenv("TOPIC_CARDS", "cards")


class SeenIds:
    """Guarda os últimos ids publicados para não mandar a mesma partida duas vezes."""

    def __init__(self, max_size: int = 200_000):
        self.ids: OrderedDict[str, None] = OrderedDict()
        self.max_size = max_size

    def add(self, key: str) -> bool:
        if key in self.ids:
            return False
        self.ids[key] = None
        if len(self.ids) > self.max_size:
            self.ids.popitem(last=False)
        return True


def send(producer: Producer, topic: str, key: str, value: dict):
    producer.produce(topic, key=key.encode(), value=json.dumps(value, ensure_ascii=False).encode())
    producer.poll(0)


def main():
    api = ClashApi(TOKEN, rate_per_sec=RATE)
    producer = Producer({"bootstrap.servers": BROKERS, "enable.idempotence": True})
    seen = SeenIds()

    for card in api.cards():
        send(producer, TOPIC_CARDS, str(card["id"]), card)
    producer.flush()
    log.info("Cartas publicadas")

    tags: list[str] = []
    last_ranking = 0.0
    while True:
        if time.monotonic() - last_ranking > RANKING_EVERY or not tags:
            items, source = api.top_players(LOCATION, TOP_N)
            now = datetime.now(timezone.utc).isoformat()
            for row in ranking_event(items, source, now):
                send(producer, TOPIC_RANKING, row["tag"], row)
            tags = [p["tag"] for p in items]
            last_ranking = time.monotonic()
            log.info("Ranking %s: %s players", source, len(tags))
            if not tags:
                log.warning("Ranking vazio; nova tentativa em 60s")
                time.sleep(60)
                continue

        started, new = time.monotonic(), 0
        for tag in tags:
            for battle in api.battlelog(tag):
                event = battle_event(battle)
                if event and seen.add(event["battle_id"]):
                    send(producer, TOPIC_BATTLES, event["battle_id"], event)
                    new += 1
        producer.flush()
        log.info("Rodada: %s partidas novas em %.0fs", new, time.monotonic() - started)


if __name__ == "__main__":
    main()
