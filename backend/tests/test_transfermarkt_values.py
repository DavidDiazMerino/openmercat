import pytest

from openmercat.scrape.transfermarkt_values import TransfermarktValueError, parse_market_value_eur


def test_parse_market_value_millions() -> None:
    assert parse_market_value_eur("<span>€200.00m</span>") == 200_000_000


def test_parse_market_value_thousands() -> None:
    assert parse_market_value_eur("<span>€450k</span>") == 450_000


def test_parse_market_value_billions() -> None:
    assert parse_market_value_eur("<span>€1.2bn</span>") == 1_200_000_000


def test_parse_market_value_requires_value() -> None:
    with pytest.raises(TransfermarktValueError):
        parse_market_value_eur("<html>No value</html>")
