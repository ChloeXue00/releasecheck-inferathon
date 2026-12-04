"""Re-run allowlisted historical pytest checks in fresh working directories."""

from dataclasses import dataclass
from math import isfinite
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile
from time import perf_counter
from xml.etree import ElementTree


ROOT = Path(__file__).resolve().parent
VERSIONS = ("9.1.0", "9.1.1")
TIMEOUT_SECONDS = 15
PYTEST_ARGS = (
    "-I", "-B", "-m", "pytest", "-c", "pytest.ini", "--noconftest",
    "--disable-plugin-autoload", "-p", "no:cacheprovider", "--color=no", "--quiet",
)


@dataclass(frozen=True)
class Check:
    version: str
    label: str
    args: tuple[str, ...] = ()
    expected_exit: int = 0
    report: str | None = None
    testcase: str = ""


CASES = {
    "14591": (
        "fixture_override.py",
        (
            Check("9.1.0", "indirect fixture override", expected_exit=2),
            Check("9.1.1", "indirect fixture override"),
        ),
        "pytest 9.1.0 reproduced the duplicate parametrization error. "
        "The same indirect fixture override passed on pytest 9.1.1.",
    ),
    "13700": (
        "quiet_report.py",
        tuple(
            Check(version, "quiet JUnit XML", ("--junitxml=quiet.xml",),
                  report="quiet.xml", testcase="test_reported_pass")
            for version in VERSIONS
        ),
        "Both versions generated a passing JUnit XML report and suppressed the "
        "generated XML path in quiet mode.",
    ),
    "4483": (
        "duration_report.py",
        tuple(
            check
            for version in VERSIONS
            for check in (
                Check(version, "total JUnit duration", ("--junitxml=total.xml",),
                      report="total.xml", testcase="test_release_ready"),
                Check(version, "call-only JUnit duration",
                      ("--junitxml=call.xml", "-o", "junit_duration_report=call"),
                      report="call.xml", testcase="test_release_ready"),
            )
        ),
        "In both versions, the default JUnit duration included fixture setup. "
        "Call-only reporting reduced the measured case time by at least 0.15 s.",
    ),
}


def case_plan(case_id: str) -> tuple[str, tuple[Check, ...], str]:
    if case_id not in CASES:
        raise ValueError(f"Unknown pytest replay case: {case_id!r}")
    return CASES[case_id]


def check_args(check: Check) -> tuple[str, ...]:
    return (*PYTEST_ARGS, *check.args, "test_case.py")


def describe_case(case_id: str) -> list[str]:
    _, checks, _ = case_plan(case_id)
    return [f"pytest {check.version} · {shlex.join(('python', *check_args(check)))}" for check in checks]


def read_report(path: Path, expected_testcase: str) -> dict:
    details = {"report": path.name, "report_present": path.is_file(),
               "xml_passed": False, "case_seconds": None}
    try:
        document = ElementTree.parse(path).getroot()
        testcases = document.findall(".//testcase")
        if len(testcases) != 1:
            return details
        testcase = testcases[0]
        details["xml_testcase"] = ElementTree.tostring(testcase, encoding="unicode")
        raw_duration = float(testcase.get("time", "nan"))
        if isfinite(raw_duration) and raw_duration >= 0:
            details["case_seconds"] = raw_duration
        details["testcase"] = testcase.get("name")
        details["xml_passed"] = (
            testcase.get("name") == expected_testcase
            and details["case_seconds"] is not None
            and not any(testcase.find(tag) is not None for tag in ("failure", "error", "skipped"))
        )
    except (OSError, ElementTree.ParseError, ValueError):
        pass
    return details


def run_check(fixture: str, check: Check) -> dict:
    python = ROOT / ".venv" / f"pytest-{check.version}" / "bin" / "python"
    argv = [str(python), *check_args(check)]
    result = {
        "label": f"pytest {check.version} · {check.label}",
        "argv": argv,
        "exit_code": None,
        "stdout": "",
        "stderr": "",
        "duration_ms": 0,
        "checks": {"expected_exit_code": check.expected_exit, "passed": False},
    }
    if not python.is_file():
        result["stderr"] = "Missing pinned pytest environment. Run sh scripts/setup-pytest.sh."
        return result

    with tempfile.TemporaryDirectory(prefix="releasecheck-") as temporary:
        workdir = Path(temporary)
        shutil.copyfile(ROOT / "fixtures" / fixture, workdir / "test_case.py")
        (workdir / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        started = perf_counter()
        try:
            process = subprocess.run(
                argv, cwd=workdir, stdin=subprocess.DEVNULL, capture_output=True,
                env={"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
                encoding="utf-8", errors="replace", timeout=TIMEOUT_SECONDS, check=False,
            )
        except subprocess.TimeoutExpired as error:
            result["stdout"] = (error.stdout or b"").decode("utf-8", errors="replace")
            result["stderr"] = (error.stderr or b"").decode("utf-8", errors="replace")
            result["stderr"] += f"\nReplay exceeded {TIMEOUT_SECONDS} seconds."
            return result
        except OSError as error:
            result["stderr"] = str(error)
            return result
        finally:
            result["duration_ms"] = round((perf_counter() - started) * 1000)

        result.update(exit_code=process.returncode, stdout=process.stdout, stderr=process.stderr)
        checks = result["checks"]
        checks["exit_matches"] = process.returncode == check.expected_exit
        combined_output = process.stdout + "\n" + process.stderr
        if check.expected_exit == 2:
            checks["duplicate_fixture_observed"] = "duplicate parametrization of 'release_channel'" in combined_output
            evidence_matches = checks["duplicate_fixture_observed"]
        else:
            checks["single_test_passed"] = bool(re.search(r"(?m)^1 passed(?: in\b|,|$)", process.stdout))
            evidence_matches = checks["single_test_passed"]

        if check.report:
            checks.update(read_report(workdir / check.report, check.testcase))
            checks["xml_path_banner_visible"] = "generated xml file" in combined_output.lower()
            evidence_matches = evidence_matches and checks["xml_passed"] and not checks["xml_path_banner_visible"]
        checks["passed"] = checks["exit_matches"] and evidence_matches
    return result


def run_case(case_id: str) -> dict:
    fixture, checks, summary = case_plan(case_id)
    runs = [run_check(fixture, check) for check in checks]
    if case_id == "4483":
        for total, call_only in zip(runs[::2], runs[1::2]):
            total_checks = total["checks"]
            call_checks = call_only["checks"]
            total_seconds = total_checks.get("case_seconds")
            call_seconds = call_checks.get("case_seconds")
            shift = None
            if total_seconds is not None and call_seconds is not None:
                shift = round(total_seconds - call_seconds, 3)
            comparison_passed = shift is not None and shift >= 0.15 and call_seconds < 0.10
            for evidence in (total_checks, call_checks):
                evidence["total_minus_call_seconds"] = shift
                evidence["duration_comparison_passed"] = comparison_passed
                evidence["passed"] = evidence["passed"] and comparison_passed

    passed = all(run["checks"]["passed"] for run in runs)
    if not passed:
        summary = f"Pytest #{case_id} replay did not match its expected evidence. Review the run checks."
    return {"passed": passed, "summary": summary, "runs": runs}
