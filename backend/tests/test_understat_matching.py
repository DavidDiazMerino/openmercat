from openmercat.matching.understat_reep import (
    ReepPersonCandidate,
    UnderstatRosterPlayer,
    match_understat_to_reep,
)


def candidate(**overrides: str | None) -> ReepPersonCandidate:
    data = {
        "reep_id": "reep_p1",
        "qid_wikidata": "Q1",
        "name": "Cole Palmer",
        "full_name": None,
        "date_of_birth": None,
        "nationality": None,
        "position": None,
        "key_transfermarkt": "568177",
        "key_understat": None,
        "key_fbref": None,
        "key_api_football": None,
        "key_sportmonks": None,
        "key_fotmob": None,
        "key_sofascore": None,
        "key_premier_league": None,
    }
    data.update(overrides)
    return ReepPersonCandidate(**data)


def test_match_prefers_direct_understat_id() -> None:
    matches = match_understat_to_reep(
        [
            UnderstatRosterPlayer(
                "premier-league",
                "999",
                "Different Name",
                "Chelsea",
                "M",
            )
        ],
        [candidate(key_understat="999")],
    )

    assert matches[0].match_method == "understat_id"
    assert matches[0].confidence == 1.0


def test_match_accepts_exact_unique_name() -> None:
    matches = match_understat_to_reep(
        [UnderstatRosterPlayer("premier-league", "999", "Cole Palmer", "Chelsea", "M")],
        [candidate()],
    )

    assert matches[0].match_method == "exact_unique_name"
    assert matches[0].qid_wikidata == "Q1"


def test_match_uses_transfermarkt_team_bridge_for_fuzzy_name() -> None:
    matches = match_understat_to_reep(
        [UnderstatRosterPlayer("premier-league", "999", "Cole J Palmer", "Chelsea", "M")],
        [candidate()],
        team_names_by_tm={"631": {"chelsea"}},
        roster_team_ids_by_player_tm={"568177": {"631"}},
    )

    assert matches[0].match_method == "transfermarkt_team_bridge"
    assert matches[0].confidence >= 0.94
