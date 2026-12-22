# Clash Royale ao vivo: cartas, decks e ranking em streaming

![tests](https://github.com/gabrielassisp/clash-royale-streaming/actions/workflows/tests.yml/badge.svg)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Kafka](https://img.shields.io/badge/Apache%20Kafka-KRaft-231F20?logo=apachekafka)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-dashboard-FF4B4B?logo=streamlit&logoColor=white)

Pipeline de streaming que acompanha os 200 melhores jogadores do Path of Legends, transforma cada
partida nova em evento no Kafka e mostra, em tempo quase real, quais cartas e decks estão sendo mais
usados, quais vencem mais e quem está subindo no ranking.

![Dashboard: aba Cartas](docs/img/cartas.png)

## Arquitetura

```mermaid
flowchart LR
    API["API oficial<br/>Clash Royale"] -->|ranking a cada 10 min<br/>battlelog em rodadas| P["Produtor<br/>Python"]
    P -->|battles| K[("Kafka<br/>KRaft")]
    P -->|ranking| K
    P -->|cards| K
    K --> C["Consumidor<br/>Python"]
    C -->|lotes idempotentes| DB[("PostgreSQL<br/>tabelas + funções SQL")]
    DB --> D["Dashboard<br/>Streamlit"]
```

| Etapa | O que faz |
|---|---|
| **Produtor** (`producer/`) | Busca o ranking a cada 10 min e o battlelog de cada jogador em rodadas contínuas. Descarta partidas repetidas e publica eventos JSON nos tópicos `battles`, `ranking` e `cards`. |
| **Kafka** | Fila durável entre coleta e carga: se o consumidor parar, nada se perde. 3 partições por tópico, chave = `battle_id`. |
| **Consumidor** (`processor/`) | Lê os três tópicos, grava em lotes no Postgres e só confirma o offset depois do commit no banco. Apaga a cada hora partidas mais antigas que `RETENTION_DAYS`. |
| **Postgres** (`db/init.sql`) | Modelo normalizado (partida, lados, decks, cartas, snapshots) e funções SQL com as métricas por janela de tempo. |
| **Dashboard** (`dashboard/`) | Streamlit com atualização a cada 30 s, filtros de janela e de mínimo de partidas. |

## O que o dashboard mostra

| Cartas | Decks | Ranking |
|---|---|---|
| ![Cartas](docs/img/cartas.png) | ![Decks](docs/img/decks.png) | ![Ranking](docs/img/ranking.png) |
| Mais usadas, % de uso, taxa de vitória e dispersão uso × vitória | Decks mais usados com as 8 cartas, vitória e elixir médio; decks em alta | Top 200 com pódio e subida/queda desde a última captura |

Na aba Cartas, a dispersão uso × vitória mostra de uma vez quais cartas são populares e também vencem:

![Uso × taxa de vitória](docs/img/dispersao.png)

## Decisões técnicas

**A API não tem streaming.** Não existe endpoint de partidas ao vivo. O "ao vivo" vem de consultar o
battlelog dos top jogadores em rodadas e publicar só as partidas que ainda não foram vistas.

**A mesma partida aparece duas vezes.** Se dois jogadores do top se enfrentam, a partida está no
battlelog dos dois. O `battle_id` é um hash do horário com as duas tags em ordem alfabética, então os dois
lados geram o mesmo id. O produtor descarta repetidos em memória e o banco usa `ON CONFLICT DO NOTHING`.

**Deck como entidade.** O `deck_id` é um hash dos ids das 8 cartas ordenados. O mesmo deck montado em
outra ordem conta como um só, o que permite medir uso e vitória por deck.

**Sem perda nem duplicação na carga.** O consumidor desliga o auto-commit do Kafka e só confirma o offset
depois do commit no Postgres. Se cair no meio de um lote, relê o lote, e a carga idempotente não duplica nada.

**Limite da API.** Um limitador garante no máximo `API_RATE_PER_SEC` requisições por segundo. Erros 429 e
5xx são repetidos com espera crescente; 403 (token inválido ou IP não cadastrado) interrompe na hora.

**Taxa de vitória confiável.** Decks só entram na lista de vitória com um mínimo de partidas (padrão 20),
para um deck com 2 jogos não aparecer com 100%. Empates ficam fora do cálculo.

**Ranking entre temporadas.** Se o ranking do Path of Legends vier vazio (virada de temporada), o produtor
usa o ranking por troféus.

## Modelo de dados

```mermaid
erDiagram
    battles ||--|{ battle_players : "2 lados"
    battle_players }o--|| deck_cards : "deck_id"
    deck_cards }o--|| cards : "card_id"
    battles {
        text battle_id PK
        timestamptz battle_time
        text type
        boolean draw
    }
    battle_players {
        text battle_id PK
        text tag PK
        int crowns
        boolean won
        text deck_id
    }
    deck_cards {
        text deck_id PK
        bigint card_id PK
    }
    cards {
        bigint card_id PK
        text name
        text rarity
        int elixir
        text icon_url
    }
    ranking_snapshots {
        timestamptz captured_at PK
        text tag PK
        int rank
        int score
    }
```

Exemplo de evento no tópico `battles`:

```json
{
  "battle_id": "3f9c1e0a7b2d4c5e6f70",
  "battle_time": "2026-12-22T17:30:05+00:00",
  "type": "pathOfLegend",
  "draw": false,
  "players": [
    {"tag": "#ABC123", "crowns": 3, "won": true,  "deck_id": "a1b2c3d4e5f60718", "cards": [{"id": 26000021, "name": "Hog Rider", "level": 14}, "..."]},
    {"tag": "#XYZ789", "crowns": 1, "won": false, "deck_id": "0f1e2d3c4b5a6978", "cards": ["..."]}
  ]
}
```

## Métricas em SQL

```sql
SELECT * FROM card_stats(1);        -- uso e vitória por carta na última hora
SELECT * FROM deck_stats(24, 20);   -- decks com 20+ partidas nas últimas 24 h
SELECT * FROM trending_decks;       -- maior ganho de participação: última hora vs. 24 h anteriores
SELECT * FROM ranking_latest;       -- ranking atual com variação de posição e pontos
```

## Como rodar

Pré-requisitos: Docker e uma chave da API em [developer.clashroyale.com](https://developer.clashroyale.com)
cadastrada com o IP da máquina.

```bash
cp .env.example .env                          # coloque a chave em CR_TOKEN
docker compose --profile local up -d --build  # sobe Kafka, Postgres, produtor, consumidor e dashboard
docker compose logs -f producer               # acompanhe a coleta
```

| Serviço | Endereço |
|---|---|
| Dashboard | http://localhost:8501 |
| Kafka UI | http://localhost:8080 |
| Postgres | `localhost:5433` (usuário, senha e banco: `clash`, só para uso local) |

Se alguma porta já estiver ocupada, crie um `docker-compose.override.yml` (fica fora do Git) trocando só
o lado do host, por exemplo `ports: !override ["8081:8080"]`.

### Configuração (`.env`)

| Variável | Padrão | Uso |
|---|---|---|
| `CR_TOKEN` | — | chave da API |
| `CR_LOCATION` | `global` | ranking global ou id de uma região |
| `TOP_N` | `200` | quantos jogadores acompanhar |
| `RANKING_EVERY_SEC` | `600` | intervalo de atualização do ranking |
| `API_RATE_PER_SEC` | `5` | limite de requisições por segundo |
| `PG_DSN` | Postgres local | conexão do banco (local ou Supabase) |
| `RETENTION_DAYS` | `7` | dias de partidas mantidos no banco |

## Publicação gratuita

| Parte | Onde roda |
|---|---|
| Produtor, Kafka e consumidor | máquina local (a chave da API exige IP fixo cadastrado) |
| Banco | Supabase, plano grátis |
| Dashboard | Streamlit Community Cloud, plano grátis |

1. Crie um projeto no Supabase e rode `db/init.sql` no SQL Editor.
2. No `.env`, troque `PG_DSN` pela connection string do *Session pooler* (com `?sslmode=require`) e suba sem o Postgres local: `docker compose up -d --build`.
3. No Streamlit Community Cloud, crie um app com `dashboard/app.py` e, em *Secrets*, coloque `PG_DSN = "..."`.

Para rodar tudo 24/7 de graça numa VM da Oracle Cloud, com IP fixo, veja [docs/deploy-oracle.md](docs/deploy-oracle.md).

## Testes

```bash
pip install pytest
pytest producer/tests processor/tests
```

Cobrem `battle_id` (mesma partida vista pelos dois lados), `deck_id` (ordem das cartas), vencedor e
empate, filtro de modos de jogo e a transformação para linhas do banco. Rodam no GitHub Actions a cada push.

## Estrutura

```
producer/     cliente da API, transformação em eventos e publicação no Kafka
processor/    consumidor Kafka → Postgres, com limpeza por retenção
db/           tabelas e funções de métricas
dashboard/    app Streamlit
docs/img/     prints do dashboard
```

## Limitações e próximos passos

- A coleta depende de IP fixo cadastrado na API; hoje roda em máquina local.
- Com 200 jogadores, cada rodada leva cerca de 40 s; partidas de quem joga mais de 25 vezes nesse intervalo se perdem (raro).
- Próximos passos: tópico de mensagens com erro (DLQ), métricas de atraso do consumidor no dashboard e execução numa VM com IP fixo.

---

Dados da API oficial do Clash Royale. Projeto pessoal, sem vínculo com a Supercell.
