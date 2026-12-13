# Changelog

## Unreleased

Maintenance on `main`; no version change, so nothing is released by merging it.

### Fixed
- `python -m automation.sic_v3.verify_package` and `review_package` no longer fail at their first file read when the V3
  example is not in the working tree. They say that it was archived in 0.2.1, name the commit that holds it and the
  command that restores it, and exit with code 3.
- The check `historical_designs_unchanged` of the V3 package verification compared the two older buck examples with a
  baseline commit by `git diff`, which lists every file archived in 0.2.1 as changed. It now compares the files kept
  from those examples with a stored manifest, `examples/kept-buck-files.sha256.json` (341 files with size and
  SHA-256). Between 0.2.1 and this change the check could not pass, for a reason unrelated to the designs.

### Added
- `python -m automation.verification.kept_examples`: compares the kept files with the manifest (exit 0 unchanged,
  1 changed); `--write` rewrites the manifest after a deliberate change. A test in the normal suite fails when a kept
  file is changed, added or removed without the manifest.

### Changed
- `aipe.yaml`: `type` is `tool` instead of `agent`. The repository is a set of deterministic generators with a command
  line; no part of it acts on its own. The Registry reads manifests at release tags, so its index shows the new type
  from the next release.

## 0.3.0 - 2026-12-13

### Added
- Command line `aipe-pcb`: `describe` (commands, what each needs, inputs, outputs and exit codes as JSON), `doctor`
  (what is installed: Python, KiCad 10, optional packages, a checkout), `self-test`, and `new-project` (the DAB
  requirement files in a directory of your own, optionally with a design run's device selection).
- `aipe-pcb self-test` runs from an installed wheel in an empty directory without KiCad: 22 checks, 19 of them
  against values that do not come from this code (IEC 60664-1 table rows, hand-solved router cases, footprint counts
  measured by KiCad, values of the requirement files), 3 against stored digests. It ends by saying that no KiCad file
  was generated and no ERC or DRC was run.
- The wheel now carries the DAB requirement files (`automation/dab_v1/template`, kept identical to
  `examples/dab-10kw/requirements` by a test).
- `aipe.yaml`: `quickstart` (one install line from the release tag, self-test, first command) and five `tasks`.
- CI: the manifest is validated with the AIPE-Registry validator (v0.3.4), alone and together with AIPE-Core's; a job
  installs the built wheel into a clean environment and runs the manifest's self-test and first command in an empty
  directory on a runner without KiCad.
- `.github/workflows/release.yml`: after the `Tests` workflow has succeeded for a push to `main`, a version in
  `pyproject.toml` that has a changelog section and no tag yet is tagged and released automatically. A tag is never
  moved or deleted by it.

### Changed
- Releases are no longer made by hand: merging a pull request that raises the version releases it.
- README and manifest state that the wheel installs a top-level package named `automation`, and which commands work
  from the wheel and which need a clone of the repository.

### Known and unchanged
- The board generators, the knowledge base and the tests need a clone of the repository; only `self-test`,
  `describe`, `doctor` and `new-project` work from the installed wheel.
- `automation/sic_v3/verify_package.py` cannot run since 0.2.1: the V3 example it verifies was archived out of the
  working tree, and its comparison of the older examples with a baseline commit would report the archived files as
  changed. This is unrelated to the design; the check is kept and will be re-based in a later release.
- `status` stays `experimental` and `maturity` stays `prototype`: commands and file formats may still change between
  releases without a migration note, and the documented case (the DAB boards) runs end to end in CI with open
  connections reported.

## History rewritten - 2026-12-10

The history of this repository was rewritten once to remove a personal file-system path. No version number changes.

- What changed: in recorded absolute paths, the account segment of a Windows user-profile path is now the word
  `user` (288 occurrences in 73 file versions over the whole history). The rest of each path is unchanged.
- Recorded checksums: where a file changed in this way and its SHA-256 was recorded elsewhere in the repository, the
  recorded string was replaced by the SHA-256 of the rewritten file (31 digests in full form, 21 in the shortened form
  of `docs/dab-10kw/review-report.md`), so that records still match their files at every release. No other value,
  measurement or result changed; code is unchanged.
- Commit ids: all 91 commits have new ids. `docs/history-rewrite-2026-12-commit-map.txt` lists old and new id of each;
  commit ids quoted in documents and code (192 references in 25 files) were translated with it.
- `main`: `2d2f539e2bf4c0e3d98a116f4f208ad29ea43942` became `45fc0250dd6c55c2c4b0c2b8db7a801e818fe46f`.
- Tag and release `v0.2.1` were recreated on that commit, which is the equivalent of the one they pointed at.
- Tag and release `v0.2.0` were removed on the owner's decision and not recreated. The commit they pointed at,
  `031954746c0a5fdb0ead3544a80288a86f82c0fc`, is in the history of `main` as
  `24fbfeeaa0acd66eef4a2ff6ce05de965b09d7c0`.
- Clones and forks made before 2026-12-10 hold the old history and cannot be fast-forwarded; clone again.

## 0.2.1 - 2026-11-30

### Fixed
- `automation/setup/install_kicad_ubuntu.sh` retries when a package mirror refuses a download.

### Removed
- From the working tree, not from history: the generated outputs of the buck examples (`examples/buck-48v-24v-1kw`,
  `examples/sic-buck-400v-200v-5kw`, `examples/sic-buck-400v-200v-5kw-v3`), about 130 MB. The input and record files
  the test suite reads stay (about 30 MB). `docs/history/README.md` gives the commit that holds everything and the command that
  brings a directory back.

## 0.2.0 - 2026-11-29

First release from the AIPE-Labs organisation.

### Added
- `LICENSE` (MIT).
- CI job that installs KiCad 10 and runs the whole test suite; with `AIPE_REQUIRE_KICAD=1` a KiCad-dependent test
  that skips is a failure. `automation/setup/install_kicad_ubuntu.sh` installs KiCad 10 on Ubuntu 24.04.
- CI workflow `DAB boards`: regenerates each DAB board from its requirement files on a clean runner, runs ERC, DRC
  and the exports, and uploads the result. `automation.dab_v1.clean` and `automation.dab_v1.ci_gate` support it.
- `AIPE_DAB_PROJECT_DIR`: generate the DAB boards in a directory outside the repository.
- `requirements/selection.json` and `automation.dab_v1.selection`: the bridge MOSFETs follow the device selection
  of a design run (TO-247-4 only; other packages and power modules are refused with the reason).
- `docs/agent-interface.md`, `docs/scope-and-limits.md`.

### Fixed
- The DAB pipeline stopped before DRC and exports whenever the router left a connection open, so the open
  connections of a run were reported nowhere; the saved board is now always verified.

### Changed
- Repository address is `https://github.com/AIPE-Labs/AIPE-PCB-Agent`.
- DAB evidence records store paths relative to the repository or project directory, with forward slashes.
- The original task briefs moved from the repository root to `docs/history/`.

### Removed
- From the working tree, not from history: the frozen `examples/*/releases/` copies with their review-package
  archives and every whole-board `board.step` export (about 590 MB). They remain at commit `7bbce1d`.
- Two tests that could only guard those copies or skip.

## 0.1.0 - 2026-10-21

First declared version: SiC buck V1 to V3 and the 10 kW DAB three-board set, generated on a Windows workstation.
