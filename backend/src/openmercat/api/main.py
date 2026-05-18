import logging
from collections import defaultdict, deque
from datetime import date, datetime
from html import escape
from pathlib import Path
from time import monotonic, perf_counter
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field, field_validator

from openmercat.db import connect, get_db_time_ms, reset_db_time_ms, restore_db_time_ms
from openmercat.settings import settings
from openmercat.valuation.curated import CURATED_SEASON, ensure_curated_templates
from openmercat.valuation.engine import (
    TemplateInput,
    create_template_and_compute,
    ensure_template_values,
    history_for_template,
    preview_ranking_for_weights,
    ranking_for_template,
)

app = FastAPI(title="OpenMercat API", version="0.1.0")
logger = logging.getLogger("openmercat.api")


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    db_time_token = reset_db_time_ms()
    started_at = perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        elapsed_ms = (perf_counter() - started_at) * 1000
        db_time_ms = get_db_time_ms()
        restore_db_time_ms(db_time_token)
        logger.exception(
            "request_error method=%s path=%s elapsed_ms=%.2f db_ms=%.2f",
            request.method,
            request.url.path,
            elapsed_ms,
            db_time_ms,
        )
        raise
    elapsed_ms = (perf_counter() - started_at) * 1000
    db_time_ms = get_db_time_ms()
    restore_db_time_ms(db_time_token)
    if elapsed_ms >= settings.slow_request_ms:
        logger.info(
            "slow_request method=%s path=%s status=%s elapsed_ms=%.2f db_ms=%.2f",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
            db_time_ms,
        )
    response.headers.setdefault(
        "Server-Timing",
        f"app;dur={elapsed_ms:.2f}, db;dur={db_time_ms:.2f}",
    )
    response.headers.setdefault("X-Process-Time-Ms", f"{elapsed_ms:.2f}")
    response.headers.setdefault("X-DB-Time-Ms", f"{db_time_ms:.2f}")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' https: data:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; connect-src 'self'; frame-ancestors 'none'",
    )
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response


CRAWLER_USER_AGENTS = (
    "Twitterbot",
    "facebookexternalhit",
    "WhatsApp",
    "Slackbot",
    "LinkedInBot",
    "Discordbot",
    "TelegramBot",
)

MAX_RANKING_LIMIT = 200
MAX_SEARCH_LENGTH = 80
RATE_LIMIT_WINDOW_SECONDS = 60
RATE_LIMIT_MAX_REQUESTS = 120
_rate_limit_hits: dict[str, deque[float]] = defaultdict(deque)
_curated_refresh_at_by_season: dict[str, float] = {}


class TemplateCreateRequest(BaseModel):
    name: str = Field(default="FWD xG goals minutes", min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    season: str = "2025-26"
    position: str | None = "FWD"
    league_slug: str | None = None
    weights: dict[str, float] = Field(
        default_factory=lambda: {"xg": 0.5, "goals": 0.3, "minutes": 0.2}
    )
    filters: dict = Field(default_factory=dict)
    is_public: bool = False

    @field_validator("position")
    @classmethod
    def validate_position(cls, value: str | None) -> str | None:
        if value not in {None, "GK", "DEF", "MID", "FWD"}:
            raise ValueError("position must be one of GK, DEF, MID, FWD")
        return value

    @field_validator("season")
    @classmethod
    def validate_season(cls, value: str) -> str:
        if len(value) > 20:
            raise ValueError("season is too long")
        return value

    @field_validator("league_slug")
    @classmethod
    def validate_league_slug(cls, value: str | None) -> str | None:
        if value is not None and len(value) > 80:
            raise ValueError("league_slug is too long")
        return value

    @field_validator("filters")
    @classmethod
    def validate_filters(cls, value: dict) -> dict:
        unknown_filters = sorted(set(value) - {"max_age"})
        if unknown_filters:
            raise ValueError(f"unknown filters: {', '.join(unknown_filters)}")
        if value.get("max_age") is not None:
            max_age = value["max_age"]
            if not isinstance(max_age, int) or max_age < 15 or max_age > 45:
                raise ValueError("max_age must be an integer between 15 and 45")
        return value


class RankingPreviewRequest(TemplateCreateRequest):
    q: str | None = Field(default=None, max_length=MAX_SEARCH_LENGTH)
    limit: int = Field(default=50, ge=1, le=MAX_RANKING_LIMIT)


class TemplateCreateResponse(BaseModel):
    template_id: str
    computed_count: int


class TemplateReadResponse(BaseModel):
    id: str
    name: str
    description: str | None = None
    position: str | None
    weights: dict
    filters: dict = Field(default_factory=dict)
    is_public: bool
    is_curated: bool = False


class CuratedTopPlayer(BaseModel):
    id: str
    name: str
    team_name: str | None
    value: float


class CuratedTemplateResponse(TemplateReadResponse):
    top_players: list[CuratedTopPlayer]


class PlayerExplanation(BaseModel):
    summary: str
    drivers: list[dict]
    penalties: list[str]


class PlayerTrend(BaseModel):
    direction: str
    values_by_season: dict[str, float]
    minutes_by_season: dict[str, int | None]


class PlayerMarketReading(BaseModel):
    label: str
    summary: str
    notes: list[str]


class PlayerRankingRow(BaseModel):
    id: str
    name: str
    position: str | None
    position_detail: str | None
    age: int | None = None
    team_name: str | None
    league_name: str | None
    season: str
    value: float
    goals: int | None
    assists: int | None
    minutes: int | None
    xg: float | None
    xa: float | None
    metrics: dict
    metrics_normalized: dict
    stats_source: str | None = None
    stats_fetched_at: datetime | None = None
    om_value_eur: int | None = None
    tm_value_eur: int | None = None
    tm_value_date: date | None = None
    tm_fetched_at: datetime | None = None
    tm_delta_eur: int | None = None
    explanation: PlayerExplanation
    confidence_label: str
    confidence_reasons: list[str]
    trend: PlayerTrend
    market_reading: PlayerMarketReading


class PlayerHistoryRow(BaseModel):
    season: str
    value: float
    metrics: dict | None
    metrics_normalized: dict | None


METRIC_LABELS = {
    "xg": "xG",
    "goals": "goles",
    "assists": "asistencias",
    "xa": "xA",
    "xg_chain": "xGChain",
    "xg_buildup": "xGBuildup",
    "minutes": "minutos",
    "shots": "tiros",
    "key_passes": "pases clave",
    "npg": "goles no penalti",
    "npxg": "npxG",
    "save_percent": "save %",
    "goals_prevented": "goles evitados",
    "clean_sheets": "porterias a cero",
    "rating": "rating",
}


def rate_limit(request: Request) -> None:
    client = request.client.host if request.client else "unknown"
    route = request.scope.get("path", "")
    key = f"{client}:{route}"
    now = monotonic()
    hits = _rate_limit_hits[key]
    while hits and now - hits[0] > RATE_LIMIT_WINDOW_SECONDS:
        hits.popleft()
    if len(hits) >= RATE_LIMIT_MAX_REQUESTS:
        raise HTTPException(status_code=429, detail="Too many requests")
    hits.append(now)


def ensure_curated_templates_if_due(conn, season: str) -> None:
    now = monotonic()
    last_refresh_at = _curated_refresh_at_by_season.get(season)
    if (
        last_refresh_at is not None
        and now - last_refresh_at < settings.curated_refresh_ttl_seconds
    ):
        return
    ensure_curated_templates(conn, season)
    _curated_refresh_at_by_season[season] = now


def round_market_value(value: int | float) -> int:
    if value >= 1_000_000:
        return int(round(value / 100_000) * 100_000)
    if value >= 100_000:
        return int(round(value / 50_000) * 50_000)
    return int(round(value))


def trend_direction(values_by_season: dict[str, float], current_season: str) -> str:
    seasons = sorted(values_by_season)
    if current_season not in values_by_season or len(seasons) < 2:
        return "insufficient"
    current_index = seasons.index(current_season)
    if current_index == 0:
        return "insufficient"
    previous = values_by_season[seasons[current_index - 1]]
    current = values_by_season[current_season]
    delta = current - previous
    if delta >= 5:
        return "up"
    if delta <= -5:
        return "down"
    return "flat"


def trend_multiplier(direction: str, age: int | None) -> float:
    if direction == "up":
        return 1.12 if age is not None and age <= 24 else 1.05
    if direction == "down":
        return 0.85 if age is not None and age >= 30 else 0.92
    return 1.0


def position_market_multiplier(position: str | None) -> float:
    if position == "GK":
        return 0.72
    if position == "DEF":
        return 0.84
    if position == "MID":
        return 0.94
    return 1.0


def build_trends(
    conn,
    template_id: str,
    current_season: str,
    player_ids: list[str] | None = None,
) -> dict[str, PlayerTrend]:
    player_filter = ""
    params: list[object] = [template_id]
    if player_ids:
        player_filter = "AND cv.player_id = ANY(%s::uuid[])"
        params.append(player_ids)
    rows = conn.execute(
        f"""
        SELECT
          cv.player_id,
          cv.season,
          cv.value,
          ps.minutes
        FROM computed_values cv
        LEFT JOIN LATERAL (
          SELECT minutes
          FROM player_stats
          WHERE player_id = cv.player_id
            AND season = cv.season
          ORDER BY fetched_at DESC, minutes DESC NULLS LAST
          LIMIT 1
        ) ps ON true
        WHERE cv.template_id = %s
          {player_filter}
        """,
        tuple(params),
    ).fetchall()
    grouped: dict[str, dict[str, dict]] = {}
    for row in rows:
        player_id = str(row["player_id"])
        grouped.setdefault(player_id, {})[row["season"]] = {
            "value": float(row["value"]),
            "minutes": row["minutes"],
        }

    trends = {}
    for player_id, seasons in grouped.items():
        values = {season: data["value"] for season, data in seasons.items()}
        minutes = {season: data["minutes"] for season, data in seasons.items()}
        trends[player_id] = PlayerTrend(
            direction=trend_direction(values, current_season),
            values_by_season=values,
            minutes_by_season=minutes,
        )
    return trends


def confidence_for_row(row: dict, trend: PlayerTrend) -> tuple[str, list[str]]:
    reasons = []
    minutes = row["minutes"] or 0
    if minutes < 500:
        reasons.append("muestra de minutos baja")
    elif minutes < 1200:
        reasons.append("minutos moderados")
    if row["tm_value_eur"] is None:
        reasons.append("sin valor TM importado todavia")
    if not row["team_name"] or not row["league_name"]:
        reasons.append("equipo o liga incompletos")
    if trend.direction == "insufficient":
        reasons.append("sin tendencia suficiente")

    if minutes < 500 or not row["team_name"] or not row["league_name"]:
        return "Baja", reasons
    if reasons:
        return "Media", reasons
    return "Alta", ["datos recientes, minutos y TM disponibles"]


def explanation_for_row(
    row: dict,
    weights: dict[str, float],
    trend: PlayerTrend,
    confidence_reasons: list[str],
) -> PlayerExplanation:
    impacts = []
    normalized = row["metrics_normalized"] or {}
    for metric, weight in weights.items():
        value = normalized.get(metric)
        if isinstance(value, int | float):
            impacts.append(
                {
                    "metric": metric,
                    "label": METRIC_LABELS.get(metric, metric),
                    "percentile": round(float(value), 1),
                    "weight": round(float(weight), 3),
                    "impact": round(float(value) * float(weight), 2),
                }
            )
    drivers = sorted(impacts, key=lambda item: item["impact"], reverse=True)[:3]
    penalties = []
    age = row["age"]
    if age is not None and age >= 31:
        penalties.append(f"edad {age}: descuento de mercado")
    if trend.direction == "down":
        penalties.append("tendencia reciente a la baja")
    elif trend.direction == "up":
        penalties.append("tendencia reciente al alza")
    penalties.extend(confidence_reasons[:2])

    driver_text = (
        ", ".join(driver["label"] for driver in drivers[:2])
        or "pocas metricas disponibles"
    )
    if trend.direction == "up":
        trend_text = " y viene subiendo"
    elif trend.direction == "down":
        trend_text = " pero viene bajando"
    else:
        trend_text = ""
    summary = f"Destaca por {driver_text}{trend_text}."
    return PlayerExplanation(summary=summary, drivers=drivers, penalties=penalties)


def market_reading_for_row(
    row: dict,
    om_value_eur: int | None,
    tm_delta_eur: int | None,
    trend: PlayerTrend,
) -> PlayerMarketReading:
    notes = []
    age = row["age"]
    if age is None:
        notes.append("sin edad fiable: no se aplica lectura fina de curva de mercado")
    elif age <= 23:
        notes.append("edad de reventa: prima de potencial")
    elif age >= 31:
        notes.append(f"{age} anos: descuento fuerte por riesgo de depreciacion")
    elif age >= 28:
        notes.append(f"{age} anos: descuento moderado por curva de edad")
    else:
        notes.append("edad en zona prime")

    if trend.direction == "up":
        notes.append("tendencia deportiva reciente positiva")
    elif trend.direction == "down":
        notes.append("tendencia deportiva reciente negativa")
    elif trend.direction == "insufficient":
        notes.append("sin muestra multi-temporada suficiente")

    if row["tm_value_eur"] is None:
        return PlayerMarketReading(
            label="Sin TM",
            summary="Aun no hay valor Transfermarkt importado para comparar.",
            notes=notes,
        )
    if om_value_eur is None or tm_delta_eur is None:
        return PlayerMarketReading(
            label="Sin lectura",
            summary="Faltan datos para comparar el valor OM con Transfermarkt.",
            notes=notes,
        )

    absolute_gap = abs(tm_delta_eur)
    if absolute_gap < 2_000_000:
        label = "En precio"
        summary = "OM y Transfermarkt estan practicamente alineados."
    elif tm_delta_eur > 0:
        label = "Oportunidad"
        summary = (
            "OM lo estima por encima de Transfermarkt segun este template: puede estar "
            "infravalorado para este perfil concreto."
        )
    else:
        label = "Caro"
        summary = (
            "Transfermarkt esta por encima del valor OM para este template: el precio "
            "parece exigente para lo que ponderas aqui."
        )

    notes.append("Valor OM no es precio de mercado: es una estimacion relativa al perfil elegido")
    return PlayerMarketReading(label=label, summary=summary, notes=notes)


def build_player_ranking_response(
    rows: list[dict],
    template_weights: dict[str, float],
    trends: dict[str, PlayerTrend],
    season: str,
    include_trend_history: bool = False,
) -> list[PlayerRankingRow]:
    response = []
    for row in rows:
        player_id = str(row["id"])
        trend = trends.get(
            player_id,
            PlayerTrend(
                direction="insufficient",
                values_by_season={season: float(row["value"])},
                minutes_by_season={season: row["minutes"]},
            ),
        )
        response_trend = trend
        if not include_trend_history:
            response_trend = PlayerTrend(
                direction=trend.direction,
                values_by_season={},
                minutes_by_season={},
            )
        multiplier = trend_multiplier(trend.direction, row["age"]) * position_market_multiplier(
            row["position"]
        )
        om_value_eur = (
            round_market_value(int(row["om_value_eur"]) * multiplier)
            if row["om_value_eur"] is not None
            else None
        )
        tm_delta_eur = (
            om_value_eur - int(row["tm_value_eur"])
            if om_value_eur is not None and row["tm_value_eur"] is not None
            else None
        )
        confidence_label, confidence_reasons = confidence_for_row(row, trend)
        explanation = explanation_for_row(row, template_weights, trend, confidence_reasons)
        market_reading = market_reading_for_row(row, om_value_eur, tm_delta_eur, trend)
        response.append(
            PlayerRankingRow(
                id=str(row["id"]),
                name=row["name"],
                position=row["position"],
                position_detail=row["position_detail"],
                age=row["age"],
                team_name=row["team_name"],
                league_name=row["league_name"],
                season=row["season"],
                value=float(row["value"]),
                goals=row["goals"],
                assists=row["assists"],
                minutes=row["minutes"],
                xg=float(row["xg"]) if row["xg"] is not None else None,
                xa=float(row["xa"]) if row["xa"] is not None else None,
                metrics=row["metrics"],
                metrics_normalized=row["metrics_normalized"],
                stats_source=row["stats_source"],
                stats_fetched_at=row["stats_fetched_at"],
                om_value_eur=om_value_eur,
                tm_value_eur=row["tm_value_eur"],
                tm_value_date=row["tm_value_date"],
                tm_fetched_at=row["tm_fetched_at"],
                tm_delta_eur=tm_delta_eur,
                explanation=explanation,
                confidence_label=confidence_label,
                confidence_reasons=confidence_reasons,
                trend=response_trend,
                market_reading=market_reading,
            )
        )
    return response


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, str]:
    with connect() as conn:
        conn.execute("SELECT 1").fetchone()
    return {"status": "ready"}


@app.get("/players/count")
def players_count() -> dict[str, int]:
    with connect() as conn:
        row = conn.execute("SELECT count(*) AS count FROM players").fetchone()
    return {"count": int(row["count"])}


@app.get("/seasons")
def seasons() -> list[str]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT season
            FROM player_stats
            ORDER BY season DESC
            """
        ).fetchall()
    return [row["season"] for row in rows]


@app.post("/templates", dependencies=[Depends(rate_limit)])
def create_template(request: TemplateCreateRequest) -> TemplateCreateResponse:
    with connect() as conn:
        try:
            result = create_template_and_compute(
                conn,
                TemplateInput(
                    name=request.name,
                    description=request.description,
                    season=request.season,
                    position=request.position,
                    league_slug=request.league_slug,
                    weights=request.weights,
                    filters=request.filters,
                    is_public=request.is_public,
                ),
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    return TemplateCreateResponse(
        template_id=result.template_id,
        computed_count=result.computed_count,
    )


@app.post("/rankings/preview", dependencies=[Depends(rate_limit)])
def preview_ranking(request: RankingPreviewRequest) -> list[PlayerRankingRow]:
    with connect() as conn:
        try:
            rows = preview_ranking_for_weights(
                conn,
                season=request.season,
                position=request.position,
                league_slug=request.league_slug,
                weights=request.weights,
                filters=request.filters,
                query=request.q.strip() if request.q else None,
                limit=request.limit,
            )
            response = build_player_ranking_response(rows, request.weights, {}, request.season)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    return response


@app.get("/templates/curated", response_model=list[CuratedTemplateResponse])
def curated_templates(
    season: str = CURATED_SEASON,
    league_slug: str | None = None,
) -> list[CuratedTemplateResponse]:
    with connect() as conn:
        ensure_curated_templates_if_due(conn, season)
        rows = conn.execute(
            """
            SELECT id, name, description, position, weights, filters, is_public, is_curated
            FROM user_templates
            WHERE is_public = true
              AND is_curated = true
            ORDER BY CASE id::text
              WHEN '11111111-1111-4111-8111-111111111111' THEN 1
              WHEN '22222222-2222-4222-8222-222222222222' THEN 2
              WHEN '33333333-3333-4333-8333-333333333333' THEN 3
              WHEN '44444444-4444-4444-8444-444444444444' THEN 4
              WHEN '55555555-5555-4555-8555-555555555555' THEN 5
              WHEN '66666666-6666-4666-8666-666666666666' THEN 6
              ELSE 99
            END
            """
        ).fetchall()
        top_by_template = {
            str(row["id"]): ranking_for_template(
                conn,
                template_id=str(row["id"]),
                season=season,
                league_slug=league_slug,
                limit=3,
            )
            for row in rows
        }
    return [
        CuratedTemplateResponse(
            id=str(row["id"]),
            name=row["name"],
            description=row["description"],
            position=row["position"],
            weights=row["weights"],
            filters=row["filters"],
            is_public=row["is_public"],
            is_curated=row["is_curated"],
            top_players=[
                CuratedTopPlayer(
                    id=str(player["id"]),
                    name=player["name"],
                    team_name=player["team_name"],
                    value=float(player["value"]),
                )
                for player in top_by_template[str(row["id"])]
            ],
        )
        for row in rows
    ]


@app.get("/templates", response_model=list[TemplateReadResponse])
def list_public_templates(
    limit: int = Query(default=8, ge=1, le=24),
    include_curated: bool = False,
) -> list[TemplateReadResponse]:
    filters = ["is_public = true"]
    if not include_curated:
        filters.append("is_curated = false")
        filters.append("name NOT LIKE 'preview %'")
    with connect() as conn:
        rows = conn.execute(
            f"""
            SELECT id, name, description, position, weights, filters, is_public, is_curated
            FROM user_templates
            WHERE {' AND '.join(filters)}
            ORDER BY updated_at DESC, created_at DESC
            LIMIT %s
            """,
            (limit,),
        ).fetchall()
    return [
        TemplateReadResponse(
            id=str(row["id"]),
            name=row["name"],
            description=row["description"],
            position=row["position"],
            weights=row["weights"],
            filters=row["filters"],
            is_public=row["is_public"],
            is_curated=row["is_curated"],
        )
        for row in rows
    ]


@app.get("/templates/{template_id}")
def read_template(template_id: UUID) -> TemplateReadResponse:
    with connect() as conn:
        row = conn.execute(
            """
            SELECT id, name, description, position, weights, filters, is_public, is_curated
            FROM user_templates
            WHERE id = %s
              AND is_public = true
            """,
            (str(template_id),),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Template not found")
    return TemplateReadResponse(
        id=str(row["id"]),
        name=row["name"],
        description=row["description"],
        position=row["position"],
        weights=row["weights"],
        filters=row["filters"],
        is_public=row["is_public"],
        is_curated=row["is_curated"],
    )


@app.get("/players")
def players(
    template_id: UUID,
    season: str = "2025-26",
    league_slug: str | None = None,
    q: str | None = Query(default=None, max_length=MAX_SEARCH_LENGTH),
    limit: int = Query(default=50, ge=1, le=MAX_RANKING_LIMIT),
) -> list[PlayerRankingRow]:
    with connect() as conn:
        template = conn.execute(
            """
            SELECT position, weights, filters
            FROM user_templates
            WHERE id = %s
            """,
            (str(template_id),),
        ).fetchone()
        if not template:
            raise HTTPException(status_code=404, detail="Template not found")
        seasons_to_compute = [
            row["season"]
            for row in conn.execute(
                """
                SELECT DISTINCT season
                FROM player_stats
                ORDER BY season
                """
            ).fetchall()
        ]
        for season_to_compute in seasons_to_compute:
            if season_to_compute == season:
                continue
            ensure_template_values(
                conn,
                template_id=str(template_id),
                season=season_to_compute,
                position=template["position"],
                league_slug=league_slug,
                weights=template["weights"],
                filters=template["filters"],
            )
        ensure_template_values(
            conn,
            template_id=str(template_id),
            season=season,
            position=template["position"],
            league_slug=league_slug,
            weights=template["weights"],
            filters=template["filters"],
        )
        rows = ranking_for_template(
            conn,
            template_id=str(template_id),
            season=season,
            league_slug=league_slug,
            query=q.strip() if q else None,
            limit=limit,
        )
        player_ids = [str(row["id"]) for row in rows]
        trends = build_trends(conn, str(template_id), season, player_ids)

    return build_player_ranking_response(rows, template["weights"], trends, season)


def is_crawler(user_agent: str) -> bool:
    return any(crawler.lower() in user_agent.lower() for crawler in CRAWLER_USER_AGENTS)


def vite_index_html() -> str:
    index_path = Path(__file__).resolve().parents[4] / "frontend" / "dist" / "index.html"
    if index_path.exists():
        return index_path.read_text(encoding="utf-8")
    return '<div id="root"></div><script type="module" src="/src/main.tsx"></script>'


@app.get("/t/{template_id}", response_class=HTMLResponse)
def template_share_page(
    template_id: UUID,
    request: Request,
    user_agent: str = Header(default=""),
) -> HTMLResponse:
    if not is_crawler(user_agent):
        return HTMLResponse(vite_index_html())

    with connect() as conn:
        row = conn.execute(
            """
            SELECT id, name
            FROM user_templates
            WHERE id = %s
              AND is_public = true
            """,
            (str(template_id),),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Template not found")
        top_players = ranking_for_template(
            conn,
            template_id=str(template_id),
            season=CURATED_SEASON,
            limit=3,
        )

    title = f"{row['name']} · OpenMercat"
    top = ", ".join(
        f"{player['name']} ({player['team_name'] or '-'})" for player in top_players
    )
    description = f"Top 3: {top}" if top else "Ranking personalizado de jugadores en OpenMercat"
    public_url = f"{settings.public_base_url.rstrip('/')}/t/{template_id}"
    image_url = f"{settings.public_base_url.rstrip('/')}/favicon.svg"
    html = f"""<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta property="og:title" content="{escape(title)}">
  <meta property="og:description" content="{escape(description)}">
  <meta property="og:image" content="{escape(image_url)}">
  <meta property="og:url" content="{escape(public_url)}">
  <meta name="twitter:card" content="summary_large_image">
  <title>{escape(title)}</title>
</head>
<body>
  <a href="{escape(str(request.url))}">{escape(title)}</a>
</body>
</html>"""
    return HTMLResponse(html)


@app.get("/p/{player_id}", response_class=HTMLResponse)
def player_share_page(player_id: UUID) -> HTMLResponse:
    return HTMLResponse(vite_index_html())


@app.get("/players/{player_id}/history")
def player_history(player_id: UUID, template_id: UUID) -> list[PlayerHistoryRow]:
    with connect() as conn:
        rows = history_for_template(conn, player_id=str(player_id), template_id=str(template_id))
    return [
        PlayerHistoryRow(
            season=row["season"],
            value=float(row["value"]),
            metrics=row["metrics"],
            metrics_normalized=row["metrics_normalized"],
        )
        for row in rows
    ]
