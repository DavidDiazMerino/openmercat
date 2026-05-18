from __future__ import annotations

import re

import requests

TRANSFERMARKT_PROFILE_URL = "https://www.transfermarkt.com/-/profil/spieler/{player_id}"


class TransfermarktValueError(RuntimeError):
    pass


def parse_market_value_eur(html: str) -> int:
    match = re.search(r"€\s?([0-9]+(?:[.,][0-9]+)?)\s?([kmb])", html, flags=re.I)
    if not match:
        raise TransfermarktValueError("Could not find market value in Transfermarkt page")
    amount = float(match.group(1).replace(",", "."))
    suffix = match.group(2).lower()
    multiplier = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}[suffix]
    return int(amount * multiplier)


def fetch_transfermarkt_market_value(player_transfermarkt_id: str) -> int:
    response = requests.get(
        TRANSFERMARKT_PROFILE_URL.format(player_id=player_transfermarkt_id),
        headers={
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        },
        timeout=30,
    )
    response.raise_for_status()
    return parse_market_value_eur(response.text)
