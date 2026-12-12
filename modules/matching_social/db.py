"""Database connection helper for modules/matching_social.

Uses core.database.get_db_connection when available in the integrated app,
and falls back to psycopg2 using DATABASE_URL when running standalone.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Iterator

from dotenv import load_dotenv

load_dotenv()


def get_db_connection():
    """Return a PostgreSQL connection with RealDictCursor."""
    try:
        from core.database import get_db_connection as core_get_db_connection

        return core_get_db_connection()
    except ImportError:
        import psycopg2
        from psycopg2.extras import RealDictCursor

        database_url = os.getenv("DATABASE_URL")
        if not database_url:
            raise RuntimeError("DATABASE_URL is not configured in environment or .env")
        return psycopg2.connect(database_url, cursor_factory=RealDictCursor)


@contextmanager
def db_cursor(commit: bool = False) -> Iterator:
    """Context manager yielding a RealDictCursor and safely closing connection."""
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        yield cur
        if commit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()
