from datetime import UTC, datetime, timedelta

from openmercat.valuation.engine import (
    ensure_template_values,
    stats_source_for_template,
    template_values_are_current,
    validate_weights,
    weighted_value,
)
from openmercat.valuation.normalization import (
    normalize_understat_position,
    percentile_rank,
    sofascore_gk_metric_value,
)


def test_percentile_rank_uses_position_distribution() -> None:
    assert percentile_rank(10, [0, 5, 10, 20]) == 66.6667
    assert percentile_rank(20, [0, 5, 10, 20]) == 100.0


def test_normalize_understat_position_codes() -> None:
    assert normalize_understat_position("F S") == "FWD"
    assert normalize_understat_position("M S") == "MID"
    assert normalize_understat_position("D M S") == "DEF"


def test_weighted_value_ignores_missing_metrics_and_renormalizes() -> None:
    assert (
        weighted_value(
            {"xg": 100, "goals": 50, "minutes": None},
            {"xg": 0.5, "goals": 0.3, "minutes": 0.2},
        )
        == 81.25
    )


def test_validate_weights_requires_sum_one() -> None:
    try:
        validate_weights({"xg": 0.5})
    except ValueError as exc:
        assert "sum to 1.0" in str(exc)
    else:
        raise AssertionError("Expected ValueError")


def test_validate_weights_rejects_unknown_metrics() -> None:
    try:
        validate_weights({"xg": 0.5, "made_up": 0.5})
    except ValueError as exc:
        assert "unknown weight metrics" in str(exc)
    else:
        raise AssertionError("Expected ValueError")


class FakeResult:
    def __init__(self, row: dict | None = None, rows: list[dict] | None = None):
        self.row = row
        self.rows = rows or []

    def fetchone(self) -> dict | None:
        return self.row

    def fetchall(self) -> list[dict]:
        return self.rows


class FakeValuationConnection:
    def __init__(self, latest_fetched_at: datetime, oldest_computed_at: datetime | None):
        self.latest_fetched_at = latest_fetched_at
        self.oldest_computed_at = oldest_computed_at
        self.executed_sql: list[str] = []

    def execute(self, sql: str, params: tuple | None = None) -> FakeResult:
        self.executed_sql.append(sql)
        if "max(fetched_at)" in sql:
            return FakeResult({"latest_fetched_at": self.latest_fetched_at})
        if "min(computed_at)" in sql:
            return FakeResult(
                {
                    "value_count": 1 if self.oldest_computed_at else 0,
                    "oldest_computed_at": self.oldest_computed_at,
                }
            )
        if "FROM computed_values cv" in sql:
            return FakeResult({"exists": 1})
        if "SELECT DISTINCT ON (ps.player_id)" in sql:
            return FakeResult(rows=[])
        return FakeResult()


def test_template_values_are_current_when_computed_after_latest_stats() -> None:
    latest_stats = datetime(2026, 5, 7, tzinfo=UTC)
    conn = FakeValuationConnection(latest_stats, latest_stats + timedelta(seconds=1))

    assert template_values_are_current(conn, "template-id", "2025-26", "FWD") is True


def test_ensure_template_values_skips_fresh_computation() -> None:
    latest_stats = datetime(2026, 5, 7, tzinfo=UTC)
    conn = FakeValuationConnection(latest_stats, latest_stats + timedelta(seconds=1))

    assert (
        ensure_template_values(
            conn,
            template_id="template-id",
            season="2025-26",
            position="FWD",
            league_slug=None,
            weights={"xg": 1.0},
        )
        == 0
    )
    assert not any("SELECT DISTINCT ON (ps.player_id)" in sql for sql in conn.executed_sql)


def test_ensure_template_values_recomputes_stale_values() -> None:
    latest_stats = datetime(2026, 5, 7, tzinfo=UTC)
    conn = FakeValuationConnection(latest_stats, latest_stats - timedelta(seconds=1))

    assert (
        ensure_template_values(
            conn,
            template_id="template-id",
            season="2025-26",
            position="FWD",
            league_slug=None,
            weights={"xg": 1.0},
        )
        == 0
    )
    assert any("SELECT DISTINCT ON (ps.player_id)" in sql for sql in conn.executed_sql)


def test_gk_templates_use_sofascore_source() -> None:
    assert stats_source_for_template("GK") == "sofascore"
    assert stats_source_for_template("FWD") == "understat"
    assert stats_source_for_template(None) == "understat"


def test_sofascore_gk_metric_value_reads_json_metrics() -> None:
    row = {"minutes": 900, "metrics": {"save_percent": 75.5}}
    assert sofascore_gk_metric_value(row, "minutes") == 900
    assert sofascore_gk_metric_value(row, "save_percent") == 75.5
