"""Persistent local saves and Saved Terms window preferences."""

from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
import sqlite3
import time


@dataclass(frozen=True)
class SavedTerm:
    id: int
    text: str
    meaning: str
    saved_at: int
    source: str | None = None


@dataclass(frozen=True)
class SavedTermsView:
    sort: str = "By date"
    density: str = "Compact"
    width: int = 620
    height: int = 560


class SavedTermsStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    @contextmanager
    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=1.0)) as conn, conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS saved_terms (
                    id INTEGER PRIMARY KEY,
                    text TEXT NOT NULL,
                    text_key TEXT NOT NULL,
                    meaning TEXT NOT NULL,
                    saved_at INTEGER NOT NULL,
                    source TEXT,
                    UNIQUE (text_key, meaning)
                );
                CREATE TABLE IF NOT EXISTS saved_terms_view (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    sort TEXT NOT NULL,
                    density TEXT NOT NULL,
                    width INTEGER NOT NULL,
                    height INTEGER NOT NULL
                );
                """
            )
            has_source_column = "SELECT 1 FROM pragma_table_info('saved_terms') WHERE name = 'source'"
            if not conn.execute(has_source_column).fetchone():
                # Recheck under a write lock in case another connection migrated it.
                conn.execute("BEGIN IMMEDIATE")
                if not conn.execute(has_source_column).fetchone():
                    conn.execute("ALTER TABLE saved_terms ADD COLUMN source TEXT")
                conn.commit()
            yield conn

    def save(self, text: str, meaning: str, *, source: str | None = None) -> bool:
        """Return whether a new entry was added. Distinct meanings can share a term."""
        key = " ".join(text.casefold().split())
        meaning = meaning.strip()
        if not key or not meaning:
            return False
        with self._connect() as conn:
            result = conn.execute(
                """
                INSERT INTO saved_terms (text, text_key, meaning, saved_at, source) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (text_key, meaning) DO NOTHING
                """,
                (text, key, meaning, int(time.time()), source),
            )
            if not result.rowcount and source is not None:
                conn.execute(
                    "UPDATE saved_terms SET source = ? WHERE text_key = ? AND meaning = ? AND source IS NULL",
                    (source, key, meaning),
                )
            return result.rowcount > 0

    def list(self) -> list[SavedTerm]:
        with self._connect() as conn:
            return [
                SavedTerm(*row)
                for row in conn.execute(
                    "SELECT id, text, meaning, saved_at, source FROM saved_terms ORDER BY saved_at DESC, id DESC"
                )
            ]

    def delete(self, entry_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM saved_terms WHERE id = ?", (entry_id,))

    def load_view(self) -> SavedTermsView:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT sort, density, width, height FROM saved_terms_view WHERE id = 1"
            ).fetchone()
        return SavedTermsView(*row) if row else SavedTermsView()

    def save_view(self, view: SavedTermsView) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO saved_terms_view (id, sort, density, width, height) VALUES (1, ?, ?, ?, ?)
                ON CONFLICT (id) DO UPDATE SET sort=excluded.sort, density=excluded.density,
                                              width=excluded.width, height=excluded.height
                """,
                (view.sort, view.density, view.width, view.height),
            )
