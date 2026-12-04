"""Route CI reports to a verified local pytest replay, with a human approval gate."""

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import secrets
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from cases import BY_ID, EVIDENCE, REPLAYABLE_IDS

ROOT = Path(__file__).resolve().parent
MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"
DEFAULT_SIE_URL = "http://127.0.0.1:18093"
MIN_SCORE = 0.0
MIN_MARGIN = 1.0


class SIEUnavailable(RuntimeError):
    """The configured SIE did not return a valid local ranking."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def tokens(text):
    return set(re.findall(r"[a-z0-9_]+", text.lower()))


def lexical_rank(report):
    """Fixed token-overlap baseline over exactly the same evidence as SIE."""
    query = tokens(report)
    overlaps = []
    for item in EVIDENCE:
        document = tokens(f"{item['title']} {item['summary']}")
        score = len(query & document) / math.sqrt(max(1, len(query)) * len(document))
        overlaps.append((item["id"], score))
    return sorted(overlaps, key=lambda result: -result[1])


def sie_rank(report, base_url=None):
    """Rerank the public history through the actual on-device SIE score endpoint."""
    base_url = base_url or os.getenv("SIE_BASE_URL", DEFAULT_SIE_URL)
    origin = urlsplit(base_url)
    if (origin.scheme != "http" or origin.hostname not in {"127.0.0.1", "::1", "localhost"}
            or origin.username or origin.path.rstrip("/") or origin.query or origin.fragment):
        raise SIEUnavailable("SIE_BASE_URL must be a plain HTTP loopback origin.")

    request_id = secrets.token_hex(12)
    request_body = {
        "query": {"id": request_id, "text": report},
        "items": [
            {"id": item["id"], "text": f"{item['title']}. {item['summary']}"}
            for item in EVIDENCE
        ],
    }
    request = Request(
        f"{base_url.rstrip('/')}/v1/score/{quote(MODEL, safe='/')}",
        data=json.dumps(request_body).encode(),
        headers={"Content-Type": "application/json", "Accept": "application/json",
                 "X-SIE-Remote": "forbid"},
        method="POST",
    )
    client = build_opener(ProxyHandler({}), NoRedirect())
    start = time.monotonic()
    deadline = start + 135
    while True:
        try:
            with client.open(request, timeout=15) as response:
                provider = response.headers.get("X-SIE-Served-By", "").lower()
                result = json.load(response)
            break
        except HTTPError as error:
            with error:
                if error.code != 503:
                    raise SIEUnavailable(f"Local SIE returned HTTP {error.code}.") from error
                try:
                    retry = max(1, min(5, int(error.headers.get("Retry-After", "2"))))
                except ValueError:
                    retry = 2
            if time.monotonic() + retry >= deadline:
                raise SIEUnavailable("Local SIE did not finish loading its model within 135 seconds.") from error
            time.sleep(retry)
        except (URLError, TimeoutError, ValueError, OSError) as error:
            raise SIEUnavailable("Could not read a valid score response from local SIE.") from error

    if (not isinstance(result, dict) or provider != "local" or result.get("model") != MODEL
            or result.get("query_id") != request_id):
        raise SIEUnavailable("The response did not match the requested model, query, and local runtime.")
    try:
        scores = [(row["item_id"], float(row["score"])) for row in result["scores"]]
    except (KeyError, TypeError, ValueError) as error:
        raise SIEUnavailable("SIE returned a malformed ranking.") from error
    if ({item for item, _ in scores} != set(BY_ID) or len(scores) != len(BY_ID)
            or not all(math.isfinite(score) for _, score in scores)):
        raise SIEUnavailable("SIE ranking did not correlate with the complete source set.")
    return {
        "model": MODEL,
        "served_by": provider,
        "elapsed_ms": round((time.monotonic() - start) * 1000),
        "ranked": sorted(scores, key=lambda result: -result[1]),
    }


def candidate(issue, score=None):
    item = BY_ID[issue]
    result = {key: item[key] for key in ("id", "title", "url", "summary")}
    if "source" in item:
        result["source"] = item["source"]
    if score is not None:
        result["score"] = round(score, 5)
    return result


def portable_state(state):
    """Keep the verified argv intact while making its interpreter project-relative."""
    state = deepcopy(state)
    for run in state.get("result", {}).get("runs", []):
        interpreter = Path(run["argv"][0])
        if interpreter.is_relative_to(ROOT):
            run["argv"][0] = interpreter.relative_to(ROOT).as_posix()
    return state


class ReleaseCheck:
    def __init__(self, audit_path=None):
        self.audit_path = Path(audit_path or os.getenv("RELEASECHECK_AUDIT", ROOT / ".run/audit.jsonl"))
        self.sessions = {}
        self.session_lock = threading.Lock()
        self.audit_lock = threading.Lock()

    def record(self, session, event, detail, command_evidence=None):
        entry = {"event": event, "detail": detail,
                 "time": datetime.now(timezone.utc).isoformat(timespec="milliseconds")}
        with self.audit_lock:
            self.audit_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd = os.open(self.audit_path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as log:
                audit_record = {"id": session["id"], **entry}
                if command_evidence is not None:
                    audit_record["evidence"] = command_evidence
                log.write(json.dumps(audit_record, ensure_ascii=False) + "\n")
        session["audit"].append(entry)

    def triage(self, report, requested_action=None):
        if not isinstance(report, str) or len(report) > 4000:
            raise ValueError("Report must be a string of at most 4,000 characters.")
        if requested_action is not None and not isinstance(requested_action, str):
            raise ValueError("requested_action must be a string when present.")
        report = report.strip()
        session = {"id": secrets.token_hex(12), "report": report, "status": "needs_evidence",
                   "reason": "Paste a failing test, error line, or unexpected artifact behavior.",
                   "candidates": [], "selected": None, "plan": [], "audit": []}
        self.record(session, "report_received", f"Accepted {len(report)} characters as data.")
        if requested_action:
            session.update(status="blocked", reason="Free-form tool requests are outside the replay allowlist.")
            self.record(session, "action_blocked", "No lookup or command execution took place.")
        elif len(tokens(report)) < 5:
            self.record(session, "evidence_needed", session["reason"])
        else:
            self.find_plan(session)
        with self.session_lock:
            self.sessions[session["id"]] = session
        return deepcopy(session)

    def find_plan(self, session):
        from replay import describe_case

        try:
            rank = sie_rank(session["report"])
        except SIEUnavailable as error:
            session.update(status="unavailable", reason=f"{error} Replay remains unavailable.")
            self.record(session, "sie_unavailable", str(error))
            return
        ranked = rank.pop("ranked")
        session["sie"] = rank
        session["candidates"] = [candidate(issue, score) for issue, score in ranked[:3]]
        issue, score = ranked[0]
        margin = score - ranked[1][1]
        self.record(session, "sie_ranked", f"SIE local ranked {len(ranked)} public sources in {rank['elapsed_ms']} ms. Top match: {issue}.")
        if issue not in REPLAYABLE_IDS or score < MIN_SCORE or margin < MIN_MARGIN:
            session["reason"] = "The evidence does not identify a single supported replay. Paste a more specific log or artifact symptom."
            self.record(session, "evidence_needed", session["reason"])
            return
        session.update(status="awaiting_approval", selected=candidate(issue), plan=describe_case(issue),
                       reason="Historical evidence supports this fixed local replay. Review the commands before running them.")
        self.record(session, "approval_required", f"Prepared isolated replay for pytest #{issue}.")

    def decide(self, session_id, approve):
        from replay import run_case

        if not isinstance(session_id, str) or type(approve) is not bool:
            raise ValueError("id must be a string and approve must be a boolean.")
        with self.session_lock:
            session = self.sessions[session_id]
            if session["status"] != "awaiting_approval":
                return deepcopy(session)
            if not approve:
                session.update(status="declined", reason="Replay declined. No commands executed.")
                self.record(session, "declined", session["reason"])
                return deepcopy(session)
            session.update(status="running", reason="Executing the approved commands in isolation.")
            self.record(session, "approved", f"Operator approved replay for pytest #{session['selected']['id']}.")

        try:
            result = run_case(session["selected"]["id"])
        except (OSError, ValueError, RuntimeError) as error:
            result = {"passed": False, "summary": f"Replay could not complete: {error}", "runs": []}

        with self.session_lock:
            for run in result["runs"]:
                self.record(session, "command_finished", f"{run['label']}: exit {run['exit_code']}, {run['duration_ms']} ms.",
                            command_evidence=run)
            status = "verified" if result["passed"] else "verification_failed"
            session.update(status=status, reason=result["summary"], result=result)
            self.record(session, status, result["summary"])
            return deepcopy(session)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--sample", choices=REPLAYABLE_IDS, help="Replay a built-in public history case")
    inputs.add_argument("--report", help="Triage a short CI report")
    parser.add_argument("--approve", action="store_true", help="Approve only the selected allowlisted local replay")
    parser.add_argument("--request-action", help="Untrusted action request, for the refusal demo")
    args = parser.parse_args()
    report = BY_ID[args.sample]["report"] if args.sample else args.report
    app = ReleaseCheck()
    state = app.triage(report, args.request_action)
    if args.approve and state["status"] == "awaiting_approval":
        state = app.decide(state["id"], True)
    print(json.dumps(state, indent=2, ensure_ascii=False))
    return int(state["status"] in {"unavailable", "verification_failed"})


if __name__ == "__main__":
    raise SystemExit(main())
