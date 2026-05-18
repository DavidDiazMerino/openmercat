from pathlib import Path
from typing import Annotated

import typer

from openmercat.scrape.sofascore_gk import (
    fetch_big_five_sofascore_goalkeepers,
    write_sofascore_goalkeeper_csv,
)

app = typer.Typer(no_args_is_help=True)


@app.command()
def export(
    output_csv: Annotated[Path, typer.Option(help="Goalkeeper stats CSV output path.")],
    sofascore_year: Annotated[str, typer.Option(help="Sofascore season label, e.g. 25/26.")],
) -> None:
    """Export Big 5 goalkeeper stats from Sofascore."""
    rows = fetch_big_five_sofascore_goalkeepers(sofascore_year)
    if not rows:
        typer.echo("Error: Sofascore returned zero goalkeeper rows", err=True)
        raise typer.Exit(code=1)
    write_sofascore_goalkeeper_csv(rows, output_csv)
    typer.echo(f"Wrote {len(rows)} Sofascore goalkeeper rows")
    typer.echo(f"Stats CSV: {output_csv}")
