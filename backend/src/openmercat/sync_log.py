from openmercat.db import connect
from openmercat.ingest.reep import begin_sync_log, finish_sync_log


def begin_sync_log_autocommit(source: str, entity_type: str, entity_id: str | None) -> str:
    with connect() as conn:
        conn.autocommit = True
        return begin_sync_log(conn, source, entity_type, entity_id)


def finish_sync_log_autocommit(
    sync_id: str,
    status: str,
    rows_affected: int,
    error_msg: str | None = None,
) -> None:
    with connect() as conn:
        conn.autocommit = True
        finish_sync_log(conn, sync_id, status, rows_affected, error_msg)
