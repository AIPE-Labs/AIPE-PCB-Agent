"""The files kept from the two older buck examples, checked against a stored SHA-256 manifest.

    python -m automation.verification.kept_examples            # compare; exit 0 unchanged, 1 changed
    python -m automation.verification.kept_examples --write    # rewrite the manifest after a deliberate change

Since version 0.2.1 only the input and record files the test suite reads remain of `examples/buck-48v-24v-1kw` and
`examples/sic-buck-400v-200v-5kw`; the generated outputs and the whole V3 example were archived out of the working
tree (docs/history/README.md says where and how to restore them).  The V3 package verification used to guard these
older designs with a `git diff` against a baseline commit, which reports every archived file as changed and needs the
full history.  This manifest replaces that comparison: it names every kept file with its size and digest, a test in
the normal suite fails when a file is changed, added or removed without the manifest, and the same function is what
`automation.sic_v3.verify_package` calls for its `historical_designs_unchanged` check.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HISTORICAL = ('examples/buck-48v-24v-1kw', 'examples/sic-buck-400v-200v-5kw')
MANIFEST = ROOT / 'examples/kept-buck-files.sha256.json'
IGNORED_SUFFIXES = ('.lck', '.kicad_prl', '.pyc')


def current() -> dict:
    """{relative posix path: {bytes, sha256}} of every file under the historical example directories."""
    files = {}
    for base in HISTORICAL:
        for path in sorted((ROOT / base).rglob('*')):
            if path.is_file() and not path.name.endswith(IGNORED_SUFFIXES) and '__pycache__' not in path.parts:
                data = path.read_bytes()
                files[path.relative_to(ROOT).as_posix()] = dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
    return files


def committed() -> dict | None:
    """The same map read from the commit that is checked out (git HEAD), or None outside a git checkout.

    Some KiCad-dependent tests re-export a netlist into these directories, so the working tree can differ from what
    is committed while a test run is in progress; what the manifest guards is the committed content.
    """
    import subprocess
    try:
        listing = subprocess.run(['git', 'ls-tree', '-r', '-z', 'HEAD', '--', *HISTORICAL], cwd=ROOT, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    files = {}
    for entry in listing.split(b'\0'):
        if not entry:
            continue
        meta, _, name = entry.partition(b'\t')
        path = name.decode('utf-8')
        if path.endswith(IGNORED_SUFFIXES):
            continue
        data = subprocess.run(['git', 'cat-file', 'blob', meta.split()[2].decode()], cwd=ROOT, capture_output=True, check=True).stdout
        files[path] = dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
    return files


def compare(now: dict | None = None) -> dict:
    """Differences between `now` (default: the working tree) and the stored manifest: missing, added, changed paths."""
    stored = json.loads(MANIFEST.read_text(encoding='utf-8'))['files']
    now = current() if now is None else now
    return dict(missing=sorted(set(stored) - set(now)), added=sorted(set(now) - set(stored)),
                changed=sorted(p for p in set(stored) & set(now) if stored[p] != now[p]), files=len(stored))


def unchanged() -> bool:
    result = compare()
    return not (result['missing'] or result['added'] or result['changed'])


def write() -> int:
    files = current()
    MANIFEST.write_text(json.dumps(dict(
        note='Files kept from the two older buck examples after their generated outputs were archived in 0.2.1. '
             'Checked by tests/test_kept_examples.py; rewrite with python -m automation.verification.kept_examples --write '
             'only for a deliberate change, and say so in the changelog.',
        directories=list(HISTORICAL), files=files), indent=1) + '\n', encoding='utf-8')
    return len(files)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--write', action='store_true', help='rewrite the manifest from the working tree')
    args = parser.parse_args(argv)
    if args.write:
        print(f'wrote {MANIFEST.relative_to(ROOT).as_posix()}: {write()} files')
        return 0
    result = compare()
    print(json.dumps(result, indent=2))
    return 0 if unchanged() else 1


if __name__ == '__main__':
    raise SystemExit(main())
