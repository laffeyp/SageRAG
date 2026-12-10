"""pack.db schema: the sole home for the pack.db DDL (spec section 1).

Bridge mappings for sqlite-vec and FTS5 live in WORKING_AGREEMENT.md.
"""
import sqlite3

import sqlite_vec


def connect(path):
    """Open a pack database with the sqlite-vec extension loaded."""
    conn = sqlite3.connect(path)
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)
    return conn


def create_schema(conn, dim):
    """Create sources, chunks, figures, vec_chunks, fts_chunks, and meta."""
    dim = int(dim)
    conn.executescript(
        f"""
        CREATE TABLE sources (
          id           INTEGER PRIMARY KEY,
          path         TEXT NOT NULL,
          rel_path     TEXT NOT NULL UNIQUE,
          content_hash TEXT NOT NULL
        );

        CREATE TABLE chunks (
          id          INTEGER PRIMARY KEY,
          source_id   INTEGER NOT NULL REFERENCES sources(id),
          text        TEXT NOT NULL,
          char_start  INTEGER NOT NULL,
          char_end    INTEGER NOT NULL,
          section     TEXT,
          kind        TEXT,
          page        INTEGER
        );

        CREATE TABLE figures (
          id         INTEGER PRIMARY KEY,
          source_id  INTEGER NOT NULL REFERENCES sources(id),
          page       INTEGER,
          bbox       TEXT,
          caption    TEXT,
          image_path TEXT NOT NULL,
          chunk_id   INTEGER REFERENCES chunks(id)
        );

        CREATE VIRTUAL TABLE vec_chunks USING vec0(
          embedding FLOAT[{dim}]
        );

        CREATE VIRTUAL TABLE fts_chunks USING fts5(
          text,
          content='chunks',
          content_rowid='id'
        );

        CREATE TABLE meta (
          key   TEXT PRIMARY KEY,
          value TEXT
        );
        """
    )
    conn.commit()
