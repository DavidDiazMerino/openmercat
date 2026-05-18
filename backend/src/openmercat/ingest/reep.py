from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from openmercat.domain.leagues import TARGET_LEAGUE_BY_FBREF, TARGET_LEAGUES, TargetLeague

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

if TYPE_CHECKING:
    from psycopg import Connection
else:
    Connection = object


@dataclass(frozen=True)
class ReepCompetition:
    reep_id: str
    qid_wikidata: str | None
    name: str
    country: str | None
    key_transfermarkt: str | None
    key_fbref: str | None
    key_understat: str | None


@dataclass(frozen=True)
class ReepTeam:
    reep_id: str
    qid_wikidata: str | None
    name: str
    country: str | None
    key_transfermarkt: str | None
    key_fbref: str | None
    key_understat: str | None


@dataclass(frozen=True)
class ReepPerson:
    reep_id: str
    qid_wikidata: str
    name: str
    birth_date: str | None
    nationality: str | None
    position: str | None
    key_transfermarkt: str | None
    key_fbref: str | None
    key_understat: str | None
    key_sofascore: str | None
    current_team_key_transfermarkt: str | None
    current_team_key_fbref: str | None


def clean(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def row_value(row: dict[str, str], *keys: str) -> str | None:
    for key in keys:
        value = clean(row.get(key))
        if value:
            return value
    return None


def row_date(row: dict[str, str], *keys: str) -> str | None:
    value = row_value(row, *keys)
    if not value or not ISO_DATE_RE.match(value):
        return None
    return value


def normalize_position(position: str | None) -> str | None:
    if not position:
        return None
    value = position.upper()
    if value in {"GK", "GOALKEEPER"}:
        return "GK"
    if value in {"DF", "DEF", "DEFENDER", "CB", "LB", "RB", "LWB", "RWB"}:
        return "DEF"
    if value in {"MF", "MID", "MIDFIELDER", "CM", "DM", "AM", "LM", "RM"}:
        return "MID"
    if value in {"FW", "FWD", "FORWARD", "ST", "CF", "LW", "RW"}:
        return "FWD"
    return None


def parse_competition(row: dict[str, str]) -> ReepCompetition:
    return ReepCompetition(
        reep_id=row_value(row, "reep_id") or "",
        qid_wikidata=row_value(row, "key_wikidata", "qid"),
        name=row_value(row, "name") or "",
        country=row_value(row, "country"),
        key_transfermarkt=row_value(row, "key_transfermarkt"),
        key_fbref=row_value(row, "key_fbref"),
        key_understat=row_value(row, "key_understat"),
    )


def parse_team(row: dict[str, str]) -> ReepTeam:
    return ReepTeam(
        reep_id=row_value(row, "reep_id") or "",
        qid_wikidata=row_value(row, "key_wikidata", "qid"),
        name=row_value(row, "name") or "",
        country=row_value(row, "country"),
        key_transfermarkt=row_value(row, "key_transfermarkt"),
        key_fbref=row_value(row, "key_fbref"),
        key_understat=row_value(row, "key_understat"),
    )


def parse_person(row: dict[str, str]) -> ReepPerson | None:
    if row_value(row, "type") not in {None, "player"}:
        return None
    qid = row_value(row, "key_wikidata", "qid")
    if not qid:
        return None
    name = row_value(row, "name")
    if not name:
        return None
    return ReepPerson(
        reep_id=row_value(row, "reep_id") or "",
        qid_wikidata=qid,
        name=name,
        birth_date=row_date(row, "birth_date", "date_of_birth", "dob"),
        nationality=row_value(row, "nationality", "country"),
        position=normalize_position(row_value(row, "position", "primary_position")),
        key_transfermarkt=row_value(row, "key_transfermarkt"),
        key_fbref=row_value(row, "key_fbref"),
        key_understat=row_value(row, "key_understat"),
        key_sofascore=row_value(row, "key_sofascore"),
        current_team_key_transfermarkt=row_value(
            row,
            "current_team_key_transfermarkt",
            "team_key_transfermarkt",
        ),
        current_team_key_fbref=row_value(row, "current_team_key_fbref", "team_key_fbref"),
    )


def target_competitions(rows: list[dict[str, str]]) -> list[tuple[TargetLeague, ReepCompetition]]:
    parsed = [parse_competition(row) for row in rows]
    result: list[tuple[TargetLeague, ReepCompetition]] = []
    for competition in parsed:
        if competition.key_fbref in TARGET_LEAGUE_BY_FBREF:
            result.append((TARGET_LEAGUE_BY_FBREF[competition.key_fbref], competition))
    return result


def begin_sync_log(conn: Connection, source: str, entity_type: str, entity_id: str | None) -> str:
    row = conn.execute(
        """
        INSERT INTO sync_log (source, entity_type, entity_id, status, started_at)
        VALUES (%s, %s, %s, 'running', now())
        RETURNING id
        """,
        (source, entity_type, entity_id),
    ).fetchone()
    return str(row["id"])


def finish_sync_log(
    conn: Connection,
    sync_id: str,
    status: str,
    rows_affected: int,
    error_msg: str | None = None,
) -> None:
    conn.execute(
        """
        UPDATE sync_log
        SET status = %s, finished_at = now(), rows_affected = %s, error_msg = %s
        WHERE id = %s
        """,
        (status, rows_affected, error_msg, sync_id),
    )


def import_leagues(
    conn: Connection,
    competitions: list[tuple[TargetLeague, ReepCompetition]],
) -> int:
    affected = 0
    for target, competition in competitions:
        conn.execute(
            """
            INSERT INTO leagues (
              slug, name, country, reep_id, qid_wikidata, id_fbref, id_transfermarkt
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (slug) DO UPDATE SET
              name = EXCLUDED.name,
              country = EXCLUDED.country,
              reep_id = EXCLUDED.reep_id,
              qid_wikidata = EXCLUDED.qid_wikidata,
              id_fbref = EXCLUDED.id_fbref,
              id_transfermarkt = EXCLUDED.id_transfermarkt
            """,
            (
                target.slug,
                target.name,
                target.country,
                competition.reep_id,
                competition.qid_wikidata,
                competition.key_fbref,
                competition.key_transfermarkt,
            ),
        )
        affected += 1
    missing = {league.slug for league in TARGET_LEAGUES} - {
        target.slug for target, _ in competitions
    }
    if missing:
        raise ValueError(f"Missing target competitions in Reep competitions.csv: {sorted(missing)}")
    return affected


def import_teams(conn: Connection, rows: list[dict[str, str]]) -> int:
    affected = 0
    for row in rows:
        team = parse_team(row)
        if not team.reep_id or not team.name:
            continue
        conn.execute(
            """
            INSERT INTO teams (
              reep_id, qid_wikidata, name, country, id_fbref, id_transfermarkt, id_understat
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (reep_id) DO UPDATE SET
              qid_wikidata = EXCLUDED.qid_wikidata,
              name = EXCLUDED.name,
              country = EXCLUDED.country,
              id_fbref = EXCLUDED.id_fbref,
              id_transfermarkt = EXCLUDED.id_transfermarkt,
              id_understat = EXCLUDED.id_understat
            """,
            (
                team.reep_id,
                team.qid_wikidata,
                team.name,
                team.country,
                team.key_fbref,
                team.key_transfermarkt,
                team.key_understat,
            ),
        )
        affected += 1
    return affected


def import_reep_people_registry(conn: Connection, rows: list[dict[str, str]]) -> int:
    from psycopg.types.json import Jsonb

    affected = 0
    for row in rows:
        reep_id = row_value(row, "reep_id")
        entity_type = row_value(row, "type")
        name = row_value(row, "name")
        if not reep_id or entity_type not in {"player", "coach"} or not name:
            continue
        conn.execute(
            """
            INSERT INTO reep_people (
              reep_id, qid_wikidata, entity_type, name, birth_date, nationality,
              position, id_fbref, id_transfermarkt, id_understat, id_sofascore, raw
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (reep_id) DO UPDATE SET
              qid_wikidata = EXCLUDED.qid_wikidata,
              entity_type = EXCLUDED.entity_type,
              name = EXCLUDED.name,
              birth_date = EXCLUDED.birth_date,
              nationality = EXCLUDED.nationality,
              position = EXCLUDED.position,
              id_fbref = EXCLUDED.id_fbref,
              id_transfermarkt = EXCLUDED.id_transfermarkt,
              id_understat = EXCLUDED.id_understat,
              id_sofascore = EXCLUDED.id_sofascore,
              raw = EXCLUDED.raw,
              imported_at = now()
            """,
            (
                reep_id,
                row_value(row, "key_wikidata", "qid"),
                entity_type,
                name,
                row_date(row, "birth_date", "date_of_birth", "dob"),
                row_value(row, "nationality", "country"),
                row_value(row, "position", "primary_position"),
                row_value(row, "key_fbref"),
                row_value(row, "key_transfermarkt"),
                row_value(row, "key_understat"),
                row_value(row, "key_sofascore"),
                Jsonb(dict(row)),
            ),
        )
        affected += 1
    return affected


def import_players(conn: Connection, rows: list[dict[str, str]]) -> int:
    affected = 0
    for row in rows:
        person = parse_person(row)
        if person is None:
            continue
        team = conn.execute(
            """
            SELECT id FROM teams
            WHERE (%s IS NOT NULL AND id_transfermarkt = %s)
               OR (%s IS NOT NULL AND id_fbref = %s)
            LIMIT 1
            """,
            (
                person.current_team_key_transfermarkt,
                person.current_team_key_transfermarkt,
                person.current_team_key_fbref,
                person.current_team_key_fbref,
            ),
        ).fetchone()
        conn.execute(
            """
            INSERT INTO players (
              reep_id, qid_wikidata, id_fbref, id_transfermarkt, id_understat,
              id_sofascore,
              name, birth_date, nationality, position, position_detail, current_team_id
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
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
              current_team_id = EXCLUDED.current_team_id
            """,
            (
                person.reep_id,
                person.qid_wikidata,
                person.key_fbref,
                person.key_transfermarkt,
                person.key_understat,
                person.key_sofascore,
                person.name,
                person.birth_date,
                person.nationality,
                person.position,
                row_value(row, "position", "primary_position"),
                team["id"] if team else None,
            ),
        )
        affected += 1
    return affected
