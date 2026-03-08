"""Shared test fixtures."""

import sqlite3
import tempfile
from pathlib import Path

import pytest

from storage.db import Storage


@pytest.fixture
def tmp_db(tmp_path):
    """In-memory-like SQLite storage using a temp file."""
    db_path = tmp_path / "test.db"
    return Storage(db_path=db_path)


@pytest.fixture
def tmp_db_path(tmp_path):
    """Return just the path for tests that need to create Storage themselves."""
    return tmp_path / "test.db"
