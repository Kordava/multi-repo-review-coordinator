"""Demonstrate a partially completed review package and two successive retries."""

from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys


HERE = Path(__file__).resolve().parent


def setup(directory):
    """Create independent synthetic repositories and one previously opened review."""
    directory.mkdir()
    database = directory / "simulator.sqlite"
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.executescript((HERE / "schema.sql").read_text())
        connection.executescript("""
            INSERT INTO repositories VALUES ('catalog'), ('checkout'), ('receipts');
            INSERT INTO branches VALUES
              ('catalog', 'main'), ('catalog', 'release/1.4'),
              ('checkout', 'main'), ('checkout', 'release/1.4'),
              ('receipts', 'release/1.4');
            INSERT INTO reviews VALUES (1, 'catalog', 'release/1.4', 'main');
        """)
    return database


def add_receipts_target(database):
    """Make the missing target available to the next run."""
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("INSERT INTO branches VALUES ('receipts', 'main')")


def review_rows(database):
    """Read the actual persisted reviews in creation order."""
    with closing(sqlite3.connect(database)) as connection:
        return connection.execute(
            "SELECT id, repository, source, target FROM reviews ORDER BY id"
        ).fetchall()


def run(installed, database, batch=HERE / "batch.json"):
    """Invoke the installed coordinator with the supplied inputs."""
    return subprocess.run(
        (installed, database, batch), capture_output=True, text=True, timeout=15
    )


def main():
    """Verify that each retry creates only the outstanding request."""
    installed = Path(sys.argv[1]).resolve()
    database = setup(Path("review-demo"))
    first = run(installed, database)
    assert (first.returncode, first.stderr, first.stdout.splitlines()) == (1, "", [
        "catalog release/1.4 -> main  existing  MR #1",
        "checkout release/1.4 -> main  created  MR #2",
        "receipts release/1.4 -> main  blocked  target branch missing",
    ]), first
    assert len(review_rows(database)) == 2

    add_receipts_target(database)
    second = run(installed, database)
    assert (second.returncode, second.stderr, second.stdout.splitlines()) == (0, "", [
        "catalog release/1.4 -> main  existing  MR #1",
        "checkout release/1.4 -> main  existing  MR #2",
        "receipts release/1.4 -> main  created  MR #3",
    ]), second
    reviewed = review_rows(database)
    assert reviewed == [
        (1, "catalog", "release/1.4", "main"),
        (2, "checkout", "release/1.4", "main"),
        (3, "receipts", "release/1.4", "main"),
    ]

    third = run(installed, database)
    assert (third.returncode, third.stderr, third.stdout) == (
        0, "", second.stdout.replace("created", "existing")
    ), third
    assert review_rows(database) == reviewed

    for result in (first, second, third):
        print(result.stdout, end="")
        print(f"Exit status: {result.returncode}\n")


if __name__ == "__main__":
    main()
