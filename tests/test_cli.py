"""Exercise the installed review coordinator and inspect its persisted effects."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipapp

from examples.demo import HERE, add_receipts_target, review_rows, run, setup


class ReviewCliTests(unittest.TestCase):
    """Verify independent outcomes, validation, and duplicate prevention."""

    def setUp(self):
        """Install the CLI and seed a fresh simulator for each test."""
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.directory = directory
        self.cli = directory / "review"
        zipapp.create_archive(HERE.parent / "src", self.cli, interpreter=sys.executable)
        self.database = setup(directory / "data")

    def test_partial_run_and_retry(self):
        """Persist the initial success and create the missing review on the next run."""
        first = run(self.cli, self.database)
        self.assertEqual(first.returncode, 1, first.stderr)
        self.assertIn("checkout release/1.4 -> main  created  MR #2", first.stdout)
        self.assertIn("receipts release/1.4 -> main  blocked  target branch missing", first.stdout)
        self.assertEqual([row[1] for row in review_rows(self.database)], ["catalog", "checkout"])

        add_receipts_target(self.database)
        second = run(self.cli, self.database)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(second.stdout.count("  created  "), 1)
        self.assertIn("receipts release/1.4 -> main  created  MR #3", second.stdout)
        self.assertEqual([row[1] for row in review_rows(self.database)], [
            "catalog", "checkout", "receipts"
        ])

    def test_refusal_preserves_other_targets(self):
        """Report a refused insert as blocked and complete a later target in the same repository."""
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.executescript("""
                INSERT INTO branches VALUES ('checkout', 'staging');
                CREATE TRIGGER refuse_main BEFORE INSERT ON reviews
                WHEN NEW.repository = 'checkout' AND NEW.target = 'main'
                BEGIN
                    SELECT RAISE(ABORT, 'review creation is disabled');
                END;
            """)
        batch = self.directory / "batch.json"
        batch.write_text(json.dumps({
            "source": "release/1.4", "targets": ["main", "staging"], "repositories": ["checkout"]
        }))
        result = run(self.cli, self.database, batch)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("main  blocked  creation refused (review creation is disabled)", result.stdout)
        self.assertIn("staging  created  MR #2", result.stdout)
        self.assertEqual(review_rows(self.database)[1:], [(2, "checkout", "release/1.4", "staging")])

    def test_simultaneous_retries_do_not_duplicate_reviews(self):
        """Keep exactly one review per pair when two processes reconcile the same package."""
        add_receipts_target(self.database)
        command = (self.cli, self.database, HERE / "batch.json")
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as first:
            second = run(self.cli, self.database)
            stdout, stderr = first.communicate(timeout=15)
        self.assertEqual((first.returncode, second.returncode), (0, 0), (stderr, second.stderr))
        self.assertEqual((stdout + second.stdout).count("  created  "), 2)
        self.assertEqual(len(review_rows(self.database)), 3)

    def test_invalid_batch_leaves_database_unchanged(self):
        """Reject duplicate targets before performing any write."""
        batch = self.directory / "batch.json"
        batch.write_text(json.dumps({
            "source": "release/1.4", "targets": ["main", "main"], "repositories": ["checkout"]
        }))
        result = run(self.cli, self.database, batch)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertEqual(review_rows(self.database), [(1, "catalog", "release/1.4", "main")])
