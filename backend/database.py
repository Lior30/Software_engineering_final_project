import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

DATABASE_URL = os.getenv("DATABASE_URL")


def get_connection() -> Iterator[psycopg.Connection[dict[str, Any]]]:
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not configured in the root .env file.")

    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as connection:
        yield connection
