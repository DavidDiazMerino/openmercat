from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from openmercat.ingest.reep import normalize_position

if TYPE_CHECKING:
    from psycopg import Connection
else:
    Connection = object

NORMALIZED_METRICS = (
    "xg",
    "xa",
    "xg_chain",
    "xg_buildup",
    "minutes",
    "goals",
    "assists",
    "shots",
    "key_passes",
    "npg",
    "npxg",
)
SOFASCORE_GK_NORMALIZED_METRICS = (
    "save_percent",
    "goals_prevented",
    "clean_sheets",
    "minutes",
    "rating",
    "saves",
    "goals_conceded",
)


@dataclass(frozen=True)
class NormalizationResult:
    rows_seen: int
    rows_updated: int
    groups: dict[str, int]


def metric_value(row: dict, metric: str) -> float | None:
    if metric == "xg":
        value = row["xg"]
    elif metric == "xa":
        value = row["xa"]
    elif metric == "minutes":
        value = row["minutes"]
    elif metric == "goals":
        value = row["goals"]
    elif metric == "assists":
        value = row["assists"]
    else:
        value = row["metrics"].get(metric)

    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    return float(value)


def sofascore_gk_metric_value(row: dict, metric: str) -> float | None:
    value = row["minutes"] if metric == "minutes" else row["metrics"].get(metric)
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    return float(value)


def position_group(row: dict) -> str | None:
    return row["position"] or normalize_understat_position(row["metrics"].get("position_detail"))


def normalize_understat_position(position_detail: str | None) -> str | None:
    normalized = normalize_position(position_detail)
    if normalized:
        return normalized
    if not position_detail:
        return None
    tokens = set(position_detail.upper().split())
    if "GK" in tokens:
        return "GK"
    if "D" in tokens:
        return "DEF"
    if "M" in tokens:
        return "MID"
    if "F" in tokens or "S" in tokens:
        return "FWD"
    return None


def percentile_rank(value: float | None, sorted_values: list[float]) -> float | None:
    if value is None or not sorted_values:
        return None
    if len(sorted_values) == 1:
        return 100.0
    lower_or_equal = 0
    for candidate in sorted_values:
        if candidate <= value:
            lower_or_equal += 1
        else:
            break
    return round(((lower_or_equal - 1) / (len(sorted_values) - 1)) * 100, 4)


def normalize_understat_season(conn: Connection, season: str) -> NormalizationResult:
    rows = conn.execute(
        """
        SELECT
          ps.id, ps.xg, ps.xa, ps.minutes, ps.goals, ps.assists, ps.metrics,
          p.id AS player_id, p.position
        FROM player_stats ps
        JOIN players p ON p.id = ps.player_id
        WHERE ps.source = 'understat'
          AND ps.season = %s
        """,
        (season,),
    ).fetchall()

    values_by_position_metric: dict[tuple[str, str], list[float]] = defaultdict(list)
    groups: dict[str, int] = defaultdict(int)
    enriched_rows = []

    for row in rows:
        position = position_group(row)
        if not position:
            continue
        groups[position] += 1
        enriched_rows.append((row, position))
        for metric in NORMALIZED_METRICS:
            value = metric_value(row, metric)
            if value is not None:
                values_by_position_metric[(position, metric)].append(value)

    for values in values_by_position_metric.values():
        values.sort()

    from psycopg.types.json import Jsonb

    updated = 0
    for row, position in enriched_rows:
        normalized = {
            metric: percentile_rank(
                metric_value(row, metric),
                values_by_position_metric[(position, metric)],
            )
            for metric in NORMALIZED_METRICS
        }
        normalized["position"] = position
        conn.execute(
            """
            UPDATE player_stats
            SET metrics_normalized = %s
            WHERE id = %s
            """,
            (Jsonb(normalized), row["id"]),
        )
        if not row["position"]:
            conn.execute(
                "UPDATE players SET position = %s WHERE id = %s",
                (position, row["player_id"]),
            )
        updated += 1

    return NormalizationResult(
        rows_seen=len(rows),
        rows_updated=updated,
        groups=dict(groups),
    )


def normalize_sofascore_goalkeepers(conn: Connection, season: str) -> NormalizationResult:
    rows = conn.execute(
        """
        SELECT ps.id, ps.minutes, ps.metrics, p.id AS player_id
        FROM player_stats ps
        JOIN players p ON p.id = ps.player_id
        WHERE ps.source = 'sofascore'
          AND ps.season = %s
          AND p.position = 'GK'
        """,
        (season,),
    ).fetchall()

    values_by_metric: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        for metric in SOFASCORE_GK_NORMALIZED_METRICS:
            value = sofascore_gk_metric_value(row, metric)
            if value is not None:
                values_by_metric[metric].append(value)
    for values in values_by_metric.values():
        values.sort()

    from psycopg.types.json import Jsonb

    updated = 0
    for row in rows:
        normalized = {
            metric: percentile_rank(
                sofascore_gk_metric_value(row, metric),
                values_by_metric[metric],
            )
            for metric in SOFASCORE_GK_NORMALIZED_METRICS
        }
        normalized["position"] = "GK"
        conn.execute(
            """
            UPDATE player_stats
            SET metrics_normalized = %s
            WHERE id = %s
            """,
            (Jsonb(normalized), row["id"]),
        )
        updated += 1

    return NormalizationResult(
        rows_seen=len(rows),
        rows_updated=updated,
        groups={"GK": len(rows)},
    )
