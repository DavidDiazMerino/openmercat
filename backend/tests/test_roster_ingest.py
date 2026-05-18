from openmercat.ingest.rosters import parse_roster_row


def test_parse_roster_row_accepts_provider_specific_ids() -> None:
    row = {
        "league_slug": "premier-league",
        "id_fbref": "dc7f8a28",
        "team_id_fbref": "cff3d9bb",
        "player_name": "Cole Palmer",
        "position": "AM",
    }

    parsed = parse_roster_row(row, season="2024-25", source="fbref")

    assert parsed is not None
    assert parsed.league_slug == "premier-league"
    assert parsed.player_source_id == "dc7f8a28"
    assert parsed.team_source_id == "cff3d9bb"


def test_parse_roster_row_accepts_understat_ids() -> None:
    row = {
        "league_slug": "premier-league",
        "id_understat": "8260",
        "team_name": "Manchester City",
        "player_name": "Erling Haaland",
        "position": "F S",
    }

    parsed = parse_roster_row(row, season="2025-26", source="understat")

    assert parsed is not None
    assert parsed.player_source_id == "8260"
    assert parsed.team_name == "Manchester City"


def test_parse_roster_row_skips_incomplete_rows() -> None:
    assert (
        parse_roster_row({"player_name": "Missing ids"}, season="2024-25", source="fbref")
        is None
    )
