# Whole-system Jenkins multibranch validation

`VOID-SYSTEMS/whole-system` is a separate **Multibranch Pipeline**. It leaves
`Research/void-research`, `Trading-Engineering/cpp-validation`, and
`Intelligence/agent-validation` in place. The branch source supplies
`Jenkinsfile.system`; Jenkins creates a child job for each discovered branch.
The graph is Jenkins Pipeline Graph View. No custom HTML is used.

## System flow

```mermaid
flowchart LR
    branch[Git branch and revision] --> runtime[Safe test runtime]
    runtime --> config[Configuration and test coverage]
    config --> build[C++ system build]
    build --> core[C++ core and risk tests]
    core --> research[Research and cost parity]
    research --> agents[Intelligence agent tests]
    agents --> ops[Operations and governance tests]
    ops --> latency[Latency diagnostic]
    latency --> review[Review-only evidence]
```

| Stage | Check | Output or stop rule |
|---|---|---|
| 01 Source branch | Checkout the branch Jenkins indexed; verify revision, expected files and absence of `.env` | Missing or inaccessible source stops the build |
| 02 Safe test runtime | Use the repository Python environment and local GoogleTest source | Missing runtime stops the build; no package install |
| 03 Configuration and coverage | Parse `config.yaml`; verify every Python unit test belongs to exactly one existing CI group; require observe-only and inactive stat-arb configuration | Invalid or unsafe configuration stops the build |
| 04 Build C++ system | CMake Release build with DPDK and LTO disabled, two build workers | Compile failure stops dependent stages; does not start the engine |
| 05 C++ core and risk | Run the five existing correctness binaries | JUnit XML; any failure stops the build |
| 06 Research and cost parity | Require the built India-cost binary, then run the existing research Python group | JUnit XML; cost parity cannot silently skip for a missing binary |
| 07 Intelligence agents | Run the existing agent Python group with `AGENT_TEST_MODE=true` | JUnit XML; no operational agents start |
| 08 Operations and governance | Run the existing ops Python group | JUnit XML; no session or order controls run |
| 09 Latency diagnostic | Run the existing `latency_regression` executable | Diagnostic output in the build log |
| 10 Review-only outcome | Write `system-review.json` with branch provenance and validation result | Always records `promotion_allowed=false` and `activation_allowed=false` |

The research evidence-review job remains separate: it reassesses frozen candidate
evidence and named approval lineage. Passing these whole-system tests does not
approve a candidate or establish paper/live readiness. No deployment, engine
start, order placement, configuration reload or approval-rule change is in this
pipeline. Jenkins archives JUnit XML and the source revision when available.

## Local source and current status

- Multibranch item: http://127.0.0.1:8080/job/VOID-SYSTEMS/job/whole-system/
- Verified native stage graph: http://127.0.0.1:8080/job/VOID-SYSTEMS/job/whole-system/job/master/3/stages/
- `master` build #3 succeeded on 2026-09-25. Jenkins reports 1,088 passing tests: 120 C++ and 968 Python (653 research, 218 agents, 97 ops). The latency diagnostic passed. `system-review.json`, JUnit XML, `BRANCH_COMMIT`, and `SOURCE_REVISION` were archived.
- The source is a local, Jenkins-owned Git mirror at `/var/lib/jenkins/whole-system-source-20260925-v2.git`. It contains committed repository revision `f46dbb62e46e14bc3c65cfbf5f5e9fc00c0a329c` plus `Jenkinsfile.system`; uncommitted checkout changes were excluded.
- No periodic scan or credential is configured. The mirror has one branch and does not follow this checkout or GitHub automatically. Update the mirror and rescan to validate a new branch revision; a private GitHub branch source with read-only Jenkins credentials would support normal branch updates.
- The user approved the Git plugin's local-checkout override for this Jenkins. It was enabled on the **current controller process** only. After Jenkins restarts, set `hudson.plugins.git.GitSCM.ALLOW_LOCAL_CHECKOUT=true` as a Jenkins JVM property (and on any build agents) before running this local-source job. This reduces the Git plugin's protection for every job using that process.
- The pinned `.venv` and GoogleTest bootstrap currently come from `/tmp/void-validation-source-20260925`; they must be reprovisioned if that temporary source disappears and the branch workspace is wiped.
- This local controller has one built-in executor. Use a dedicated build agent before indexing untrusted branches or pull requests.

For current broad CI coverage, `.github/workflows/build-and-test.yml` also runs
on GitHub. This Jenkins job adds a branch-specific native stage graph and a
review-only local validation path; it does not replace security audits or the
research evidence-review pipeline.
