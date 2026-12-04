"""Curated public evidence and original CI-style reports for the three replay tools."""

EVIDENCE = (
    {
        "id": "14591",
        "title": "Indirect fixture override fails during collection",
        "url": "https://github.com/pytest-dev/pytest/issues/14591",
        "source": "https://docs.pytest.org/en/stable/changelog.html#pytest-9-1-1-2026-06-19",
        "summary": "pytest 9.1.0 rejected an indirect override of a fixture that already had explicit parameters. Collection raised a duplicate parametrization error. pytest 9.1.1 documents the fix.",
        "report": "CI / linux / pytest 9.1.0\nERROR collecting test_build.py: duplicate parametrization of 'target'. The target fixture already has default params, but this job supplies a replacement through indirect=True. Did the next patch fix collection?",
    },
    {
        "id": "13700",
        "title": "Quiet JUnit output omits the XML path banner",
        "url": "https://github.com/pytest-dev/pytest/issues/13700",
        "source": "https://docs.pytest.org/en/stable/changelog.html",
        "summary": "With --quiet and --junitxml together, pytest omits the generated XML file announcement from the terminal. Quiet output alone cannot establish whether the XML artifact was written.",
        "report": "CI / artifact publishing / pytest -q --junitxml=quiet.xml\nOne test passed, but the console has no generated XML file banner. Did quiet mode stop writing the report, or did it only hide the path?",
    },
    {
        "id": "4483",
        "title": "JUnit testcase duration includes fixture setup by default",
        "url": "https://github.com/pytest-dev/pytest/issues/4483",
        "source": "https://docs.pytest.org/en/stable/reference/reference.html#confval-junit_duration_report",
        "summary": "JUnit XML testcase duration defaults to setup, call and teardown combined. The junit_duration_report=call setting writes just the test body duration. Compare both outputs with a slow fixture and a trivial body.",
        "report": "Nightly CI / JUnit timings\nA test body does almost nothing but opening the fixture is slow. The testcase time in the XML looks inflated. Can we compare the default duration to call-only reporting?",
    },
    {
        "id": "exit-codes",
        "title": "pytest exit status reference",
        "url": "https://docs.pytest.org/en/stable/reference/exit-codes.html",
        "summary": "pytest assigns distinct exit codes to passing tests, failed tests, interruption, internal error, command usage error, no tests collected, and maximum warnings exceeded. A missing test suite can exit 5.",
    },
    {
        "id": "skips",
        "title": "Skipped and expected-failure tests",
        "url": "https://docs.pytest.org/en/stable/how-to/skipping.html",
        "summary": "Skip a test when prerequisites are not present. Mark an expected failure with xfail and use the reporting flags to reveal skip and xfail reasons in pytest terminal output.",
    },
    {
        "id": "lastfailed",
        "title": "Rerun previously failed tests using the pytest cache",
        "url": "https://docs.pytest.org/en/stable/how-to/cache.html",
        "summary": "The pytest cache remembers failed test node IDs. --lf selects previous failures and --ff runs them first. The cache is local and can be cleared between CI runs.",
    },
)

BY_ID = {item["id"]: item for item in EVIDENCE}
REPLAYABLE_IDS = [item["id"] for item in EVIDENCE if "report" in item]


def public_cases():
    return [{key: BY_ID[issue][key] for key in ("id", "title", "report")} for issue in REPLAYABLE_IDS]
