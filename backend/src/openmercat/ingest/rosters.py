from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import TYPE_CHECKING

from openmercat.ingest.reep import clean, normalize_position, read_csv, row_value
from openmercat.matching.understat_reep import normalize_team

if TYPE_CHECKING:
    from pathlib import Path

    from psycopg import Connection
else:
    Connection = object


class RosterImportError(RuntimeError):
    pass


@dataclass(frozen=True)
class RosterRow:
    season: str
    source: str
    league_slug: str
    player_source_id: str
    player_name: str
    team_source_id: str | None
    team_name: str | None
    position_detail: str | None


@dataclass(frozen=True)
class RosterImportResult:
    rows_seen: int
    rows_imported: int
    rows_unresolved: int


def parse_roster_row(row: dict[str, str], season: str, source: str) -> RosterRow | None:
    player_source_id = row_value(
        row,
        "player_source_id",
        "source_player_id",
        "id_player",
        f"id_{source}",
        f"player_id_{source}",
        f"key_{source}",
        f"player_key_{source}",
    )
    player_name = row_value(row, "player_name", "name", "player")
    league_slug = row_value(row, "league_slug", "league", "competition_slug")

    if not player_source_id or not player_name or not league_slug:
        return None

    return RosterRow(
        season=season,
        source=source,
        league_slug=league_slug,
        player_source_id=player_source_id,
        player_name=player_name,
        team_source_id=row_value(
            row,
            "team_source_id",
            "source_team_id",
            "id_team",
            f"team_id_{source}",
            f"team_key_{source}",
        ),
        team_name=row_value(row, "team_name", "squad", "team", "club"),
        position_detail=row_value(row, "position", "pos", "primary_position"),
    )


def load_roster_csv(path: Path, season: str, source: str) -> list[RosterRow]:
    return [
        parsed
        for row in read_csv(path)
        if (parsed := parse_roster_row(row, season=season, source=source)) is not None
    ]


def source_player_column(source: str) -> str:
    if source == "fbref":
        return "id_fbref"
    if source == "transfermarkt":
        return "id_transfermarkt"
    if source == "understat":
        return "id_understat"
    raise ValueError(f"Unsupported roster source: {source}")


def resolve_league_id(conn: Connection, league_slug: str) -> str | None:
    row = conn.execute("SELECT id FROM leagues WHERE slug = %s", (league_slug,)).fetchone()
    return str(row["id"]) if row else None


def resolve_team_id(conn: Connection, roster_row: RosterRow) -> str | None:
    provider_column = source_player_column(roster_row.source)
    if roster_row.team_source_id:
        row = conn.execute(
            f"SELECT id FROM teams WHERE {provider_column} = %s LIMIT 1",
            (roster_row.team_source_id,),
        ).fetchone()
        if row:
            return str(row["id"])

    if roster_row.team_name:
        row = conn.execute(
            """
            SELECT id FROM teams
            WHERE lower(name) = lower(%s)
            LIMIT 1
            """,
            (roster_row.team_name,),
        ).fetchone()
        if row:
            return str(row["id"])

    return None


def best_team_name_match(team_name: str, teams_by_normalized_name: dict[str, str]) -> str | None:
    normalized_team = normalize_team(team_name)
    exact = teams_by_normalized_name.get(normalized_team)
    if exact:
        return exact
    scored = [
        (SequenceMatcher(None, normalized_team, candidate_name).ratio(), team_id)
        for candidate_name, team_id in teams_by_normalized_name.items()
    ]
    scored.sort(reverse=True)
    if scored and scored[0][0] >= 0.88:
        return scored[0][1]
    return None


def resolve_reep_person(conn: Connection, roster_row: RosterRow) -> dict | None:
    provider_column = source_player_column(roster_row.source)
    return conn.execute(
        f"""
        SELECT
          reep_id, qid_wikidata, name, birth_date, nationality, position,
          id_fbref, id_transfermarkt, id_understat, id_sofascore
        FROM reep_people
        WHERE entity_type = 'player'
          AND qid_wikidata IS NOT NULL
          AND {provider_column} = %s
        LIMIT 1
        """,
        (roster_row.player_source_id,),
    ).fetchone()


def upsert_player_from_roster(
    conn: Connection,
    roster_row: RosterRow,
    league_id: str,
    team_id: str,
    person: dict,
) -> str:
    position_detail = roster_row.position_detail or clean(person.get("position"))
    position = normalize_position(position_detail)
    row = conn.execute(
        """
        INSERT INTO players (
          reep_id, qid_wikidata, id_fbref, id_transfermarkt, id_understat,
          id_sofascore,
          name, birth_date, nationality, position, position_detail,
          current_team_id, current_league_id
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (qid_wikidata) DO UPDATE SET
          reep_id = EXCLUDED.reep_id,
          id_fbref = EXCLUDED.id_fbref,
          id_transfermarkt = EXCLUDED.id_transfermarkt,
          id_understat = EXCLUDED.id_understat,
          id_sofascore = EXCLUDED.id_sofascore,
          name = EXCLUDED.name,
          birth_date = EXCLUDED.birth_date,
          nationality = EXCLUDED.nationality,
          position = EXCLUDED.position,
          position_detail = EXCLUDED.position_detail,
          current_team_id = EXCLUDED.current_team_id,
          current_league_id = EXCLUDED.current_league_id
        RETURNING id
        """,
        (
            person["reep_id"],
            person["qid_wikidata"],
            person["id_fbref"],
            person["id_transfermarkt"],
            person["id_understat"],
            person["id_sofascore"],
            person["name"],
            person["birth_date"],
            person["nationality"],
            position,
            position_detail,
            team_id,
            league_id,
        ),
    ).fetchone()
    return str(row["id"])


def upsert_roster_entry(
    conn: Connection,
    roster_row: RosterRow,
    league_id: str,
    team_id: str,
    player_id: str | None,
    reep_id: str | None,
    qid_wikidata: str | None,
) -> None:
    from psycopg.types.json import Jsonb

    conn.execute(
        """
        INSERT INTO roster_entries (
          season, source, league_id, team_id, player_id, reep_id, qid_wikidata,
          source_player_id, source_team_id, player_name, position_detail, raw
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (season, source, league_id, source_player_id) DO UPDATE SET
          team_id = EXCLUDED.team_id,
          player_id = EXCLUDED.player_id,
          reep_id = EXCLUDED.reep_id,
          qid_wikidata = EXCLUDED.qid_wikidata,
          source_team_id = EXCLUDED.source_team_id,
          player_name = EXCLUDED.player_name,
          position_detail = EXCLUDED.position_detail,
          raw = EXCLUDED.raw,
          fetched_at = now()
        """,
        (
            roster_row.season,
            roster_row.source,
            league_id,
            team_id,
            player_id,
            reep_id,
            qid_wikidata,
            roster_row.player_source_id,
            roster_row.team_source_id,
            roster_row.player_name,
            roster_row.position_detail,
            Jsonb(roster_row.__dict__),
        ),
    )


def import_roster_rows(
    conn: Connection,
    rows: list[RosterRow],
    max_unresolved_rate: float = 0.05,
) -> RosterImportResult:
    if not rows:
        raise RosterImportError("Roster CSV produced no valid rows")

    unresolved = 0
    imported = 0
    team_match_cache: dict[str, str | None] = {}
    provider_column = source_player_column(rows[0].source)
    leagues_by_slug = {
        row["slug"]: str(row["id"])
        for row in conn.execute("SELECT id, slug FROM leagues").fetchall()
    }
    teams_by_normalized_name = {
        normalize_team(row["name"]): str(row["id"])
        for row in conn.execute("SELECT id, name FROM teams").fetchall()
    }
    teams_by_source_id = {
        row[provider_column]: str(row["id"])
        for row in conn.execute(
            f"SELECT id, {provider_column} FROM teams WHERE {provider_column} IS NOT NULL"
        ).fetchall()
    }
    people_by_source_id = {
        row[provider_column]: row
        for row in conn.execute(
            f"""
            SELECT
              reep_id, qid_wikidata, name, birth_date, nationality, position,
              id_fbref, id_transfermarkt, id_understat, id_sofascore
            FROM reep_people
            WHERE entity_type = 'player'
              AND qid_wikidata IS NOT NULL
              AND {provider_column} IS NOT NULL
            """
        ).fetchall()
    }

    for roster_row in rows:
        league_id = leagues_by_slug.get(roster_row.league_slug)
        team_id = None
        if roster_row.team_source_id:
            team_id = teams_by_source_id.get(roster_row.team_source_id)
        if not team_id and roster_row.team_name:
            if roster_row.team_name not in team_match_cache:
                team_match_cache[roster_row.team_name] = best_team_name_match(
                    roster_row.team_name,
                    teams_by_normalized_name,
                )
            team_id = team_match_cache[roster_row.team_name]
        person = people_by_source_id.get(roster_row.player_source_id)

        if not league_id or not team_id or not person:
            unresolved += 1
            continue

        conn.execute(
            "UPDATE teams SET current_league_id = %s WHERE id = %s",
            (league_id, team_id),
        )
        player_id = upsert_player_from_roster(conn, roster_row, league_id, team_id, person)
        upsert_roster_entry(
            conn,
            roster_row,
            league_id,
            team_id,
            player_id,
            person["reep_id"],
            person["qid_wikidata"],
        )
        imported += 1

    unresolved_rate = unresolved / len(rows)
    if unresolved_rate > max_unresolved_rate:
        raise RosterImportError(
            f"Roster unresolved rate {unresolved_rate:.2%} exceeds "
            f"guardrail {max_unresolved_rate:.2%}: {unresolved}/{len(rows)}"
        )

    return RosterImportResult(
        rows_seen=len(rows),
        rows_imported=imported,
        rows_unresolved=unresolved,
    )
