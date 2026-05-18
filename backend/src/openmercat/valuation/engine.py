from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from psycopg.types.json import Jsonb

if TYPE_CHECKING:
    from psycopg import Connection
else:
    Connection = object


@dataclass(frozen=True)
class TemplateInput:
    name: str
    weights: dict[str, float]
    season: str
    position: str | None = None
    league_slug: str | None = None
    is_public: bool = False
    description: str | None = None
    filters: dict | None = None


@dataclass(frozen=True)
class TemplateResult:
    template_id: str
    computed_count: int


ALLOWED_WEIGHT_METRICS = {
    "xg",
    "goals",
    "assists",
    "xa",
    "xg_chain",
    "xg_buildup",
    "minutes",
    "shots",
    "key_passes",
    "npg",
    "npxg",
    "save_percent",
    "goals_prevented",
    "clean_sheets",
    "rating",
}


def validate_weights(weights: dict[str, float]) -> None:
    if not weights:
        raise ValueError("weights cannot be empty")
    if len(weights) > len(ALLOWED_WEIGHT_METRICS):
        raise ValueError("weights contains too many metrics")
    unknown_metrics = sorted(set(weights) - ALLOWED_WEIGHT_METRICS)
    if unknown_metrics:
        raise ValueError(f"unknown weight metrics: {', '.join(unknown_metrics)}")
    total = sum(weights.values())
    if abs(total - 1.0) > 0.001:
        raise ValueError(f"weights must sum to 1.0, got {total}")
    for metric, weight in weights.items():
        if weight < 0:
            raise ValueError(f"weight for {metric} cannot be negative")


def create_template_and_compute(conn: Connection, template: TemplateInput) -> TemplateResult:
    validate_weights(template.weights)
    row = conn.execute(
        """
        INSERT INTO user_templates (
          name, description, position, weights, filters, is_public, created_at, updated_at
        )
        VALUES (%s, %s, %s, %s, %s, %s, now(), now())
        RETURNING id
        """,
        (
            template.name,
            template.description,
            template.position,
            Jsonb(template.weights),
            Jsonb(template.filters or {}),
            template.is_public,
        ),
    ).fetchone()
    template_id = str(row["id"])
    computed_count = compute_template_values(
        conn,
        template_id=template_id,
        season=template.season,
        position=template.position,
        league_slug=template.league_slug,
        weights=template.weights,
        filters=template.filters,
    )
    return TemplateResult(template_id=template_id, computed_count=computed_count)


def compute_template_values(
    conn: Connection,
    template_id: str,
    season: str,
    position: str | None,
    league_slug: str | None,
    weights: dict[str, float],
    filters: dict | None = None,
) -> int:
    source = stats_source_for_template(position)
    sql_filters = [
        "ps.source = %s",
        "ps.season = %s",
        "ps.metrics_normalized <> '{}'::jsonb",
    ]
    params: list[str] = [source, season]
    joins = ["JOIN players p ON p.id = ps.player_id"]

    if position:
        sql_filters.append("p.position = %s")
        params.append(position)
    if league_slug:
        joins.append("JOIN leagues l ON l.id = ps.league_id")
        sql_filters.append("l.slug = %s")
        params.append(league_slug)
    if filters and filters.get("max_age") is not None:
        sql_filters.append("p.birth_date IS NOT NULL")
        sql_filters.append("date_part('year', age(current_date, p.birth_date)) <= %s")
        params.append(str(filters["max_age"]))

    rows = conn.execute(
        f"""
        SELECT DISTINCT ON (ps.player_id) ps.player_id, ps.metrics_normalized
        FROM player_stats ps
        {' '.join(joins)}
        WHERE {' AND '.join(sql_filters)}
        ORDER BY ps.player_id, ps.fetched_at DESC, ps.minutes DESC NULLS LAST
        """,
        tuple(params),
    ).fetchall()

    computed = 0
    for row in rows:
        value = weighted_value(row["metrics_normalized"], weights)
        if value is None:
            continue
        conn.execute(
            """
            INSERT INTO computed_values (player_id, template_id, season, value, computed_at)
            VALUES (%s, %s, %s, %s, now())
            ON CONFLICT (player_id, template_id, season) DO UPDATE SET
              value = EXCLUDED.value,
              computed_at = EXCLUDED.computed_at
            """,
            (row["player_id"], template_id, season, value),
        )
        computed += 1
    return computed


def template_values_are_current(
    conn: Connection,
    template_id: str,
    season: str,
    position: str | None,
) -> bool:
    source = stats_source_for_template(position)
    stats_row = conn.execute(
        """
        SELECT max(fetched_at) AS latest_fetched_at
        FROM player_stats
        WHERE source = %s
          AND season = %s
          AND metrics_normalized <> '{}'::jsonb
        """,
        (source, season),
    ).fetchone()
    latest_fetched_at = stats_row["latest_fetched_at"] if stats_row else None
    if latest_fetched_at is None:
        return True

    values_row = conn.execute(
        """
        SELECT count(*) AS value_count, min(computed_at) AS oldest_computed_at
        FROM computed_values
        WHERE template_id = %s
          AND season = %s
        """,
        (template_id, season),
    ).fetchone()
    if not values_row or int(values_row["value_count"]) == 0:
        return False
    return values_row["oldest_computed_at"] >= latest_fetched_at


def ensure_template_values(
    conn: Connection,
    template_id: str,
    season: str,
    position: str | None,
    league_slug: str | None,
    weights: dict[str, float],
    filters: dict | None = None,
) -> int:
    is_current = template_values_are_current(conn, template_id, season, position)
    has_rows = template_has_ranking_rows(
        conn,
        template_id=template_id,
        season=season,
        league_slug=league_slug,
    )
    if is_current and has_rows:
        return 0
    return compute_template_values(
        conn,
        template_id=template_id,
        season=season,
        position=position,
        league_slug=league_slug,
        weights=weights,
        filters=filters,
    )


def template_has_ranking_rows(
    conn: Connection,
    template_id: str,
    season: str,
    league_slug: str | None = None,
) -> bool:
    joins = []
    filters = ["cv.template_id = %s", "cv.season = %s"]
    params: list[str] = [template_id, season]
    if league_slug:
        joins.extend(
            [
                "JOIN players p ON p.id = cv.player_id",
                """
                JOIN LATERAL (
                  SELECT league_id
                  FROM player_stats
                  WHERE player_id = p.id
                    AND season = cv.season
                  ORDER BY fetched_at DESC, minutes DESC NULLS LAST
                  LIMIT 1
                ) ps ON true
                """,
                "JOIN leagues stat_l ON stat_l.id = ps.league_id",
            ]
        )
        filters.append("stat_l.slug = %s")
        params.append(league_slug)
    row = conn.execute(
        f"""
        SELECT 1
        FROM computed_values cv
        {' '.join(joins)}
        WHERE {' AND '.join(filters)}
        LIMIT 1
        """,
        tuple(params),
    ).fetchone()
    return row is not None


def weighted_value(metrics_normalized: dict, weights: dict[str, float]) -> float | None:
    total = 0.0
    used_weight = 0.0
    for metric, weight in weights.items():
        metric_value = metrics_normalized.get(metric)
        if metric_value is None:
            continue
        total += float(metric_value) * weight
        used_weight += weight
    if used_weight == 0:
        return None
    return round(total / used_weight, 4)


def preview_ranking_for_weights(
    conn: Connection,
    season: str,
    position: str | None,
    league_slug: str | None,
    weights: dict[str, float],
    filters: dict | None = None,
    query: str | None = None,
    limit: int = 50,
) -> list[dict]:
    validate_weights(weights)
    source = stats_source_for_template(position)
    latest_filters = [
        "ps.source = %s",
        "ps.season = %s",
        "ps.metrics_normalized <> '{}'::jsonb",
    ]
    latest_params: list[object] = [source, season]
    latest_joins = ["JOIN players p ON p.id = ps.player_id"]

    if position:
        latest_filters.append("p.position = %s")
        latest_params.append(position)
    if league_slug:
        latest_joins.append("JOIN leagues l ON l.id = ps.league_id")
        latest_filters.append("l.slug = %s")
        latest_params.append(league_slug)
    if filters and filters.get("max_age") is not None:
        latest_filters.append("p.birth_date IS NOT NULL")
        latest_filters.append("date_part('year', age(current_date, p.birth_date)) <= %s")
        latest_params.append(str(filters["max_age"]))

    numerator_parts = []
    denominator_parts = []
    numerator_params: list[object] = []
    denominator_params: list[object] = []
    for metric, weight in weights.items():
        numerator_parts.append(
            "CASE WHEN ls.metrics_normalized ? %s "
            "THEN (ls.metrics_normalized->>%s)::numeric * %s::numeric ELSE 0 END"
        )
        numerator_params.extend([metric, metric, weight])
        denominator_parts.append(
            "CASE WHEN ls.metrics_normalized ? %s THEN %s::numeric ELSE 0 END"
        )
        denominator_params.extend([metric, weight])
    value_sql = (
        f"round(({' + '.join(numerator_parts)}) / "
        f"NULLIF(({' + '.join(denominator_parts)}), 0), 4)"
    )

    final_filters = ["s.value IS NOT NULL"]
    final_params: list[object] = []
    if query:
        final_filters.append(
            """
            (
              p.name ILIKE %s
              OR COALESCE(s.metrics->>'team_name', t.name, '') ILIKE %s
              OR COALESCE(stat_l.name, l.name, '') ILIKE %s
            )
            """
        )
        search_term = f"%{query}%"
        final_params.extend([search_term, search_term, search_term])
        order_sql = """
          CASE
            WHEN p.name ILIKE %s THEN 0
            WHEN p.name ILIKE %s THEN 1
            WHEN COALESCE(s.metrics->>'team_name', t.name, '') ILIKE %s THEN 2
            ELSE 3
          END,
          s.value DESC,
          p.name ASC
        """
        final_params.extend([query, f"{query}%", search_term])
    else:
        order_sql = "s.value DESC, p.name ASC"
    final_params.append(limit)

    return conn.execute(
        f"""
        WITH latest_stats AS (
          SELECT DISTINCT ON (ps.player_id)
            ps.player_id,
            ps.season,
            ps.league_id,
            ps.goals,
            ps.assists,
            ps.minutes,
            ps.xg,
            ps.xa,
            ps.source AS stats_source,
            ps.metrics,
            ps.metrics_normalized,
            ps.fetched_at
          FROM player_stats ps
          {' '.join(latest_joins)}
          WHERE {' AND '.join(latest_filters)}
          ORDER BY ps.player_id, ps.fetched_at DESC, ps.minutes DESC NULLS LAST
        ),
        scored AS (
          SELECT
            ls.*,
            {value_sql} AS value
          FROM latest_stats ls
        ),
        filtered AS (
          SELECT
            p.id,
            p.name,
            p.position,
            p.position_detail,
            p.birth_date,
            date_part('year', age(current_date, p.birth_date))::int AS age,
            COALESCE(s.metrics->>'team_name', t.name) AS team_name,
            COALESCE(stat_l.name, l.name) AS league_name,
            s.season,
            s.value,
            s.goals,
            s.assists,
            s.minutes,
            s.xg,
            s.xa,
            s.metrics,
            s.metrics_normalized,
            s.stats_source,
            s.fetched_at
          FROM scored s
          JOIN players p ON p.id = s.player_id
          LEFT JOIN teams t ON t.id = p.current_team_id
          LEFT JOIN leagues l ON l.id = p.current_league_id
          LEFT JOIN leagues stat_l ON stat_l.id = s.league_id
          WHERE {' AND '.join(final_filters)}
          ORDER BY {order_sql}
          LIMIT %s
        )
        SELECT
          f.id,
          f.name,
          f.position,
          f.position_detail,
          f.age,
          f.team_name,
          f.league_name,
          f.season,
          f.value,
          f.goals,
          f.assists,
          f.minutes,
          f.xg,
          f.xa,
          f.metrics,
          f.metrics_normalized,
          f.stats_source,
          f.fetched_at AS stats_fetched_at,
          round(om.value_eur * CASE
            WHEN f.birth_date IS NULL THEN 1.0
            WHEN date_part('year', age(current_date, f.birth_date)) <= 21 THEN 1.15
            WHEN date_part('year', age(current_date, f.birth_date)) <= 24 THEN 1.10
            WHEN date_part('year', age(current_date, f.birth_date)) <= 27 THEN 1.00
            WHEN date_part('year', age(current_date, f.birth_date)) <= 30 THEN 0.85
            WHEN date_part('year', age(current_date, f.birth_date)) <= 32 THEN 0.65
            WHEN date_part('year', age(current_date, f.birth_date)) <= 34 THEN 0.45
            ELSE 0.25
          END)::bigint AS om_value_eur,
          tm.value_eur AS tm_value_eur,
          tm.date AS tm_value_date,
          tm.fetched_at AS tm_fetched_at,
          tm.tm_percentile,
          CASE
            WHEN om.value_eur IS NULL OR tm.value_eur IS NULL THEN NULL
            ELSE round(om.value_eur * CASE
              WHEN f.birth_date IS NULL THEN 1.0
              WHEN date_part('year', age(current_date, f.birth_date)) <= 21 THEN 1.15
              WHEN date_part('year', age(current_date, f.birth_date)) <= 24 THEN 1.10
              WHEN date_part('year', age(current_date, f.birth_date)) <= 27 THEN 1.00
              WHEN date_part('year', age(current_date, f.birth_date)) <= 30 THEN 0.85
              WHEN date_part('year', age(current_date, f.birth_date)) <= 32 THEN 0.65
              WHEN date_part('year', age(current_date, f.birth_date)) <= 34 THEN 0.45
              ELSE 0.25
            END)::bigint - tm.value_eur
          END AS tm_delta_eur
        FROM filtered f
        LEFT JOIN LATERAL (
          SELECT
            ranked.player_id,
            ranked.value_eur,
            ranked.date,
            ranked.fetched_at,
            ranked.tm_percentile
          FROM (
            SELECT
              pvl.player_id,
              pvl.value_eur,
              pvl.date,
              pvl.fetched_at,
              percent_rank() OVER (
                PARTITION BY f.position
                ORDER BY pvl.value_eur
              ) * 100 AS tm_percentile,
              row_number() OVER (
                PARTITION BY pvl.player_id
                ORDER BY pvl.date DESC, pvl.fetched_at DESC
              ) AS row_num
            FROM player_valuations pvl
            JOIN players p ON p.id = pvl.player_id
            WHERE pvl.source = 'transfermarkt'
          ) ranked
          WHERE ranked.row_num = 1
            AND ranked.player_id = f.id
        ) tm ON true
        LEFT JOIN LATERAL (
          SELECT ranked.value_eur
          FROM (
            SELECT
              latest.player_id,
              latest.value_eur,
              percent_rank() OVER (ORDER BY latest.value_eur) * 100 AS tm_percentile
            FROM (
              SELECT DISTINCT ON (pvl.player_id)
                pvl.player_id,
                pvl.value_eur
              FROM player_valuations pvl
              JOIN players valued_player ON valued_player.id = pvl.player_id
              WHERE pvl.source = 'transfermarkt'
                AND valued_player.position = f.position
              ORDER BY pvl.player_id, pvl.date DESC, pvl.fetched_at DESC
            ) latest
          ) ranked
          ORDER BY abs(ranked.tm_percentile - f.value), ranked.value_eur DESC
          LIMIT 1
        ) om ON true
        ORDER BY f.value DESC, f.name ASC
        """,
        tuple(latest_params + numerator_params + denominator_params + final_params),
    ).fetchall()


def ranking_for_template(
    conn: Connection,
    template_id: str,
    season: str | None = None,
    league_slug: str | None = None,
    query: str | None = None,
    limit: int = 50,
) -> list[dict]:
    filters = ["cv.template_id = %s"]
    params: list[str | int] = [template_id]
    if season:
        filters.append("cv.season = %s")
        params.append(season)
    if league_slug:
        filters.append("stat_l.slug = %s")
        params.append(league_slug)
    if query:
        filters.append(
            """
            (
              p.name ILIKE %s
              OR COALESCE(ps.metrics->>'team_name', t.name, '') ILIKE %s
              OR COALESCE(stat_l.name, l.name, '') ILIKE %s
            )
            """
        )
        search_term = f"%{query}%"
        params.extend([search_term, search_term, search_term])
        order_sql = """
          CASE
            WHEN p.name ILIKE %s THEN 0
            WHEN p.name ILIKE %s THEN 1
            WHEN COALESCE(ps.metrics->>'team_name', t.name, '') ILIKE %s THEN 2
            ELSE 3
          END,
          cv.value DESC,
          p.name ASC
        """
        params.extend([query, f"{query}%", search_term])
    else:
        order_sql = "cv.value DESC, p.name ASC"
    params.append(limit)
    return conn.execute(
        f"""
        SELECT
          p.id,
          p.name,
          p.position,
          p.position_detail,
          date_part('year', age(current_date, p.birth_date))::int AS age,
          COALESCE(ps.metrics->>'team_name', t.name) AS team_name,
          COALESCE(stat_l.name, l.name) AS league_name,
          cv.season,
          cv.value,
          ps.goals,
          ps.assists,
          ps.minutes,
          ps.xg,
          ps.xa,
          ps.source AS stats_source,
          ps.fetched_at AS stats_fetched_at,
          ps.metrics,
          ps.metrics_normalized,
          round(om.value_eur * CASE
            WHEN p.birth_date IS NULL THEN 1.0
            WHEN date_part('year', age(current_date, p.birth_date)) <= 21 THEN 1.15
            WHEN date_part('year', age(current_date, p.birth_date)) <= 24 THEN 1.10
            WHEN date_part('year', age(current_date, p.birth_date)) <= 27 THEN 1.00
            WHEN date_part('year', age(current_date, p.birth_date)) <= 30 THEN 0.85
            WHEN date_part('year', age(current_date, p.birth_date)) <= 32 THEN 0.65
            WHEN date_part('year', age(current_date, p.birth_date)) <= 34 THEN 0.45
            ELSE 0.25
          END)::bigint AS om_value_eur,
          tm.value_eur AS tm_value_eur,
          tm.date AS tm_value_date,
          tm.fetched_at AS tm_fetched_at,
          tm.tm_percentile,
          CASE
            WHEN om.value_eur IS NULL OR tm.value_eur IS NULL THEN NULL
            ELSE round(om.value_eur * CASE
              WHEN p.birth_date IS NULL THEN 1.0
              WHEN date_part('year', age(current_date, p.birth_date)) <= 21 THEN 1.15
              WHEN date_part('year', age(current_date, p.birth_date)) <= 24 THEN 1.10
              WHEN date_part('year', age(current_date, p.birth_date)) <= 27 THEN 1.00
              WHEN date_part('year', age(current_date, p.birth_date)) <= 30 THEN 0.85
              WHEN date_part('year', age(current_date, p.birth_date)) <= 32 THEN 0.65
              WHEN date_part('year', age(current_date, p.birth_date)) <= 34 THEN 0.45
              ELSE 0.25
            END)::bigint - tm.value_eur
          END AS tm_delta_eur
        FROM computed_values cv
        JOIN user_templates ut ON ut.id = cv.template_id
        JOIN players p ON p.id = cv.player_id
        LEFT JOIN teams t ON t.id = p.current_team_id
        LEFT JOIN leagues l ON l.id = p.current_league_id
        LEFT JOIN LATERAL (
          SELECT
            source,
            goals,
            assists,
            minutes,
            xg,
            xa,
            metrics,
            metrics_normalized,
            fetched_at,
            league_id
          FROM player_stats
          WHERE player_id = p.id
            AND season = cv.season
            AND source = CASE WHEN ut.position = 'GK' THEN 'sofascore' ELSE 'understat' END
          ORDER BY fetched_at DESC, minutes DESC NULLS LAST
          LIMIT 1
        ) ps ON true
        LEFT JOIN leagues stat_l ON stat_l.id = ps.league_id
        LEFT JOIN LATERAL (
          SELECT
            ranked.player_id,
            ranked.value_eur,
            ranked.date,
            ranked.fetched_at,
            ranked.tm_percentile
          FROM (
            SELECT
              pvl.player_id,
              pvl.value_eur,
              pvl.date,
              pvl.fetched_at,
              percent_rank() OVER (
                PARTITION BY p.position
                ORDER BY pvl.value_eur
              ) * 100 AS tm_percentile,
              row_number() OVER (
                PARTITION BY pvl.player_id
                ORDER BY pvl.date DESC, pvl.fetched_at DESC
              ) AS row_num
            FROM player_valuations pvl
            JOIN players p ON p.id = pvl.player_id
            WHERE pvl.source = 'transfermarkt'
          ) ranked
          WHERE ranked.row_num = 1
            AND ranked.player_id = p.id
        ) tm ON true
        LEFT JOIN LATERAL (
          SELECT ranked.value_eur
          FROM (
            SELECT
              latest.player_id,
              latest.value_eur,
              percent_rank() OVER (ORDER BY latest.value_eur) * 100 AS tm_percentile
            FROM (
              SELECT DISTINCT ON (pvl.player_id)
                pvl.player_id,
                pvl.value_eur
              FROM player_valuations pvl
              JOIN players valued_player ON valued_player.id = pvl.player_id
              WHERE pvl.source = 'transfermarkt'
                AND valued_player.position = p.position
              ORDER BY pvl.player_id, pvl.date DESC, pvl.fetched_at DESC
            ) latest
          ) ranked
          ORDER BY abs(ranked.tm_percentile - cv.value), ranked.value_eur DESC
          LIMIT 1
        ) om ON true
        WHERE {' AND '.join(filters)}
        ORDER BY {order_sql}
        LIMIT %s
        """,
        tuple(params),
    ).fetchall()


def stats_source_for_template(position: str | None) -> str:
    if position == "GK":
        return "sofascore"
    return "understat"


def history_for_template(
    conn: Connection,
    player_id: str,
    template_id: str,
) -> list[dict]:
    template = conn.execute(
        "SELECT position, weights, filters FROM user_templates WHERE id = %s",
        (template_id,),
    ).fetchone()
    if not template:
        return []

    source = stats_source_for_template(template["position"])
    seasons = [
        row["season"]
        for row in conn.execute(
            """
            SELECT DISTINCT season
            FROM player_stats
            WHERE source = %s
            ORDER BY season
            """,
            (source,),
        ).fetchall()
    ]
    for season in seasons:
        compute_template_values(
            conn,
            template_id=template_id,
            season=season,
            position=template["position"],
            league_slug=None,
            weights=template["weights"],
            filters=template["filters"],
        )

    return conn.execute(
        """
        SELECT
          cv.season,
          cv.value,
          ps.metrics,
          ps.metrics_normalized
        FROM computed_values cv
        LEFT JOIN LATERAL (
          SELECT metrics, metrics_normalized
          FROM player_stats
          WHERE player_id = cv.player_id
            AND season = cv.season
            AND source = %s
          ORDER BY fetched_at DESC, minutes DESC NULLS LAST
          LIMIT 1
        ) ps ON true
        WHERE cv.template_id = %s
          AND cv.player_id = %s
        ORDER BY cv.season
        """,
        (source, template_id, player_id),
    ).fetchall()
