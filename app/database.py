"""Compatibility wrapper re-exporting database connection from app.config.database."""

from app.config.database import (
    client,
    db,
    test_connection as check_connection,
    get_db_status,
    is_replica_set,
    to_decimal,
    serialize_doc,
)


def close_connection():
    if client is not None:
        client.close()
