from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from openmercat.ingest.reep import read_csv, row_value

if TYPE_CHECKING:
    from psycopg import Connection
else:
    Connection = object


class UnderstatStatsImportError(RuntimeError):
    pass


@dataclass(frozen=True)
class UnderstatStatsRow:
    season: str
    league_slug: str
    id_understat: str
    goals: int
    assists: int
    minutes: int
    xg: float
    xa: float
    metrics: dict[str, int | float | str | None]


@dataclass(frozen=True)
class UnderstatStatsImportResult:
    rows_seen: int
    rows_imported: int
    rows_unresolved: int


def parse_understat_stats_row(row: dict[str, str], season: str) -> UnderstatStatsRow | None:
    id_understat = row_value(row, "id_understat")
    league_slug = row_value(row, "league_slug")
    if not id_understat or not league_slug:
        return None

    def int_value(key: str) -> int:
        return int(float(row_value(row, key) or 0))

    def float_value(key: str) -> float:
        return float(row_value(row, key) or 0)

    return UnderstatStatsRow(
        season=season,
        league_slug=league_slug,
        id_understat=id_understat,
        goals=int_value("goals"),
        assists=int_value("assists"),
        minutes=int_value("minutes"),
        xg=float_value("xg"),
        xa=float_value("xa"),
        metrics={
            "provider_player_id": id_understat,
            "player_name": row_value(row, "player_name"),
            "team_name": row_value(row, "team_name"),
            "position_detail": row_value(row, "position"),
            "games": int_value("games"),
            "shots": int_value("shots"),
            "key_passes": int_value("key_passes"),
            "npg": int_value("npg"),
            "npxg": float_value("npxg"),
            "xg_chain": float_value("xg_chain"),
            "xg_buildup": float_value("xg_buildup"),
        },
    )


def load_understat_stats_csv(path: Path, season: str) -> list[UnderstatStatsRow]:
    return [
        parsed
        for row in read_csv(path)
        if (parsed := parse_understat_stats_row(row, season=season)) is not None
    ]


def import_understat_stats_rows(
    conn: Connection,
    rows: list[UnderstatStatsRow],
    max_unresolved_rate: float = 0.05,
) -> UnderstatStatsImportResult:
    from psycopg.types.json import Jsonb

    if not rows:
        raise UnderstatStatsImportError("Understat stats CSV produced no valid rows")

    imported = 0
    unresolved = 0

    for row in rows:
        player = conn.execute(
            """
            SELECT id FROM players
            WHERE id_understat = %s
            LIMIT 1
            """,
            (row.id_understat,),
        ).fetchone()
        league = conn.execute(
            "SELECT id FROM leagues WHERE slug = %s LIMIT 1",
            (row.league_slug,),
        ).fetchone()
        if not player or not league:
            unresolved += 1
            continue

        conn.execute(
            """
            INSERT INTO player_stats (
              player_id, season, source, league_id, goals, assists, minutes,
              xg, xa, metrics, fetched_at
            )
            VALUES (%s, %s, 'understat', %s, %s, %s, %s, %s, %s, %s, now())
            """,
            (
                player["id"],
                row.season,
                league["id"],
                row.goals,
                row.assists,
                row.minutes,
                row.xg,
                row.xa,
                Jsonb(row.metrics),
            ),
        )
        imported += 1

    unresolved_rate = unresolved / len(rows)
    if unresolved_rate > max_unresolved_rate:
        raise UnderstatStatsImportError(
            f"Understat stats unresolved rate {unresolved_rate:.2%} exceeds "
            f"guardrail {max_unresolved_rate:.2%}: {unresolved}/{len(rows)}"
        )

    return UnderstatStatsImportResult(
        rows_seen=len(rows),
        rows_imported=imported,
        rows_unresolved=unresolved,
    )
