"""The V3 example is archived: what the V3 package scripts say and return when its directory is not in the tree.

`examples/sic-buck-400v-200v-5kw-v3` left the working tree in version 0.2.1 together with the generated outputs of the
other buck examples.  The scripts that verify or assemble the V3 package read that directory, so without it they
cannot do their work; they stop here with an explanation and exit code 3 instead of failing at their first file read.
"""
from __future__ import annotations

import sys
from pathlib import Path

EXIT_ARCHIVED = 3
ARCHIVE_COMMIT = '24fbfeeaa0acd66eef4a2ff6ce05de965b09d7c0'
V3_DIRECTORY = 'examples/sic-buck-400v-200v-5kw-v3'


def message() -> str:
    return (f'{V3_DIRECTORY} is not in the working tree: the V3 example was archived in version 0.2.1.\n'
            f'It is complete at commit {ARCHIVE_COMMIT} (see docs/history/README.md). To restore it into this checkout:\n'
            f'  git checkout {ARCHIVE_COMMIT} -- {V3_DIRECTORY}\n'
            f'(in a shallow clone first: git fetch --depth 1 origin {ARCHIVE_COMMIT})\n'
            f'Nothing was verified or written. Exit code {EXIT_ARCHIVED}.')


def require_example(example: Path) -> None:
    """Exit with EXIT_ARCHIVED and the explanation when the V3 example directory is absent."""
    if not Path(example).is_dir():
        print(message(), file=sys.stderr)
        raise SystemExit(EXIT_ARCHIVED)
