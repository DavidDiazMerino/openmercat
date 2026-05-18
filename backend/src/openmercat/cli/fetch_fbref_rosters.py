from pathlib import Path
from typing import Annotated

import typer

from openmercat.scrape.fbref_rosters import (
    fbref_big5_standard_url,
    fetch_big5_roster_csv,
    html_file_to_roster_csv,
)

app = typer.Typer(no_args_is_help=True)


@app.command()
def fetch(
    output: Annotated[
        Path,
        typer.Option(help="Output CSV path for openmercat-roster-import."),
    ],
    input_html: Annotated[
        Path | None,
        typer.Option(
            exists=True,
            readable=True,
            help="Parse a saved FBref HTML page instead of fetching live.",
        ),
    ] = None,
    season: Annotated[str, typer.Option()] = "2024-25",
    min_delay_seconds: Annotated[float, typer.Option(min=3.0)] = 3.0,
) -> None:
    """Fetch the FBref Big 5 standard player table and export roster CSV."""
    if input_html:
        row_count = html_file_to_roster_csv(input_html=input_html, output=output)
        typer.echo(f"Wrote {row_count} roster rows to {output}")
        return

    url = fbref_big5_standard_url(season)
    typer.echo(f"Fetching FBref roster source: {url}")
    try:
        row_count = fetch_big5_roster_csv(
            season=season,
            output=output,
            min_delay_seconds=min_delay_seconds,
        )
    except RuntimeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"Wrote {row_count} roster rows to {output}")
