from __future__ import annotations

import csv
import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from openmercat.ingest.reep import row_value

TEAM_ALIASES = {
    "ac milan": "milan",
    "alaves": "deportivo alaves",
    "arsenal": "arsenal fc",
    "aston villa": "aston villa fc",
    "athletic club": "athletic bilbao",
    "atletico madrid": "atletico madrid",
    "bournemouth": "afc bournemouth",
    "auxerre": "aj auxerre",
    "borussia m gladbach": "borussia monchengladbach",
    "brest": "stade brestois 29",
    "cagliari": "cagliari calcio",
    "celta vigo": "rc celta de vigo",
    "como": "como 1907",
    "cremonese": "us cremonese",
    "fc heidenheim": "1 fc heidenheim 1846",
    "genoa": "genoa cfc",
    "hoffenheim": "tsg 1899 hoffenheim",
    "lazio": "ss lazio",
    "le havre": "le havre ac",
    "lecce": "us lecce",
    "leeds": "leeds united",
    "lille": "losc lille",
    "mallorca": "rcd mallorca",
    "marseille": "olympique de marseille",
    "nice": "ogc nice",
    "osasuna": "club atletico osasuna",
    "pisa": "pisa sc",
    "rasenballsport leipzig": "rb leipzig",
    "sassuolo": "us sassuolo calcio",
    "udinese": "udinese calcio",
    "verona": "hellas verona",
    "bayer leverkusen": "bayer 04 leverkusen",
    "bayern munich": "fc bayern munich",
    "borussia m.gladbach": "borussia monchengladbach",
    "brighton": "brighton hove albion",
    "fc cologne": "1 fc koln",
    "freiburg": "sc freiburg",
    "inter": "inter milan",
    "mainz 05": "1 fsv mainz 05",
    "manchester city": "manchester city",
    "manchester united": "manchester united",
    "monchengladbach": "borussia monchengladbach",
    "nottingham forest": "nottingham forest",
    "psg": "paris saint germain",
    "real betis": "real betis",
    "real madrid": "real madrid",
    "real sociedad": "real sociedad",
    "rb leipzig": "rb leipzig",
    "st pauli": "fc st pauli",
    "tottenham": "tottenham hotspur",
    "west ham": "west ham united",
    "wolves": "wolverhampton wanderers",
}


@dataclass(frozen=True)
class ReepPersonCandidate:
    reep_id: str
    qid_wikidata: str
    name: str
    full_name: str | None
    date_of_birth: str | None
    nationality: str | None
    position: str | None
    key_transfermarkt: str | None
    key_understat: str | None
    key_fbref: str | None
    key_api_football: str | None
    key_sportmonks: str | None
    key_fotmob: str | None
    key_sofascore: str | None
    key_premier_league: str | None


@dataclass(frozen=True)
class UnderstatRosterPlayer:
    league_slug: str
    id_understat: str
    player_name: str
    team_name: str
    position: str | None


@dataclass(frozen=True)
class UnderstatMatch:
    league_slug: str
    id_understat: str
    player_name: str
    team_name: str
    reep_id: str | None
    qid_wikidata: str | None
    key_transfermarkt: str | None
    match_method: str
    confidence: float
    candidate_name: str | None


def normalize_text(value: str | None) -> str:
    if not value:
        return ""
    value = unicodedata.normalize("NFKD", value)
    value = "".join(char for char in value if not unicodedata.combining(char))
    value = value.lower()
    value = value.replace("&", " and ")
    value = re.sub(r"\b(f\.?c\.?|a\.?s\.?|s\.?s\.?c\.?|c\.?f\.?|club|football)\b", " ", value)
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def normalize_team(value: str | None) -> str:
    normalized = normalize_text(value)
    return TEAM_ALIASES.get(normalized, normalized)


def similarity(left: str, right: str) -> float:
    left_norm = normalize_text(left)
    right_norm = normalize_text(right)
    if not left_norm or not right_norm:
        return 0.0
    if left_norm == right_norm:
        return 1.0
    return SequenceMatcher(None, left_norm, right_norm).ratio()


def load_understat_roster(path: Path) -> list[UnderstatRosterPlayer]:
    with path.open(newline="", encoding="utf-8") as file:
        return [
            UnderstatRosterPlayer(
                league_slug=row["league_slug"],
                id_understat=row["id_understat"],
                player_name=row["player_name"],
                team_name=row["team_name"],
                position=row.get("position") or None,
            )
            for row in csv.DictReader(file)
        ]


def load_reep_people(path: Path) -> list[ReepPersonCandidate]:
    with path.open(newline="", encoding="utf-8") as file:
        rows = []
        for row in csv.DictReader(file):
            if row_value(row, "type") != "player":
                continue
            qid = row_value(row, "key_wikidata")
            if not qid:
                continue
            rows.append(
                ReepPersonCandidate(
                    reep_id=row_value(row, "reep_id") or "",
                    qid_wikidata=qid,
                    name=row_value(row, "name") or "",
                    full_name=row_value(row, "full_name"),
                    date_of_birth=row_value(row, "date_of_birth"),
                    nationality=row_value(row, "nationality"),
                    position=row_value(row, "position"),
                    key_transfermarkt=row_value(row, "key_transfermarkt"),
                    key_understat=row_value(row, "key_understat"),
                    key_fbref=row_value(row, "key_fbref"),
                    key_api_football=row_value(row, "key_api_football"),
                    key_sportmonks=row_value(row, "key_sportmonks"),
                    key_fotmob=row_value(row, "key_fotmob"),
                    key_sofascore=row_value(row, "key_sofascore"),
                    key_premier_league=row_value(row, "key_premier_league"),
                )
            )
        return rows


def load_team_provider_names(path: Path) -> dict[str, set[str]]:
    provider_names_by_transfermarkt: dict[str, set[str]] = {}
    with path.open(newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            key_transfermarkt = row_value(row, "key_transfermarkt")
            if not key_transfermarkt:
                continue
            names = {
                normalize_team(row_value(row, "name")),
                normalize_team(row_value(row, "key_clubelo")),
                normalize_team(row_value(row, "key_worldfootball")),
                normalize_team(row_value(row, "key_capology")),
            }
            names = {name for name in names if name}
            if names:
                provider_names_by_transfermarkt.setdefault(key_transfermarkt, set()).update(names)
        return provider_names_by_transfermarkt


def load_transfermarkt_roster_people(path: Path) -> dict[str, set[str]]:
    team_ids_by_player_tm: dict[str, set[str]] = {}
    with path.open(newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            player_tm = row_value(row, "player_transfermarkt_id")
            team_tm = row_value(row, "team_transfermarkt_id")
            if player_tm and team_tm:
                team_ids_by_player_tm.setdefault(player_tm, set()).add(team_tm)
    return team_ids_by_player_tm


def candidate_names(candidate: ReepPersonCandidate) -> list[str]:
    return [name for name in (candidate.name, candidate.full_name) if name]


def best_name_similarity(player_name: str, candidate: ReepPersonCandidate) -> float:
    return max((similarity(player_name, name) for name in candidate_names(candidate)), default=0.0)


def match_understat_to_reep(
    roster: list[UnderstatRosterPlayer],
    people: list[ReepPersonCandidate],
    team_names_by_tm: dict[str, set[str]] | None = None,
    roster_team_ids_by_player_tm: dict[str, set[str]] | None = None,
) -> list[UnderstatMatch]:
    team_names_by_tm = team_names_by_tm or {}
    roster_team_ids_by_player_tm = roster_team_ids_by_player_tm or {}
    by_understat = {person.key_understat: person for person in people if person.key_understat}
    by_normalized_name: dict[str, list[ReepPersonCandidate]] = {}
    by_name_token: dict[str, list[ReepPersonCandidate]] = {}
    for person in people:
        for name in candidate_names(person):
            normalized_name = normalize_text(name)
            by_normalized_name.setdefault(normalized_name, []).append(person)
            for token in useful_name_tokens(normalized_name):
                by_name_token.setdefault(token, []).append(person)
    unique_by_normalized_name: dict[str, ReepPersonCandidate] = {}
    for name, candidates_for_name in by_normalized_name.items():
        candidates_by_reep = {candidate.reep_id: candidate for candidate in candidates_for_name}
        if len(candidates_by_reep) == 1:
            unique_by_normalized_name[name] = next(iter(candidates_by_reep.values()))

    matches: list[UnderstatMatch] = []
    for row in roster:
        direct = by_understat.get(row.id_understat)
        if direct:
            matches.append(to_match(row, direct, "understat_id", 1.0))
            continue

        normalized_player_name = normalize_text(row.player_name)
        exact_unique = unique_by_normalized_name.get(normalized_player_name)
        if exact_unique:
            matches.append(to_match(row, exact_unique, "exact_unique_name", 0.96))
            continue

        candidates = by_normalized_name.get(normalized_player_name, [])
        if not candidates:
            candidates = top_name_candidates(
                row.player_name,
                candidate_pool(row.player_name, by_name_token),
                minimum_score=0.88,
            )

        scored: list[tuple[float, str, ReepPersonCandidate]] = []
        for candidate in candidates:
            name_score = best_name_similarity(row.player_name, candidate)
            team_score = team_similarity_for_candidate(
                row.team_name,
                candidate,
                team_names_by_tm,
                roster_team_ids_by_player_tm,
            )
            confidence = 0.82 * name_score + 0.18 * team_score
            method = "fuzzy_name_team"
            if team_score >= 0.98 and name_score >= 0.90:
                confidence += 0.04
                method = "transfermarkt_team_bridge"
            scored.append((min(confidence, 1.0), method, candidate))

        scored.sort(key=lambda item: item[0], reverse=True)
        if not scored or scored[0][0] < 0.94:
            matches.append(unmatched(row))
            continue
        if len(scored) > 1 and scored[0][0] - scored[1][0] < 0.03:
            matches.append(unmatched(row, method="ambiguous"))
            continue
        confidence, method, candidate = scored[0]
        matches.append(to_match(row, candidate, method, confidence))
    return matches


def top_name_candidates(
    player_name: str,
    people: list[ReepPersonCandidate],
    minimum_score: float,
) -> list[ReepPersonCandidate]:
    scored = [
        (best_name_similarity(player_name, person), person)
        for person in people
    ]
    return [person for score, person in scored if score >= minimum_score]


def useful_name_tokens(normalized_name: str) -> set[str]:
    return {token for token in normalized_name.split() if len(token) >= 4}


def candidate_pool(
    player_name: str,
    by_name_token: dict[str, list[ReepPersonCandidate]],
) -> list[ReepPersonCandidate]:
    tokens = useful_name_tokens(normalize_text(player_name))
    people_by_id: dict[str, ReepPersonCandidate] = {}
    for token in tokens:
        for person in by_name_token.get(token, []):
            if person.key_transfermarkt:
                people_by_id[person.reep_id] = person
    return list(people_by_id.values())


def team_similarity_for_candidate(
    understat_team_name: str,
    candidate: ReepPersonCandidate,
    team_names_by_tm: dict[str, set[str]],
    roster_team_ids_by_player_tm: dict[str, set[str]],
) -> float:
    if not candidate.key_transfermarkt:
        return 0.0
    team_ids = roster_team_ids_by_player_tm.get(candidate.key_transfermarkt, set())
    names = set()
    for team_id in team_ids:
        names.update(team_names_by_tm.get(team_id, set()))
    if not names:
        return 0.0
    understat_team = normalize_team(understat_team_name)
    return max((SequenceMatcher(None, understat_team, name).ratio() for name in names), default=0.0)


def to_match(
    row: UnderstatRosterPlayer,
    candidate: ReepPersonCandidate,
    method: str,
    confidence: float,
) -> UnderstatMatch:
    return UnderstatMatch(
        league_slug=row.league_slug,
        id_understat=row.id_understat,
        player_name=row.player_name,
        team_name=row.team_name,
        reep_id=candidate.reep_id,
        qid_wikidata=candidate.qid_wikidata,
        key_transfermarkt=candidate.key_transfermarkt,
        match_method=method,
        confidence=confidence,
        candidate_name=candidate.name,
    )


def unmatched(row: UnderstatRosterPlayer, method: str = "unmatched") -> UnderstatMatch:
    return UnderstatMatch(
        league_slug=row.league_slug,
        id_understat=row.id_understat,
        player_name=row.player_name,
        team_name=row.team_name,
        reep_id=None,
        qid_wikidata=None,
        key_transfermarkt=None,
        match_method=method,
        confidence=0.0,
        candidate_name=None,
    )


def write_matches_csv(matches: list[UnderstatMatch], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(UnderstatMatch.__dataclass_fields__))
        writer.writeheader()
        for match in matches:
            writer.writerow(match.__dict__)
