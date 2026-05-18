from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from openmercat.ingest.reep import normalize_position, read_csv, row_value
from openmercat.matching.understat_reep import normalize_text

if TYPE_CHECKING:
    from psycopg import Connection
else:
    Connection = object


class SofascoreGoalkeeperImportError(RuntimeError):
    pass


@dataclass(frozen=True)
class SofascoreGoalkeeperStatsRow:
    season: str
    league_slug: str
    id_sofascore: str
    team_id_sofascore: str | None
    player_name: str
    team_name: str | None
    minutes: int
    saves: int
    save_percent: float | None
    clean_sheets: int
    goals_conceded: int
    goals_prevented: float | None
    rating: float | None
    metrics: dict[str, int | float | str | None]


@dataclass(frozen=True)
class SofascoreGoalkeeperImportResult:
    rows_seen: int
    rows_imported: int
    rows_unresolved: int

    @property
    def matching_rate(self) -> float:
        if self.rows_seen == 0:
            return 0.0
        return self.rows_imported / self.rows_seen


def int_value(row: dict[str, str], key: str) -> int:
    return int(float(row_value(row, key) or 0))


def float_value(row: dict[str, str], key: str) -> float | None:
    raw = row_value(row, key)
    if raw is None or raw == "":
        return None
    return float(raw)


def parse_sofascore_gk_row(
    row: dict[str, str],
    season: str,
) -> SofascoreGoalkeeperStatsRow | None:
    id_sofascore = row_value(row, "id_sofascore")
    league_slug = row_value(row, "league_slug")
    player_name = row_value(row, "player_name")
    if not id_sofascore or not league_slug or not player_name:
        return None

    metrics = {
        "provider_player_id": id_sofascore,
        "team_id_sofascore": row_value(row, "team_id_sofascore"),
        "player_name": player_name,
        "team_name": row_value(row, "team_name"),
        "position_detail": "GK",
        "appearances": int_value(row, "appearances"),
        "starts": int_value(row, "starts"),
        "saves": int_value(row, "saves"),
        "save_percent": float_value(row, "save_percent"),
        "clean_sheets": int_value(row, "clean_sheets"),
        "goals_conceded": int_value(row, "goals_conceded"),
        "goals_prevented": float_value(row, "goals_prevented"),
        "saved_shots_inside_box": int_value(row, "saved_shots_inside_box"),
        "saved_shots_outside_box": int_value(row, "saved_shots_outside_box"),
        "high_claims": int_value(row, "high_claims"),
        "punches": int_value(row, "punches"),
        "runs_out": int_value(row, "runs_out"),
        "successful_runs_out": int_value(row, "successful_runs_out"),
        "penalty_faced": int_value(row, "penalty_faced"),
        "penalty_save": int_value(row, "penalty_save"),
        "rating": float_value(row, "rating"),
    }
    return SofascoreGoalkeeperStatsRow(
        season=season,
        league_slug=league_slug,
        id_sofascore=id_sofascore,
        team_id_sofascore=row_value(row, "team_id_sofascore"),
        player_name=player_name,
        team_name=row_value(row, "team_name"),
        minutes=int_value(row, "minutes"),
        saves=int_value(row, "saves"),
        save_percent=float_value(row, "save_percent"),
        clean_sheets=int_value(row, "clean_sheets"),
        goals_conceded=int_value(row, "goals_conceded"),
        goals_prevented=float_value(row, "goals_prevented"),
        rating=float_value(row, "rating"),
        metrics=metrics,
    )


def load_sofascore_gk_csv(path: Path, season: str) -> list[SofascoreGoalkeeperStatsRow]:
    return [
        parsed
        for row in read_csv(path)
        if (parsed := parse_sofascore_gk_row(row, season=season)) is not None
    ]


def resolve_player(conn: Connection, row: SofascoreGoalkeeperStatsRow) -> dict | None:
    direct_player = conn.execute(
        "SELECT id FROM players WHERE id_sofascore = %s LIMIT 1",
        (row.id_sofascore,),
    ).fetchone()
    if direct_player:
        return direct_player

    reep_person = conn.execute(
        """
        SELECT
          reep_id, qid_wikidata, name, birth_date, nationality, position,
          id_fbref, id_transfermarkt, id_understat, id_sofascore
        FROM reep_people
        WHERE entity_type = 'player'
          AND qid_wikidata IS NOT NULL
          AND id_sofascore = %s
        LIMIT 1
        """,
        (row.id_sofascore,),
    ).fetchone()
    if reep_person:
        return upsert_player_from_reep(conn, row, reep_person)

    normalized_name = normalize_text(row.player_name)
    name_matches = [
        candidate
        for candidate in conn.execute("SELECT id, name FROM players").fetchall()
        if normalize_text(candidate["name"]) == normalized_name
    ]
    if len(name_matches) == 1:
        return name_matches[0]

    reep_name_matches = [
        candidate
        for candidate in conn.execute(
            """
            SELECT
              reep_id, qid_wikidata, name, birth_date, nationality, position,
              id_fbref, id_transfermarkt, id_understat, id_sofascore
            FROM reep_people
            WHERE entity_type = 'player'
              AND qid_wikidata IS NOT NULL
            """
        ).fetchall()
        if normalize_text(candidate["name"]) == normalized_name
    ]
    if len(reep_name_matches) == 1:
        return upsert_player_from_reep(conn, row, reep_name_matches[0])

    return None


def resolve_team_id(conn: Connection, row: SofascoreGoalkeeperStatsRow) -> str | None:
    if row.team_id_sofascore:
        team = conn.execute(
            "SELECT id FROM teams WHERE id_sofascore = %s LIMIT 1",
            (row.team_id_sofascore,),
        ).fetchone()
        if team:
            return str(team["id"])
    if row.team_name:
        team = conn.execute(
            """
            SELECT id FROM teams
            WHERE lower(name) = lower(%s)
            LIMIT 1
            """,
            (row.team_name,),
        ).fetchone()
        if team:
            return str(team["id"])
    return None


def upsert_player_from_reep(
    conn: Connection,
    row: SofascoreGoalkeeperStatsRow,
    person: dict,
) -> dict:
    league = conn.execute("SELECT id FROM leagues WHERE slug = %s", (row.league_slug,)).fetchone()
    team_id = resolve_team_id(conn, row)
    position_detail = "GK"
    position = normalize_position(position_detail)
    player = conn.execute(
        """
        INSERT INTO players (
          reep_id, qid_wikidata, id_fbref, id_transfermarkt, id_understat,
          id_sofascore, name, birth_date, nationality, position, position_detail,
          current_team_id, current_league_id
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (qid_wikidata) DO UPDATE SET
          reep_id = EXCLUDED.reep_id,
          id_fbref = EXCLUDED.id_fbref,
          id_transfermarkt = EXCLUDED.id_transfermarkt,
          id_understat = EXCLUDED.id_understat,
          id_sofascore = COALESCE(players.id_sofascore, EXCLUDED.id_sofascore),
          name = EXCLUDED.name,
          birth_date = EXCLUDED.birth_date,
          nationality = EXCLUDED.nationality,
          position = EXCLUDED.position,
          position_detail = EXCLUDED.position_detail,
          current_team_id = COALESCE(EXCLUDED.current_team_id, players.current_team_id),
          current_league_id = COALESCE(EXCLUDED.current_league_id, players.current_league_id)
        RETURNING id
        """,
        (
            person["reep_id"],
            person["qid_wikidata"],
            person["id_fbref"],
            person["id_transfermarkt"],
            person["id_understat"],
            row.id_sofascore or person["id_sofascore"],
            person["name"],
            person["birth_date"],
            person["nationality"],
            position,
            position_detail,
            team_id,
            league["id"] if league else None,
        ),
    ).fetchone()
    return player


def import_sofascore_gk_rows(
    conn: Connection,
    rows: list[SofascoreGoalkeeperStatsRow],
    max_unresolved_rate: float = 0.15,
) -> SofascoreGoalkeeperImportResult:
    from psycopg.types.json import Jsonb

    if not rows:
        raise SofascoreGoalkeeperImportError("Sofascore GK CSV produced no valid rows")

    imported = 0
    unresolved = 0

    for row in rows:
        player = resolve_player(conn, row)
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
              player_id, season, source, league_id, minutes, metrics, fetched_at
            )
            VALUES (%s, %s, 'sofascore', %s, %s, %s, now())
            """,
            (
                player["id"],
                row.season,
                league["id"],
                row.minutes,
                Jsonb(row.metrics),
            ),
        )
        conn.execute(
            """
            UPDATE players
            SET position = 'GK',
                position_detail = 'GK',
                id_sofascore = COALESCE(id_sofascore, %s),
                current_league_id = COALESCE(current_league_id, %s)
            WHERE id = %s
            """,
            (row.id_sofascore, league["id"], player["id"]),
        )
        imported += 1

    result = SofascoreGoalkeeperImportResult(
        rows_seen=len(rows),
        rows_imported=imported,
        rows_unresolved=unresolved,
    )
    if result.rows_seen and result.rows_unresolved / result.rows_seen > max_unresolved_rate:
        raise SofascoreGoalkeeperImportError(
            f"Sofascore GK unresolved rate {result.rows_unresolved / result.rows_seen:.2%} "
            f"exceeds guardrail {max_unresolved_rate:.2%}: "
            f"{result.rows_unresolved}/{result.rows_seen}"
        )
    return result
