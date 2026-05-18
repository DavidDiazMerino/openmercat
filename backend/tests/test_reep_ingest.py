from openmercat.ingest.reep import normalize_position, parse_person, target_competitions


def test_parse_person_skips_non_players() -> None:
    row = {
        "reep_id": "reep_c12345678",
        "type": "coach",
        "key_wikidata": "Q1",
        "name": "Coach",
    }

    assert parse_person(row) is None


def test_parse_person_requires_wikidata_qid() -> None:
    row = {
        "reep_id": "reep_p12345678",
        "type": "player",
        "name": "Missing QID",
    }

    assert parse_person(row) is None


def test_parse_person_maps_core_provider_ids() -> None:
    row = {
        "reep_id": "reep_p2804f5db",
        "type": "player",
        "key_wikidata": "Q99760796",
        "name": "Cole Palmer",
        "date_of_birth": "2002-05-06",
        "nationality": "England",
        "position": "AM",
        "key_transfermarkt": "568177",
        "key_fbref": "dc7f8a28",
        "key_understat": "8260",
        "key_sofascore": "982780",
    }

    person = parse_person(row)

    assert person is not None
    assert person.qid_wikidata == "Q99760796"
    assert person.position == "MID"
    assert person.key_transfermarkt == "568177"
    assert person.key_fbref == "dc7f8a28"
    assert person.key_understat == "8260"


def test_normalize_position_minimum_groups() -> None:
    assert normalize_position("GK") == "GK"
    assert normalize_position("CB") == "DEF"
    assert normalize_position("DM") == "MID"
    assert normalize_position("ST") == "FWD"
    assert normalize_position("Wingback") is None


def test_target_competitions_detects_big_five_by_fbref_key() -> None:
    rows = [
        {"reep_id": "reep_l1", "name": "Premier League", "key_fbref": "9"},
        {"reep_id": "reep_l2", "name": "Eredivisie", "key_fbref": "23"},
        {"reep_id": "reep_l3", "name": "La Liga", "key_fbref": "12"},
    ]

    result = target_competitions(rows)

    assert [target.slug for target, _ in result] == ["premier-league", "la-liga"]
