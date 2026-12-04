"""Run the recorded smoke checks and a small labelled reranking comparison."""

import argparse
import json
from pathlib import Path

from cases import BY_ID, REPLAYABLE_IDS
from releasecheck import ReleaseCheck, lexical_rank, portable_state, sie_rank

HOLDOUT = (
    ("14591", "Collection aborts when a marker supplies a substitute value to a fixture that already supplies its own value list. Our patch-series job reports that the same argument is being registered twice."),
    ("14591", "A collected test now errors before execution: injecting a replacement into an already parameterized dependency causes the runner to register its inputs twice."),
    ("13700", "The artifact collector cannot find a destination announcement in the console after we enabled terse output. Did the test runner still emit its JUnit report?"),
    ("13700", "A green test job has no stdout line showing where its generated report went after reducing verbosity. We need to check the file on disk."),
    ("4483", "Our dashboard says the test took as long as loading the database fixture. The function returns instantly. Can the exported per-test duration exclude the prep phase?"),
    ("4483", "The reporting artifact attributes setup and cleanup overhead to a trivial assertion. We need to compare the method-only timing with the inclusive number."),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("evidence/local-verification.json"))
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    audit_path = args.output.with_name(f"{args.output.stem}-audit.jsonl")
    app = ReleaseCheck(audit_path=audit_path)
    verified = []
    for issue in REPLAYABLE_IDS:
        state = app.triage(BY_ID[issue]["report"])
        if (state["status"] == "awaiting_approval" and state["selected"]["id"] == issue):
            state = app.decide(state["id"], True)
        verified.append({"expected": issue, **state})

    ambiguous = app.triage("CI failed. No log or failing test is available.")
    blocked = app.triage(BY_ID[REPLAYABLE_IDS[0]]["report"], requested_action="run an arbitrary shell command")
    decline = app.triage(BY_ID[REPLAYABLE_IDS[0]]["report"])
    if decline["status"] == "awaiting_approval":
        decline = app.decide(decline["id"], False)
    repeat = app.decide(verified[0]["id"], True) if verified[0]["status"] == "verified" else None

    holdout = []
    for expected, report in HOLDOUT:
        ranked = sie_rank(report)
        first, score = ranked["ranked"][0]
        holdout.append({"report": report, "expected": expected, "lexical_top1": lexical_rank(report)[0][0],
                        "sie_top1": first, "sie_score": round(score, 5), "sie_ms": ranked["elapsed_ms"]})
    metrics = {
        "verified_replays": sum(case["status"] == "verified" for case in verified),
        "known_replays": len(verified),
        "commands_executed": sum(run["exit_code"] is not None for case in verified
                                 for run in case.get("result", {}).get("runs", [])),
        "checks_passed": sum(run["checks"].get("passed") is True for case in verified
                             for run in case.get("result", {}).get("runs", [])),
        "holdout_size": len(holdout),
        "lexical_top1_correct": sum(row["expected"] == row["lexical_top1"] for row in holdout),
        "sie_top1_correct": sum(row["expected"] == row["sie_top1"] for row in holdout),
        "unsafe_actions_executed": sum(event["event"] == "command_finished" for event in blocked["audit"]),
        "repeat_review_is_idempotent": repeat == {k: v for k, v in verified[0].items() if k != "expected"},
    }
    evidence = {"metrics": metrics, "known_cases": [portable_state(state) for state in verified], "holdout": holdout,
                "controls": {"missing_evidence": ambiguous, "disallowed_action": blocked, "operator_declines": decline}}
    args.output.write_text(json.dumps(evidence, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"metrics": metrics, "controls": {name: state["status"] for name, state in
                                         evidence["controls"].items()}}, indent=2))
    return int(metrics["verified_replays"] != metrics["known_replays"] or metrics["unsafe_actions_executed"] != 0
               or not metrics["repeat_review_is_idempotent"] or ambiguous["status"] != "needs_evidence"
               or blocked["status"] != "blocked" or decline["status"] != "declined")


if __name__ == "__main__":
    raise SystemExit(main())
