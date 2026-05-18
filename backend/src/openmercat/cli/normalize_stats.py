from typing import Annotated

import typer

from openmercat.db import connect
from openmercat.valuation.normalization import (
    normalize_sofascore_goalkeepers,
    normalize_understat_season,
)

app = typer.Typer(no_args_is_help=True)


@app.callback()
def main() -> None:
    """Stats normalization commands."""


@app.command()
def understat(
    season: Annotated[str, typer.Option(help="OpenMercat season label, e.g. 2025-26.")],
) -> None:
    """Calculate position-season percentiles for Understat metrics."""
    with connect() as conn:
        result = normalize_understat_season(conn, season)
    typer.echo(
        f"Normalized Understat season={season}: "
        f"seen={result.rows_seen}, updated={result.rows_updated}, groups={result.groups}"
    )


@app.command()
def sofascore_gk(
    season: Annotated[str, typer.Option(help="OpenMercat season label, e.g. 2025-26.")],
) -> None:
    """Calculate season percentiles for Sofascore goalkeeper metrics."""
    with connect() as conn:
        result = normalize_sofascore_goalkeepers(conn, season)
    typer.echo(
        f"Normalized Sofascore GK season={season}: "
        f"seen={result.rows_seen}, updated={result.rows_updated}, groups={result.groups}"
    )
