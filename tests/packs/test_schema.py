"""Sprint 001: the pack.db schema, with real sqlite-vec and FTS5 round-trips."""
import pytest
from sqlite_vec import serialize_float32

from sagerag.packs.schema import connect, create_schema

DIM = 768


def _vec(hot, other=0.0):
    v = [other] * DIM
    v[hot] = 1.0
    return serialize_float32(v)


@pytest.fixture
def conn(tmp_path):
    c = connect(str(tmp_path / "pack.db"))
    create_schema(c, DIM)
    c.execute(
        "INSERT INTO sources(id, path, rel_path, content_hash) VALUES (1, '/a/doc.md', 'doc.md', 'h')"
    )
    c.executemany(
        "INSERT INTO chunks(id, source_id, text, char_start, char_end, section) VALUES (?,?,?,?,?,?)",
        [
            (1, 1, "the quick brown fox jumps", 0, 25, "A"),
            (2, 1, "a lazy dog sleeps under zebrawood", 26, 59, "B"),
        ],
    )
    c.execute("INSERT INTO vec_chunks(rowid, embedding) VALUES (1, ?)", (_vec(0),))
    c.execute("INSERT INTO vec_chunks(rowid, embedding) VALUES (2, ?)", (_vec(1),))
    # External-content FTS5 does not populate itself; see the bridge mapping.
    c.execute("INSERT INTO fts_chunks(rowid, text) SELECT id, text FROM chunks")
    c.commit()
    yield c
    c.close()


def test_five_tables_exist(conn):
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
    assert {"sources", "chunks", "vec_chunks", "fts_chunks", "meta"} <= names


def test_figures_table_and_chunk_kind(conn):
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
    assert "figures" in names
    cols = {r[1]: r for r in conn.execute("PRAGMA table_info(figures)")}
    assert set(cols) == {"id", "source_id", "page", "bbox", "caption", "image_path", "chunk_id"}
    assert cols["image_path"][3] == 1  # NOT NULL
    assert "kind" in {r[1] for r in conn.execute("PRAGMA table_info(chunks)")}
    conn.execute("UPDATE chunks SET kind = 'figure_caption' WHERE id = 1")
    conn.execute(
        "INSERT INTO figures(source_id, page, bbox, caption, image_path, chunk_id) "
        "VALUES (1, 3, '{}', 'c', 'figures/1.png', 1)"
    )


def test_virtual_table_declarations(conn):
    sql = dict(conn.execute("SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL"))
    assert "vec0" in sql["vec_chunks"]
    assert "FLOAT[768]" in sql["vec_chunks"]
    assert "fts5" in sql["fts_chunks"]
    assert "content='chunks'" in sql["fts_chunks"]
    assert "content_rowid='id'" in sql["fts_chunks"]


def test_knn_returns_nearest_chunk_first(conn):
    q = _vec(0, other=0.001)  # close to chunk 1's vector
    rows = conn.execute(
        "SELECT rowid, distance FROM vec_chunks WHERE embedding MATCH :q AND k = :k ORDER BY distance",
        {"q": q, "k": 2},
    ).fetchall()
    assert [r[0] for r in rows] == [1, 2]
    assert rows[0][1] < rows[1][1]


def test_knn_limit_form_also_accepted(conn):
    rows = conn.execute(
        "SELECT rowid FROM vec_chunks WHERE embedding MATCH :q ORDER BY distance LIMIT :k",
        {"q": _vec(1, other=0.001), "k": 1},
    ).fetchall()
    assert rows == [(2,)]


def test_fts_match_returns_only_chunk_b(conn):
    ids = [r[0] for r in conn.execute("SELECT rowid FROM fts_chunks WHERE fts_chunks MATCH 'zebrawood'")]
    assert ids == [2]


def test_bm25_returns_a_score(conn):
    rows = conn.execute(
        "SELECT rowid, bm25(fts_chunks) FROM fts_chunks WHERE fts_chunks MATCH 'zebrawood'"
    ).fetchall()
    assert len(rows) == 1 and rows[0][0] == 2
    assert isinstance(rows[0][1], float)


def test_wrong_dimension_rejected(conn):
    with pytest.raises(Exception, match="Dimension mismatch"):
        conn.execute("INSERT INTO vec_chunks(rowid, embedding) VALUES (3, ?)", (serialize_float32([1.0, 2.0]),))
