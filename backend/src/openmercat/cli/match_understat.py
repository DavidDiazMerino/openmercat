from pathlib import Path
from typing import Annotated

import typer
from psycopg.types.json import Jsonb

from openmercat.db import connect
from openmercat.matching.understat_reep import (
    load_reep_people,
    load_team_provider_names,
    load_transfermarkt_roster_people,
    load_understat_roster,
    match_understat_to_reep,
    write_matches_csv,
)

app = typer.Typer(no_args_is_help=True)


@app.command()
def match(
    understat_roster_csv: Annotated[Path, typer.Option(exists=True, readable=True)],
    reep_people_csv: Annotated[Path, typer.Option(exists=True, readable=True)],
    reep_teams_csv: Annotated[Path, typer.Option(exists=True, readable=True)],
    output_csv: Annotated[Path, typer.Option()],
    transfermarkt_roster_csv: Annotated[
        Path | None,
        typer.Option(exists=True, readable=True),
    ] = None,
    apply: Annotated[bool, typer.Option(help="Persist accepted id_understat mappings.")] = False,
) -> None:
    """Match Understat player IDs to Reep/QID and optionally persist accepted mappings."""
    roster = load_understat_roster(understat_roster_csv)
    people = load_reep_people(reep_people_csv)
    team_names_by_tm = load_team_provider_names(reep_teams_csv)
    roster_team_ids_by_player_tm = (
        load_transfermarkt_roster_people(transfermarkt_roster_csv)
        if transfermarkt_roster_csv
        else {}
    )
    matches = match_understat_to_reep(
        roster,
        people,
        team_names_by_tm=team_names_by_tm,
        roster_team_ids_by_player_tm=roster_team_ids_by_player_tm,
    )
    write_matches_csv(matches, output_csv)

    accepted = [match for match in matches if match.reep_id]
    typer.echo(
        f"Matched {len(accepted)}/{len(matches)} "
        f"({len(accepted) / len(matches):.2%}) Understat roster rows"
    )
    if not apply:
        typer.echo(f"Wrote match report: {output_csv}")
        return

    people_by_reep = {person.reep_id: person for person in people}
    with connect() as conn:
        for match_row in accepted:
            person = people_by_reep[match_row.reep_id]
            conn.execute(
                """
                INSERT INTO reep_people (
                  reep_id, qid_wikidata, entity_type, name, birth_date, nationality,
                  position, id_fbref, id_transfermarkt, id_understat, id_sofascore, raw
                )
                VALUES (%s, %s, 'player', %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (reep_id) DO UPDATE SET
                  qid_wikidata = EXCLUDED.qid_wikidata,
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
                    person.reep_id,
                    person.qid_wikidata,
                    person.name,
                    person.date_of_birth,
                    person.nationality,
                    person.position,
                    person.key_fbref,
                    person.key_transfermarkt,
                    match_row.id_understat,
                    person.key_sofascore,
                    Jsonb(person.__dict__),
                ),
            )
    typer.echo(f"Persisted {len(accepted)} accepted Understat mappings")
