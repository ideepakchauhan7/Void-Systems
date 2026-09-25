# Jenkins research pipeline

This pipeline reviews the existing approved research corpus and optionally reruns
the frozen A2 momentum diagnostic. It produces a separate evidence bundle and
Markdown and JSON reports for every build. It does not acquire data, create a new hypothesis
family, change statistical thresholds, register a strategy, or start trading.

Entry point: `Jenkinsfile.research`.
Stage runner: `infrastructure/ops/scripts/jenkins_research.py`.

## Workflow and visualization

Jenkins **Pipeline Graph View** renders the actual stages, their dependencies,
duration, logs, failures and skips. Open a build and select **Pipeline Overview**.
Visualization uses Jenkins native Pipeline Graph View only. No custom HTML is generated.

```mermaid
flowchart LR
    env["01 Environment<br/>Isolated workspace + .venv"]
    freeze["02 Freeze evidence<br/>Complete trial corpus + protocols + SHA-256"]
    tests["03 Research tests<br/>Statistics, quality, backtester, replay"]
    quality["04 Data quality<br/>Reassess candidate-scoped PIT evidence"]
    optional{"RUN_DIAGNOSTIC?"}
    replay["05 Diagnostic replay<br/>Frozen A2, local lake, 3 GiB cap"]
    rank["06 Statistical gates<br/>Full trial pool + confirmation lineage"]
    integrity["07 Input integrity<br/>Evidence, code, packages unchanged"]
    outcome["08 Review outcome"]
    archive["Always: archive<br/>Markdown + JSON + JUnit"]
    fail["Execution failure<br/>Dependent stages skipped"]
    blocked["Blocked / no qualified candidate<br/>Jenkins UNSTABLE"]
    review["Research recommendation<br/>REVIEW_REQUIRED"]
    env --> freeze --> tests --> quality --> optional
    optional -- yes --> replay --> rank
    optional -- no --> rank
    rank --> integrity --> outcome
    outcome --> blocked --> archive
    outcome --> review --> archive
    env -. error .-> fail
    tests -. error .-> fail
    replay -. error .-> fail
    integrity -. changed inputs .-> fail
    fail --> archive
```

A green Jenkins build means the review executed successfully and a research
recommendation exists. It never means a strategy is approved. A completed
scientific rejection is `UNSTABLE`, distinct from a broken program (`FAILURE`).
The quality-stage process can complete successfully while individual candidates
remain `PARTIAL`; candidate eligibility is shown separately in the report.

## Stage contracts

| Stage | Inputs and work | Output | Stop / decision rule |
|---|---|---|---|
| 01 Environment | Workspace containing source, existing evidence, Git metadata and its own `.venv/bin/python` | Verified executable prerequisites | Missing prerequisite stops the build |
| 02 Freeze evidence | Copy every `backtest_*.json`; copy quality signals and the exact approved protocol dependencies | `inputs/`, `manifest.json` | Missing/malformed/external JSON, changes while copying, empty corpus, or >200 documents stop the build |
| 03 Research tests | Existing tests for statistics, ranker, scoped quality, bar backtester, momentum signal/replay, plus orchestration checks | `tests.xml`, Jenkins test view | Any test error/failure stops dependent stages |
| 04 Data quality | Existing `candidate_pit_quality_gate.run` on the copied approved protocol and its historical supporting reports | `quality.json` | Missing/invalid approval or malformed evidence fails; unclean candidates remain ineligible |
| 05 Diagnostic replay | Optional existing `momentum_net_validation` and its frozen protocol; read local raw/PIT data | `diagnostic/`, `replay_inputs.json` | Missing data, incomplete scenarios, replay error or input changes fail |
| 06 Statistical gates | Existing `rank_candidates`; complete copied trial corpus; fresh reassessment of frozen quality evidence | `ranked.json` | Same existing quality routes, gates, lineage rules and thresholds; no overrides |
| 07 Input integrity | Compare all copied inputs, research source files and package versions with the manifest | Recorded integrity-stage status | Any mismatch fails |
| 08 Review outcome | Ranker output plus mandatory-stage completion | `summary.json`, `outcome.txt`, `REPORT.md` | Explicit review, blocked, rejected, incomplete or execution-failed outcome |
| Post / always | All build-local artifacts, including partial failure evidence | Fingerprinted Jenkins artifacts and JUnit results | Earlier failures cannot be overwritten with success |

The 200-document guard matches the existing ranker's input limit. It deliberately
fails before the ranker could drop trials. Changing that limit or the frozen
hypothesis-family count requires separate research work; this pipeline does not
make that change.

## Exact research scope

The approved candidate-quality protocol is
`intelligence/agents/reports/candidate_pit_quality_20260919/protocol.json`.
Its named approval, paths, scenarios, books and evidence dates are retained byte
for byte in each build. The gate checks candidate identity, PIT declaration,
panel coverage, unique dates, positive prices, raw-price lineage, accounting
verification, execution-input hashes, priced holdings and residual positions.

The ranker retains all of its existing tests, including net edge after costs,
deflated Sharpe with family trial accounting, independent observations,
purged walk-forward and embargo, PIT evidence, half-life, capacity,
position granularity, universe benchmark, era stability and contradictory
confirmations where applicable. Missing fields retain their existing fail-closed
behavior. Ineligible confirmation documents still contribute to the existing
contradiction logic.

**This is reassessment of dated evidence, not a fresh audit of today's entire
data lake.** An assessment generated today does not extend a candidate's evidence
end date. The pipeline cannot convert an old supporting replay into new evidence
by changing a timestamp.

Optional replay:
- `RUN_DIAGNOSTIC=false` by default; no live provider credentials are needed.
- Uses the existing protocol under
  `intelligence/agents/reports/momentum_validation_20260917/protocol.json`.
- Runs `data.research.momentum_net_validation --out-dir <build>/diagnostic`.
- Keeps every declared scenario and the module's existing 3 GiB address-space cap.
- Hashes PIT, bhavcopy, corporate-action and market-data inputs before and after.
  This scans substantial data; use an immutable research-data copy or read-only
  mount, and expect hashing to take time.
- Its output is diagnostic. It does not replace candidate documents, rewrite
  quality approvals, or get automatically added to the trial corpus.

The existing GitHub CI remains responsible for the wider repository suite,
dependency/security checks and C++/Python cost parity. This Jenkins research job
does not replace those checks.

## Verified local deployment (2026-09-25)

- Job: http://127.0.0.1:8080/job/VOID-SYSTEMS/job/Research/job/void-research/
- Native graph: http://127.0.0.1:8080/job/VOID-SYSTEMS/job/Research/job/void-research/2/stages/
- Builds #1 and #2: SUCCESS; 211 tests passed. Build #2 verified relocation into Research; build history was preserved.
- Research outcome: `REVIEW_REQUIRED`; diagnostic replay was disabled.
- The local controller's built-in node has label `void-research` and one executor.
  This is a local starter setup, not a separate security-isolated build agent.
  Move the job to a dedicated agent before running untrusted code or sharing Jenkins.
- The job owns a separate Jenkins-managed workspace; use its build console for the current location.
  It contains a fixed research source/evidence snapshot and the existing Python
  environment. No trading runtime config, `.env`, or credentials were provisioned.
- The inline pipeline adds a first-workspace bootstrap from
  `/tmp/void-research-source-lv_3zf9a`; completed workspaces do not need that source.
  If the workspace is deleted after that temporary snapshot expires, reprovision
  the workspace before building. Changes to the developer checkout are not deployed
  automatically; update the reviewed snapshot and inline pipeline together.
- `manifest.json` records the snapshot commit, source/evidence hashes, package
  versions and original checkout provenance under `deployment`.
- No schedule is enabled. The optional diagnostic dataset is not provisioned.
- Outputs are Markdown, JSON and JUnit XML. Visualization is Jenkins native only.

## Project organization in Jenkins

Open http://127.0.0.1:8080/job/VOID-SYSTEMS/ for the native department overview.

The separate `whole-system` Multibranch Pipeline is documented in
`docs/jenkins_whole_system.md`. Its `master` build #3 passed all ten stages and
1,088 tests; it does not replace the three existing single-branch jobs.

| Department | Current Jenkins status | Intended validation scope |
|---|---|---|
| Research | `void-research` configured; build #2 verified | Data quality, frozen evidence, research tests and statistical gates |
| Trading Engineering | `cpp-validation` configured; build #3 SUCCESS, 119 tests passed | C++ configure/build, core correctness and latency diagnostic |
| Intelligence | `agent-validation` configured; build #1 SUCCESS, 218 tests passed | Existing Python agent test group in test mode |
| Risk & Governance | Folder created; no job configured | Risk validation and approval evidence |
| Infrastructure | Folder created; no job configured | Configuration and monitoring tests |

These are ordinary nested Jenkins folders. The research job's previous root URL
changed when it moved into `VOID-SYSTEMS/Research`; its build history remains intact.
The validation jobs have native Pipeline Graph View stage graphs:

- C++: http://127.0.0.1:8080/job/VOID-SYSTEMS/job/Trading-Engineering/job/cpp-validation/3/stages/
- Python: http://127.0.0.1:8080/job/VOID-SYSTEMS/job/Intelligence/job/agent-validation/1/stages/

Their definitions are `Jenkinsfile.trading-validation` and
`Jenkinsfile.intelligence-validation`. The local Jenkins jobs use inline copies
of these files and the same static source revision, `04f1b6d12b89fe19c04dbc606ff776cf12377fd9`,
from `/tmp/void-validation-source-20260925`. Each has a Jenkins-managed workspace,
JUnit results and a `SNAPSHOT.json` artifact. The C++ job includes the two
committed holiday/replay fixtures needed by `prod_core_tests`. The Python job
uses the repository `.venv` with `AGENT_TEST_MODE=true`; neither job starts an
engine, agent session or order flow.

These jobs are manually triggered and do not update when this checkout changes.
The `/tmp` snapshot is needed if a Jenkins workspace is removed; reprovision it
before such a build. For ongoing CI, configure reviewed source control checkout
and credentials, then switch to pipeline-from-SCM. Risk & Governance and
Infrastructure still have no validation jobs. No custom HTML, new plugins,
schedules or trading controls were added for this organization.

## Local Jenkins setup

1. Complete Jenkins unlock and initial administrator setup in the browser.
   Never put the unlock password or API tokens in this repository or build logs.
2. Install the supported Jenkins plugins: **Pipeline**, **Git**, **JUnit**,
   **Timestamper**, and **Pipeline Graph View**. Use versions compatible with the
   installed Jenkins controller.
3. Provision an isolated Linux research agent with label `void-research`.
   Its workspace needs a repository checkout, the pinned Python environment as
   `.venv`, and the exact research evidence referenced by the approved protocol.
   Existing generated evidence might need explicit provisioning if not tracked.
4. Keep the agent separate from the developer's active checkout. Provision only
   research code/data; do not give it trading credentials, engine-control access,
   or a copy of `.env`/`config.yaml` containing secrets. Do not grant traversal
   of the entire home directory merely to make this job work.
5. Create a **Pipeline** job named `void-research`. Select **Pipeline script from
   SCM**, Git, the approved repository/ref, and script path `Jenkinsfile.research`.
   A local deployment snapshot may instead use an inline copy of that file in a
   pre-provisioned workspace; record its source revision.
6. Run **Build with Parameters** with `RUN_DIAGNOSTIC=false` first.
7. Open **Pipeline Overview**, **Test Result**, and **Artifacts**. Review
   `runtime/jenkins/build-<number>/REPORT.md` and `summary.json`.
8. Enable the optional diagnostic only after provisioning its read-only dataset
   directories. There is no automatic schedule in this initial job.

Use one executor for the research agent on this machine. Builds of this job are
serialized; BLAS/OpenMP threads are limited to one. Jenkins stops a build after
four hours, keeps 20 build records and artifacts for the latest 10 builds.
Archive retention is not workspace cleanup: retained `runtime/jenkins/`
directories also need deliberate storage management.

Stage restart is disabled. A new build always freezes a fresh input bundle;
reusing a run directory is rejected. Do not run unreviewed PR code on this local
research agent.

## Local verification without Jenkins

From the repository root, choose a new run directory:

```bash
set -e
RUN_DIR=runtime/jenkins/manual-check-001
for stage in prepare tests quality rank integrity report; do
  .venv/bin/python infrastructure/ops/scripts/jenkins_research.py "$stage" --run-dir "$RUN_DIR"
done
```

To exercise diagnostic mode, insert `replay` between `quality` and `rank`.
Every output remains under the selected run directory. A failure leaves its
stage record; run the `report` command separately with
`--build-result FAILURE` to view the failed run.

## Outcomes and next actions

| Outcome | Meaning | Next action |
|---|---|---|
| `REVIEW_REQUIRED` | At least one eligible document receives the ranker's research recommendation | Review dated evidence and remaining operational limitations |
| `NO_QUALIFIED_CANDIDATE` | Eligible documents were scored; none qualified | Preserve negative results; inspect failed gates |
| `BLOCKED_DATA_QUALITY` | No candidate was eligible for ranking | Resolve the exact input/quality blocker through the existing approval process |
| `INCOMPLETE` | A mandatory stage has not completed | Inspect skipped/missing stages; start a fresh build |
| `EXECUTION_FAILED` | A stage failed or Jenkins aborted the run | Inspect logs and artifacts; fix the cause and rerun |

Every summary has `promotion_allowed=false` and `activation_allowed=false`.
The MFT-022 evidence pack, named Head-of-Trading approval, clean paper sessions
and operational/compliance gates remain outside this job.

## References

- [Jenkins Pipeline syntax](https://www.jenkins.io/doc/book/pipeline/syntax/)
- [Pipeline Graph View](https://plugins.jenkins.io/pipeline-graph-view/)
