"""Suite-wide policy: in a job that is meant to exercise KiCad, a KiCad-dependent test must run, not skip.

Most native tests skip themselves when kicad-cli, pcbnew or the KiCad libraries are missing, which is right on a
developer machine without KiCad and wrong in the CI job that installs KiCad: there a skip would let the job stay
green while testing nothing.  With ``AIPE_REQUIRE_KICAD=1`` every skip is turned into a failure unless its reason
matches one of the documented exceptions below (inputs that are not part of a KiCad installation).
"""
import os

import pytest

ALLOWED_SKIP_REASONS = (
    'reference cache not present',  # manufacturer documents are not redistributable and are never in the repository
    'in-process placement is exercised through --place',  # unconditional skip of a placeholder test, unrelated to KiCad
)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if os.environ.get('AIPE_REQUIRE_KICAD') != '1' or not report.skipped or hasattr(report, 'wasxfail'):
        return
    reason = report.longrepr[2] if isinstance(report.longrepr, tuple) else str(report.longrepr)
    if any(allowed in reason for allowed in ALLOWED_SKIP_REASONS):
        return
    report.outcome = 'failed'
    report.longrepr = f'AIPE_REQUIRE_KICAD=1: this test skipped instead of running ({reason})'
