"""Atomic file writes (#176): a reader in another process sees the old file or the new, never half.

The recorders rewrite a day's file while the bot, the monitor and the books read it. Written in
place, a reader could open it mid-write (duckdb: "No magic bytes found at end of file", "too
small to be a Parquet file"). Every store write here goes to a temporary file in the same
folder (so the rename stays on one filesystem), then moved into place with `os.replace`, which
is atomic. The temporary name starts with a dot and ends in `.tmp`, so no reader's `*.parquet`
or `*.json` pattern ever matches it, and each write has its own (two writers never share one).
On any error the temporary file is removed and the target is left as it was.

Readers open the file once (`read_parquet`): pyarrow and duckdb, given a path, open it again
between its footer and its data, and a replace in between mixes two versions.
"""

import os
import tempfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

TMP_SUFFIX = ".tmp"
MODE = 0o644
"""A plain write's mode (`mkstemp` makes 0600): the other containers must read the file."""


@contextmanager
def replacing(path: Path) -> Iterator[Path]:
    """A temporary path beside `path` to write; moved onto `path` when the block ends cleanly,
    removed when it raises."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=TMP_SUFFIX)
    os.close(fd)
    tmp = Path(name)
    try:
        yield tmp
        tmp.chmod(MODE)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def write_parquet(path: Path, table: pa.Table, **options: Any) -> None:
    """`pq.write_table`, atomically."""
    with replacing(path) as tmp:
        pq.write_table(table, tmp, **options)


def write_text(path: Path, text: str) -> None:
    """`Path.write_text` (UTF-8), atomically."""
    with replacing(path) as tmp:
        tmp.write_text(text, encoding="utf-8")


def read_parquet(
    path: Path, columns: Sequence[str] | None = None, *, use_threads: bool = True
) -> pa.Table:
    """`pq.read_table` through one open file: the whole read sees one version of the file.

    Given a path, pyarrow (and duckdb) open the file more than once, for its footer and then for
    its data; a replace in between pairs the old footer with the new data ("Unexpected end of
    stream", "Couldn't deserialize thrift"). An open file keeps the version it opened, so a
    replace mid-read does not touch it. `use_threads=False` reads in the calling thread: a
    small file read in a loop gains nothing from pyarrow's thread pool.
    """
    with path.open("rb") as handle:
        return pq.read_table(
            handle, columns=None if columns is None else list(columns), use_threads=use_threads
        )
