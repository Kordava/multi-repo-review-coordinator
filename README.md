# Multi-Repo Review Coordinator

A release engineer can open the missing merge requests for a release across
several repositories and see which targets still need attention. The demo uses
a synthetic review service backed by a local SQLite database. For release
`release/1.4` targeting `main`, the first run reports an existing request in
`catalog`, creates one in `checkout`, and reports a missing branch in
`receipts`. After the branch appears, the next run opens only the
`receipts` request. [Run and verify the demo](#run-and-verify-the-demo).

## Run and verify the demo

Use CPython 3.12.x and a POSIX shell with `mktemp`. The demo and tests were
verified on Linux with CPython 3.12.3 and SQLite 3.45.1. From the repository
root, install the command as a Python zipapp and run the demo outside the
source tree.

```sh
project_dir=$PWD
demo_dir=$(mktemp -d)
mkdir "$demo_dir/bin"
python3.12 -B -m zipapp src \
  -p '/usr/bin/env python3.12' -o "$demo_dir/bin/multi-repo-review-coordinator"

(
  set -e
  cd "$demo_dir"
  python3.12 -B "$project_dir/examples/demo.py" ./bin/multi-repo-review-coordinator
)
```

The demo asserts that the database contains two open requests after the first
run, three after the retry, and the same three after a third run. The three
invocations exit with `1`, `0`, and `0` respectively. The demo leaves the
database in `$demo_dir/review-demo` for inspection. Run the full suite from
the repository root.

```sh
python3.12 -B -m unittest discover -s tests -v
```

## Input and exit status

Run `multi-repo-review-coordinator DATABASE BATCH.json` with an existing
simulator database using the [SQLite schema](examples/schema.sql) and a JSON
batch like the [demo batch](examples/batch.json). A batch has one source
branch, a list of distinct target branches, and a list of distinct
repository names. Each row reports the repository, source, target, status,
and reason or request ID.

- `0` means every target has an open review.
- `1` means at least one target is blocked. Successful requests remain open.
- `2` means the input is invalid or an operational error interrupted the run.
  After correcting the error, run the same batch again to fill outstanding targets.

## Why retries use the exact review identity

A failed insert can mean a policy rejection. Reusing the failure as evidence
that the request already exists would hide an incomplete release.
The [coordinator](src/__main__.py) looks up the exact repository and branch
pair in a SQLite write transaction and commits each successful target
independently. A unique constraint protects the same pair across concurrent
runs. The [CLI tests](tests/test_cli.py) exercise a refused insert, independent
targets, and two processes retrying the same batch.
