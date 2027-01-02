"""The tables of a pack, and opening one with sqlite-vec loaded."""

from __future__ import annotations

import sqlite3
from enum import StrEnum
from pathlib import Path

import sqlite_vec

# Titles are indexed, pages stored, picture labels left out and short sections joined.
# A pack at an older version is built again.
SCHEMA_VERSION = "4"

# The keyword index, over the title path and the text in `chunks`. `porter` matches a word in
# all its forms: `dependency` finds `dependencies`. A pack with an older index gets this one at
# its next build, from the text it holds, so SCHEMA_VERSION stays.
TOKENIZER = "porter unicode61"
CREATE_KEYWORD_INDEX = f"""
CREATE VIRTUAL TABLE fts_chunks USING fts5(
  title,
  text,
  content='chunks',
  content_rowid='id',
  tokenize='{TOKENIZER}'
)
"""


class MetaKey(StrEnum):
    """The keys of the `meta` table."""

    RECIPE = "recipe"  # what an unfinished pack is being built with
    SCHEMA_VERSION = "schema_version"
    EMBEDDING_MODEL = "embedding_model"
    EMBEDDING_DIM = "embedding_dim"
    VOCAB_VERSION = "vocab_version"


def connect(path: Path | str) -> sqlite3.Connection:
    """Open a pack database with the sqlite-vec extension loaded."""
    conn = sqlite3.connect(path)
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)
    return conn


def create_schema(conn: sqlite3.Connection, dim: int) -> None:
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
          page        INTEGER,
          title       TEXT,            -- the title path: book > part > chapter > section
          part        INTEGER          -- for a source without pages: its numbered part
        );

        -- Every page of a source, whole; or, for a source without pages, its numbered
        -- parts of about a page each.
        CREATE TABLE pages (
          source_id  INTEGER NOT NULL REFERENCES sources(id),
          number     INTEGER NOT NULL,
          text       TEXT NOT NULL,
          PRIMARY KEY (source_id, number)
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

        CREATE INDEX chunks_source ON chunks(source_id);

        CREATE VIRTUAL TABLE vec_chunks USING vec0(
          embedding FLOAT[{dim}]
        );

        {CREATE_KEYWORD_INDEX};

        CREATE TABLE meta (
          key   TEXT PRIMARY KEY,
          value TEXT
        );
        """
    )
    conn.commit()
