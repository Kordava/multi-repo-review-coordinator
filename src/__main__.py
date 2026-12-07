"""Reconcile a batch of review requests against a local SQLite simulator."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys


def valid_name(value):
    """Recognize a nonempty printable repository or branch name."""
    return isinstance(value, str) and bool(value.strip()) and value.isprintable()


def load_batch(path):
    """Validate the entire batch before opening the simulator."""
    batch = json.loads(path.read_text(encoding="utf-8"))
    fields = {"source", "targets", "repositories"}
    if not isinstance(batch, dict) or batch.keys() != fields:
        raise ValueError("batch requires source, targets and repositories")
    if not valid_name(batch["source"]):
        raise ValueError("source must be a nonempty branch name")
    for field in ("targets", "repositories"):
        values = batch[field]
        if (
            not isinstance(values, list)
            or not values
            or not all(valid_name(value) for value in values)
            or len(values) != len(set(values))
        ):
            raise ValueError(f"{field} must contain distinct nonempty names")
    if batch["source"] in batch["targets"]:
        raise ValueError("source and target branches must differ")
    return batch


def reconcile_pair(database, repository, source, target):
    """Commit one review or explain why its target still needs attention."""
    key = (repository, source, target)
    try:
        with database:
            database.execute("BEGIN IMMEDIATE")
            existing = database.execute(
                "SELECT id FROM reviews WHERE repository = ? AND source = ? AND target = ?",
                key,
            ).fetchone()
            if existing is not None:
                return "existing", f"MR #{existing[0]}"

            found = database.execute(
                "SELECT 1 FROM repositories WHERE name = ?", (repository,)
            ).fetchone()
            if found is None:
                return "blocked", "repository missing"

            branches = {
                row[0]
                for row in database.execute(
                    "SELECT name FROM branches WHERE repository = ? AND name IN (?, ?)",
                    key,
                )
            }
            if source not in branches:
                return "blocked", "source branch missing"
            if target not in branches:
                return "blocked", "target branch missing"
            inserted = database.execute(
                "INSERT INTO reviews (repository, source, target) VALUES (?, ?, ?)", key
            )
            return "created", f"MR #{inserted.lastrowid}"
    except sqlite3.IntegrityError as error:
        return "blocked", f"creation refused ({error})"


def main():
    """Report each target and return a nonzero status for an incomplete package."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, help="existing simulator database")
    parser.add_argument("batch", type=Path, help="JSON file describing the review package")
    args = parser.parse_args()
    incomplete = False
    try:
        batch = load_batch(args.batch)
        source = batch["source"]
        database_uri = args.database.resolve().as_uri() + "?mode=rw"
        with closing(sqlite3.connect(database_uri, uri=True)) as database:
            database.execute("PRAGMA foreign_keys = ON")
            for repository in batch["repositories"]:
                for target in batch["targets"]:
                    status, detail = reconcile_pair(database, repository, source, target)
                    print(f"{repository} {source} -> {target}  {status}  {detail}")
                    incomplete |= status == "blocked"
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"multi-repo-review-coordinator: {error}", file=sys.stderr)
        return 2
    return int(incomplete)


if __name__ == "__main__":
    sys.exit(main())
