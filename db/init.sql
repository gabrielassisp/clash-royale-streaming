-- Cartas (catálogo)
CREATE TABLE IF NOT EXISTS cards (
    card_id     BIGINT PRIMARY KEY,
    name        TEXT NOT NULL,
    rarity      TEXT,
    elixir      INT,
    icon_url    TEXT
);

-- Uma linha por partida
CREATE TABLE IF NOT EXISTS battles (
    battle_id   TEXT PRIMARY KEY,
    battle_time TIMESTAMPTZ NOT NULL,
    type        TEXT,
    game_mode   TEXT,
    draw        BOOLEAN,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_battles_time ON battles (battle_time);

-- Um lado da partida por linha (2 por partida)
CREATE TABLE IF NOT EXISTS battle_players (
    battle_id   TEXT REFERENCES battles ON DELETE CASCADE,
    tag         TEXT,
    name        TEXT,
    crowns      INT,
    won         BOOLEAN,
    deck_id     TEXT,
    PRIMARY KEY (battle_id, tag)
);
CREATE INDEX IF NOT EXISTS ix_bp_deck ON battle_players (deck_id);

-- Composição de cada deck (8 linhas por deck)
CREATE TABLE IF NOT EXISTS deck_cards (
    deck_id     TEXT,
    card_id     BIGINT,
    PRIMARY KEY (deck_id, card_id)
);

-- Snapshots do ranking (histórico)
CREATE TABLE IF NOT EXISTS ranking_snapshots (
    captured_at TIMESTAMPTZ,
    tag         TEXT,
    name        TEXT,
    rank        INT,
    score       INT,
    clan        TEXT,
    source      TEXT,
    PRIMARY KEY (captured_at, tag)
);

-- ===== Métricas (janela = últimas N horas, parâmetro via função) =====

-- Uso e taxa de vitória por carta
CREATE OR REPLACE FUNCTION card_stats(hours NUMERIC)
RETURNS TABLE (card_id BIGINT, name TEXT, icon_url TEXT, uses BIGINT, usage_pct NUMERIC, win_rate NUMERIC)
LANGUAGE sql STABLE AS $$
    WITH bp AS (
        SELECT p.*, b.draw FROM battle_players p
        JOIN battles b USING (battle_id)
        WHERE b.battle_time >= now() - make_interval(secs => hours * 3600)
    ), total AS (SELECT count(*) AS n FROM bp)
    SELECT dc.card_id, c.name, c.icon_url,
           count(*) AS uses,
           round(100.0 * count(*) / NULLIF((SELECT n FROM total), 0), 2) AS usage_pct,
           round(100.0 * avg(CASE WHEN bp.draw THEN NULL WHEN bp.won THEN 1 ELSE 0 END), 2) AS win_rate
    FROM bp
    JOIN deck_cards dc USING (deck_id)
    LEFT JOIN cards c USING (card_id)
    GROUP BY dc.card_id, c.name, c.icon_url
    ORDER BY uses DESC
$$;

-- Decks mais usados, com taxa de vitória (mínimo de partidas)
CREATE OR REPLACE FUNCTION deck_stats(hours NUMERIC, min_games INT DEFAULT 20)
RETURNS TABLE (deck_id TEXT, games BIGINT, win_rate NUMERIC, cards TEXT[])
LANGUAGE sql STABLE AS $$
    SELECT bp.deck_id, count(*) AS games,
           round(100.0 * avg(CASE WHEN b.draw THEN NULL WHEN bp.won THEN 1 ELSE 0 END), 2),
           (SELECT array_agg(c.name ORDER BY c.elixir, c.name)
              FROM deck_cards dc LEFT JOIN cards c USING (card_id)
             WHERE dc.deck_id = bp.deck_id)
    FROM battle_players bp
    JOIN battles b USING (battle_id)
    WHERE b.battle_time >= now() - make_interval(secs => hours * 3600)
      AND bp.deck_id IS NOT NULL
    GROUP BY bp.deck_id
    HAVING count(*) >= min_games
    ORDER BY games DESC
$$;

-- Decks em alta: participação na última hora vs. nas 24 h anteriores
CREATE OR REPLACE VIEW trending_decks AS
WITH w AS (
    SELECT bp.deck_id,
           count(*) FILTER (WHERE b.battle_time >= now() - interval '1 hour') AS recent,
           count(*) FILTER (WHERE b.battle_time <  now() - interval '1 hour') AS base
    FROM battle_players bp JOIN battles b USING (battle_id)
    WHERE b.battle_time >= now() - interval '25 hours' AND bp.deck_id IS NOT NULL
    GROUP BY bp.deck_id
), t AS (SELECT sum(recent) AS tr, sum(base) AS tb FROM w)
SELECT w.deck_id, w.recent, w.base,
       round(100.0 * w.recent / NULLIF(t.tr, 0), 2) AS share_recent,
       round(100.0 * w.base   / NULLIF(t.tb, 0), 2) AS share_base,
       round(100.0 * w.recent / NULLIF(t.tr, 0) - 100.0 * w.base / NULLIF(t.tb, 0), 2) AS share_delta
FROM w, t
WHERE w.recent >= 5
ORDER BY share_delta DESC;

-- Ranking atual com variação desde o snapshot anterior
CREATE OR REPLACE VIEW ranking_latest AS
WITH s AS (SELECT DISTINCT captured_at FROM ranking_snapshots ORDER BY captured_at DESC LIMIT 2),
     cur AS (SELECT * FROM ranking_snapshots WHERE captured_at = (SELECT max(captured_at) FROM s)),
     prev AS (SELECT * FROM ranking_snapshots WHERE captured_at = (SELECT min(captured_at) FROM s)
              AND (SELECT count(*) FROM s) = 2)
SELECT cur.rank, cur.tag, cur.name, cur.clan, cur.score,
       prev.rank - cur.rank AS rank_change,
       cur.score - prev.score AS score_change,
       cur.captured_at
FROM cur LEFT JOIN prev USING (tag)
ORDER BY cur.rank;
