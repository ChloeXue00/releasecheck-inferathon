**Workflow** — A CI or release engineer investigates a reported pytest behavior by matching public history and replaying the relevant regression check.  
**Input** — A pasted CI report, log excerpt, or artifact symptom. Three example reports summarize real public pytest issues.  
**Action** — Local Superlinked SIE ranks the evidence. ReleaseCheck proposes an allowlisted replay, waits for approval, runs the commands, and records each exit and check.  
**Proof** — The evidence below includes raw output, verified JUnit XML excerpts, case timestamps, source links, and blocked or declined operations.

# ReleaseCheck

Evidence search and review-gated pytest regression replay

## Project summary

**Project name** ReleaseCheck

**Track** Agentic Engineering

**Short description** Turn an ambiguous CI report into a reviewable regression plan, run it after approval, and verify the result from the actual test artifacts.

**Superlinked use** Superlinked SIE reranks a small corpus of public pytest issue summaries to select a historical case and a fixed replay plan. In a six-report local comparison, SIE ranked the expected issue first in five cases, compared with four for token overlap. This comparison measures source ranking on the supplied corpus.

**Demonstrated functionality** Three historical cases ran through the browser workflow and passed all eight command checks. The demo shows human approval, JUnit and console verification, rejection of an arbitrary-command request, and abstention when no case matches.

ReleaseCheck turns an unstructured CI report into an executable validation plan. It runs the plan using original, minimal test fixtures and pinned pytest releases, then verifies the result from the process output and artifacts. The demo uses three public issues for historical evidence and six documents as its search corpus.

## Superlinked SIE integration

| Component | Model or implementation | Role in the workflow |
| --- | --- | --- |
| Local SIE 0.11.1 · Score | `cross-encoder/ms-marco-MiniLM-L-6-v2` | Ranks six public pytest history and documentation summaries against the incoming CI report. |
| [HTTP client](releasecheck.py#L51-L112) | `POST /v1/score/cross-encoder/ms-marco-MiniLM-L-6-v2` | Sends the report and candidate summaries to the local SIE server, forbids remote inference, and checks the returned model, query ID, document IDs, and local execution header. |
| [Replay selection](releasecheck.py#L176-L197) | Rank and policy checks | The top SIE result determines which fixed replay is proposed. An unsupported or ambiguous result asks for more evidence. Execution requires operator approval. |
| [Browser output](public/app.js#L134-L155) | SIE response metadata and scores | Shows the exact model, local execution, elapsed time, ranked sources, raw scores, and the selected match. |

See **00:08–00:16** of the [English walkthrough](https://github.com/ChloeXue00/releasecheck-inferathon/releases/tag/v1.0.0) for the captured ranking of pytest #14591 and the resulting approval plan. The [verification output](evidence/judge-verification.json) records the SIE model and local execution marker for all three completed runs.

## Run locally

From the project root, install the two isolated pytest versions. The UI and CLI use the Python standard library. Use native Python 3.12 for SIE on Apple Silicon, and allow time for the model's first download and preload.

```sh
sh scripts/setup-pytest.sh
mkdir -p "$HOME/.cache/releasecheck/sie"
python3.12 -m venv "$HOME/.cache/releasecheck/sie/venv"
"$HOME/.cache/releasecheck/sie/venv/bin/python" -m pip install 'sie-server[local]==0.11.1'
SIE_HF_FALLBACK=false sh scripts/start-sie.sh
```

In a second terminal, run `python3 serve.py` and open `http://127.0.0.1:8174`. Choose a historical case, run triage, review the ranked source and proposed commands, then approve the replay. CLI users can run `python3 releasecheck.py --sample 14591 --approve`. Run `python3 verify.py` to repeat the checks and recompute the small comparison. [SIE installation and score API](https://superlinked.com/docs/quickstart#rerank-search-results)

## Results

| Case | Recorded observation | How ReleaseCheck verified it |
| --- | --- | --- |
| [#14591 · Indirect fixture override](https://github.com/pytest-dev/pytest/issues/14591) | pytest 9.1.0 exited 2 with duplicate parametrization. The same test passed on 9.1.1 with exit 0. | Asserts the exact error signal on 9.1.0 and one passing test on 9.1.1. |
| [#13700 · Quiet JUnit reporting](https://github.com/pytest-dev/pytest/issues/13700) | Both versions returned 0, emitted the XML, and omitted the path announcement. | Parses the JUnit file, checks the passing testcase, and checks that the announcement is absent from terminal output. |
| [#4483 · JUnit testcase duration](https://github.com/pytest-dev/pytest/issues/4483) | With a 0.2-second setup fixture, call-only timing reduced measured testcase duration by at least 0.15 seconds in each version. | Checks four successful commands, parses both XML timing modes, and compares durations per version. |

All three historical workflows verified end to end, with eight of eight command checks passing. On six additional, hand-written report paraphrases, SIE ranked the expected issue first on five and a lexical token-overlap baseline on four. Both rankers saw the same six public source summaries. This is a small, manually labelled local comparison.

The UI also shows a report asking for an arbitrary command. That request is denied with zero subprocesses. Missing evidence requests a more specific report. A declined or repeated approval triggers no additional execution.

## Boundaries and evidence

- Read-only triage queries the loopback SIE service with the MiniLM cross-encoder. Raw relevance scores are used with a selection gate. Scores are model outputs on the supplied corpus.
- The replay tool accepts only three issue IDs backed by fixed argv, original fixtures, two pinned pytest versions, and temporary working directories. Report text has no route to subprocess arguments. No third-party pytest plugins or repository hooks participate in the checks.
- The reviewer approves each plan. Every execution writes a local JSONL record with the actual command, outputs, exit code and validation checks. The included verification JSON uses paths relative to the project. The app serves on loopback and keeps review sessions in memory.
- [Case and evaluation evidence](evidence/judge-verification.json) · [English walkthrough](https://github.com/ChloeXue00/releasecheck-inferathon/releases/tag/v1.0.0)

## License and republication

The source code is available under the [MIT License](LICENSE).

Superlinked has permission to republish this project as an example. This permission includes the project, code, and demonstration.
