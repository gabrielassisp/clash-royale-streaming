"""Dashboard ao vivo: cartas, decks e ranking do Path of Legends."""
import os
from decimal import Decimal
from html import escape

import altair as alt
import pandas as pd
import psycopg
import streamlit as st

def _dsn() -> str:
    try:
        return st.secrets["PG_DSN"]  # Streamlit Community Cloud
    except Exception:
        return os.getenv("PG_DSN", "postgresql://clash:clash@localhost:5433/clash")


DSN = _dsn()
REFRESH = int(os.getenv("REFRESH_SEC", "30"))
GOLD, BLUE, GREEN, RED, MUTED = "#F5B83D", "#5B8DEF", "#3DD68C", "#F2645A", "#8A94AD"

st.set_page_config(page_title="Clash Royale ao vivo", layout="wide")

st.markdown(f"""
<style>
.block-container {{ padding-top: 2rem; max-width: 1280px; }}
h1, h2, h3 {{ letter-spacing: -0.02em; }}
.hero {{ display:flex; align-items:center; gap:14px; margin-bottom:.2rem; }}
.hero h1 {{ margin:0; font-size:2.2rem; }}
.live {{ display:inline-flex; align-items:center; gap:6px; font-size:.75rem; font-weight:700;
        color:{GREEN}; border:1px solid {GREEN}55; border-radius:999px; padding:3px 10px; }}
.live::before {{ content:""; width:7px; height:7px; border-radius:50%; background:{GREEN};
                animation:pulse 1.6s infinite; }}
@keyframes pulse {{ 0%{{opacity:1}} 50%{{opacity:.25}} 100%{{opacity:1}} }}
.sub {{ color:{MUTED}; margin-bottom:1.4rem; }}
.kpi {{ background:#172036; border:1px solid #243150; border-radius:14px; padding:16px 18px; }}
.kpi .l {{ color:{MUTED}; font-size:.8rem; text-transform:uppercase; letter-spacing:.06em; }}
.kpi .v {{ font-size:1.9rem; font-weight:700; margin-top:2px; }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(140px,1fr)); gap:12px; }}
.tile {{ background:#172036; border:1px solid #243150; border-radius:14px; padding:12px; text-align:center; }}
.tile img, .ph {{ width:72px; height:86px; object-fit:contain; }}
.ph {{ display:inline-flex; align-items:center; justify-content:center; background:#22304f;
      border-radius:10px; font-size:.7rem; color:{MUTED}; padding:4px; }}
.tile .n {{ font-weight:600; font-size:.9rem; margin-top:6px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
.tile .s {{ color:{MUTED}; font-size:.78rem; }}
.bar {{ height:5px; background:#243150; border-radius:3px; margin-top:8px; overflow:hidden; }}
.bar > div {{ height:100%; border-radius:3px; }}
.deck {{ display:flex; align-items:center; gap:18px; background:#172036; border:1px solid #243150;
        border-radius:14px; padding:10px 16px; margin-bottom:10px; }}
.deck .pos {{ font-size:1.3rem; font-weight:800; color:{GOLD}; width:38px; }}
.deck .cards {{ display:flex; gap:4px; flex:1; min-width:0; }}
.deck .cards img, .deck .cards .ph {{ width:52px; height:62px; }}
.stat {{ text-align:right; min-width:90px; }}
.stat .v {{ font-weight:700; font-size:1.15rem; }}
.stat .l {{ color:{MUTED}; font-size:.72rem; text-transform:uppercase; }}
.tgrid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(470px,1fr)); gap:10px; }}
.pill {{ display:inline-block; border-radius:999px; padding:2px 10px; font-weight:700; font-size:.95rem; }}
.podium {{ display:grid; grid-template-columns:repeat(3,1fr); gap:12px; margin-bottom:16px; }}
.pod {{ background:linear-gradient(160deg,#1d2a47,#172036); border:1px solid #2c3b60; border-radius:16px; padding:18px; }}
.pod .m {{ font-size:1.8rem; }}
.pod .n {{ font-weight:700; font-size:1.1rem; margin-top:4px; }}
.pod .c {{ color:{MUTED}; font-size:.85rem; }}
.pod .sc {{ color:{GOLD}; font-weight:800; font-size:1.4rem; margin-top:8px; }}
</style>
""", unsafe_allow_html=True)


def query(sql: str, params=None) -> pd.DataFrame:
    with psycopg.connect(DSN) as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        df = pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])
    for col in df.columns:  # NUMERIC do Postgres chega como Decimal; o gráfico precisa de float
        if df[col].map(lambda v: isinstance(v, Decimal)).any():
            df[col] = df[col].astype(float)
    return df


def fmt(n) -> str:
    return f"{int(n):,}".replace(",", ".")


def card_img(url, name="") -> str:
    if url:
        return f'<img src="{escape(url)}" title="{escape(name or "")}">'
    return f'<span class="ph">{escape(name or "?")}</span>'


def wr_color(wr) -> str:
    if wr is None or pd.isna(wr):
        return MUTED
    return GREEN if wr >= 52 else RED if wr < 48 else GOLD


def pill(wr) -> str:
    c = wr_color(wr)
    txt = "—" if wr is None or pd.isna(wr) else f"{float(wr):.1f}%"
    return f'<span class="pill" style="background:{c}22;color:{c}">{txt}</span>'


def deck_cards_html(icons, names) -> str:
    icons, names = list(icons or []), list(names or [])
    return "".join(card_img(u, n) for u, n in zip(icons, names + [""] * len(icons)))


st.markdown('<div class="hero"><h1>Clash Royale ao vivo</h1><span class="live">AO VIVO</span></div>'
            '<div class="sub">Top players do Path of Legends · API oficial → Kafka → Postgres</div>',
            unsafe_allow_html=True)

c1, c2, _ = st.columns([1, 2, 1])
hours = c1.selectbox("Janela", [1, 6, 24, 72], index=2, format_func=lambda h: f"Últimas {h} h")
min_games = c2.slider("Mínimo de partidas por deck", 5, 100, 20, step=5)

DECK_SQL = """(SELECT array_agg(c.icon_url ORDER BY c.elixir, c.name) FROM deck_cards dc JOIN cards c USING (card_id) WHERE dc.deck_id = {d}) AS icons,
              (SELECT array_agg(c.name ORDER BY c.elixir, c.name) FROM deck_cards dc JOIN cards c USING (card_id) WHERE dc.deck_id = {d}) AS names,
              (SELECT round(avg(c.elixir), 1) FROM deck_cards dc JOIN cards c USING (card_id) WHERE dc.deck_id = {d}) AS elixir"""


@st.fragment(run_every=REFRESH)
def live():
    kpi = query("""SELECT count(DISTINCT b.battle_id) AS partidas, count(DISTINCT bp.tag) AS players,
                          count(DISTINCT bp.deck_id) AS decks, max(b.battle_time) AS ultima
                   FROM battles b JOIN battle_players bp USING (battle_id)
                   WHERE b.battle_time >= now() - make_interval(secs => %s * 3600)""", (hours,)).iloc[0]
    ultima = kpi.ultima.strftime("%d/%m %H:%M") if kpi.ultima else "—"
    cols = st.columns(4)
    for col, (label, value) in zip(cols, [("Partidas", fmt(kpi.partidas)), ("Players", fmt(kpi.players)),
                                          ("Decks diferentes", fmt(kpi.decks)), ("Última partida (UTC)", ultima)]):
        col.markdown(f'<div class="kpi"><div class="l">{label}</div><div class="v">{value}</div></div>',
                     unsafe_allow_html=True)
    st.write("")

    tab_cards, tab_decks, tab_rank = st.tabs(["Cartas", "Decks", "Ranking"])

    with tab_cards:
        cards = query("SELECT * FROM card_stats(%s) LIMIT 30", (hours,))
        if cards.empty:
            st.info("Ainda sem partidas nesta janela.")
        else:
            st.subheader("Cartas mais usadas")
            top = cards.head(12)
            mx = float(top.usage_pct.max() or 1)
            tiles = "".join(
                f'<div class="tile">{card_img(r.icon_url, r.name)}<div class="n">{escape(r.name or "?")}</div>'
                f'<div class="s">{float(r.usage_pct):.1f}% dos decks · {pill(r.win_rate)}</div>'
                f'<div class="bar"><div style="width:{100 * float(r.usage_pct) / mx:.0f}%;background:{GOLD}"></div></div></div>'
                for r in top.itertuples())
            st.markdown(f'<div class="grid">{tiles}</div>', unsafe_allow_html=True)

            st.subheader("Uso × taxa de vitória")
            st.caption("Cada ponto é uma carta. À direita, mais usadas; acima, vencem mais.")
            base = alt.Chart(cards).encode(
                x=alt.X("usage_pct:Q", title="Uso (% dos decks)"),
                y=alt.Y("win_rate:Q", title="Taxa de vitória (%)", scale=alt.Scale(zero=False)),
                tooltip=[alt.Tooltip("name:N", title="Carta"), alt.Tooltip("uses:Q", title="Usos"),
                         alt.Tooltip("usage_pct:Q", title="Uso %"), alt.Tooltip("win_rate:Q", title="Vitória %")])
            pts = base.mark_circle(size=140, color=GOLD, opacity=.85, stroke="#0E1424", strokeWidth=2)
            lbl = base.mark_text(dx=10, align="left", color="#C9D1E3", fontSize=11).encode(text="name:N")
            rule = alt.Chart(pd.DataFrame({"y": [50]})).mark_rule(color=MUTED, strokeDash=[4, 4]).encode(y="y:Q")
            st.altair_chart((rule + pts + lbl).properties(height=420).configure_view(stroke=None)
                            .configure_axis(gridColor="#243150", labelColor=MUTED, titleColor=MUTED,
                                            domainColor="#243150"), use_container_width=True)

    with tab_decks:
        decks = query(f"SELECT d.deck_id, d.games, d.win_rate, {DECK_SQL.format(d='d.deck_id')} "
                      "FROM deck_stats(%s, %s) d LIMIT 12", (hours, min_games))
        st.subheader("Decks mais usados")
        if decks.empty:
            st.info("Nenhum deck com o mínimo de partidas nesta janela. Diminua o filtro ou aumente a janela.")
        html = "".join(
            f'<div class="deck"><div class="pos">#{i + 1}</div><div class="cards">{deck_cards_html(d.icons, d.names)}</div>'
            f'<div class="stat"><div class="v">{fmt(d.games)}</div><div class="l">partidas</div></div>'
            f'<div class="stat"><div class="v">{pill(d.win_rate)}</div><div class="l">vitória</div></div>'
            f'<div class="stat"><div class="v" style="color:#C77DFF">{d.elixir}</div><div class="l">elixir médio</div></div></div>'
            for i, d in enumerate(decks.itertuples()))
        st.markdown(html, unsafe_allow_html=True)

        st.subheader("Em alta na última hora")
        trend = query(f"SELECT t.share_delta, t.recent, {DECK_SQL.format(d='t.deck_id')} FROM trending_decks t LIMIT 6")
        if trend.empty:
            st.caption("Precisa de algumas horas de dados para comparar.")
        html = "".join(
            f'<div class="deck" style="flex-direction:column;align-items:flex-start;gap:8px;margin:0">'
            f'<div class="cards">{deck_cards_html(t.icons, t.names)}</div>'
            f'<div style="color:{GREEN};font-weight:700">+{t.share_delta:.2f} p.p. de participação '
            f'<span style="color:{MUTED};font-weight:400">· {fmt(t.recent)} partidas na última hora</span></div></div>'
            for t in trend.itertuples())
        st.markdown(f'<div class="tgrid">{html}</div>', unsafe_allow_html=True)

    with tab_rank:
        rank = query("SELECT rank, name, clan, score, rank_change, score_change, captured_at FROM ranking_latest LIMIT 200")
        if rank.empty:
            st.info("Ranking ainda não capturado.")
            return
        st.caption(f"Atualizado em {rank.captured_at.iloc[0]:%d/%m %H:%M} (UTC)")
        medals = ["1°", "2°", "3°"]
        pods = "".join(
            f'<div class="pod"><div class="m">{medals[i]}</div><div class="n">{escape(r.name or "?")}</div>'
            f'<div class="c">{escape(r.clan or "sem clã")}</div><div class="sc">{fmt(r.score)}</div></div>'
            for i, r in enumerate(rank.head(3).itertuples()))
        st.markdown(f'<div class="podium">{pods}</div>', unsafe_allow_html=True)

        rank["clan"] = rank.clan.fillna("—")
        rank["var"] = rank.rank_change.map(
            lambda v: "—" if pd.isna(v) or v == 0 else (f"▲ {int(v)}" if v > 0 else f"▼ {int(-v)}"))
        styled = (rank[["rank", "var", "name", "clan", "score", "score_change"]].style
                  .map(lambda v: f"color:{GREEN}" if str(v).startswith("▲") else f"color:{RED}" if str(v).startswith("▼") else "",
                       subset=["var"]))
        st.dataframe(styled, hide_index=True, height=640, use_container_width=True,
                     column_config={"rank": st.column_config.NumberColumn("#", width="small"), "var": "Variação",
                                    "name": "Player", "clan": "Clã",
                                    "score": st.column_config.NumberColumn("Pontos", format="%d"),
                                    "score_change": st.column_config.NumberColumn("Δ pontos", format="%+d")})


live()
