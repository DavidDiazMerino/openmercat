from pathlib import Path
from typing import Annotated

import typer

from openmercat.scrape.understat import (
    fetch_big_five_understat_players,
    write_understat_roster_csv,
    write_understat_stats_csv,
)

app = typer.Typer(no_args_is_help=True)


@app.command()
def export(
    roster_csv: Annotated[Path, typer.Option(help="Roster CSV output path.")],
    stats_csv: Annotated[Path, typer.Option(help="Stats CSV output path.")],
    understat_season: Annotated[int, typer.Option(help="Understat start-year season, e.g. 2025.")],
) -> None:
    """Export Big 5 player rosters and xG stats from Understat."""
    rows = fetch_big_five_understat_players(understat_season)
    if not rows:
        typer.echo("Error: Understat returned zero player rows", err=True)
        raise typer.Exit(code=1)
    write_understat_roster_csv(rows, roster_csv)
    write_understat_stats_csv(rows, stats_csv)
    typer.echo(f"Wrote {len(rows)} Understat rows")
    typer.echo(f"Roster CSV: {roster_csv}")
    typer.echo(f"Stats CSV: {stats_csv}")
