# CI pipeline

Every push to `master` and every pull request runs `.github/workflows/build-and-test.yml`,
one job per component. GitHub also draws this graph live on each run's summary page.

```mermaid
flowchart LR
    subgraph gov["Pull requests only (own workflow)"]
        cea["core-edit-authorization<br/>MFT-092 record check"]
    end

    subgraph sec["Security (MFT-089)"]
        audit["deps-audit<br/>pip-audit on pinned requirements"]
        leaks["secret-scan<br/>gitleaks, full history"]
    end

    config["config<br/>config.yaml is JSON<br/>test groups cover every file"]

    subgraph cpp["C++ trading core"]
        build["build-cpp<br/>cmake Release"]
        t1["prod_core_tests"]
        t2["test_fair_value_calc"]
        t3["test_regime_filter"]
        t4["test_slippage_model"]
        t5["test_india_transaction_costs"]
    end

    subgraph py["Python"]
        agents["python-test: agents<br/>control plane"]
        ops["python-test: ops<br/>scripts, monitoring"]
        research["python-research<br/>+ C++/Python cost cross-check"]
    end

    gate{{"build-and-test<br/>all green?"}}

    config --> build
    config --> agents
    config --> ops
    build --> t1 & t2 & t3 & t4 & t5
    build -- "cost binary (artifact)" --> research
    t1 & t2 & t3 & t4 & t5 & agents & ops & research --> gate
    audit & leaks --> gate
```

## Components

| Job | Checks | Needs |
|---|---|---|
| `config` | `config.yaml` parses as JSON (the engine reads it with nlohmann::json); every test file falls in exactly one Python group | — |
| `build-cpp` | Release build of the engine; packages the five test binaries | config |
| `cpp-test` ×5 | one job per C++ test binary | build-cpp |
| `python-test: agents` | tests that import `agents` | config |
| `python-test: ops` | all other tests | config |
| `python-research` | tests that import `data`, plus the cost cross-check against the C++ binary. **Fails** if the binary is missing, where the old single job would have skipped it | build-cpp |
| `deps-audit` | `pip-audit` finds no known vulnerability in any pinned Python package | — |
| `secret-scan` | `gitleaks` finds no secret in the full git history; reviewed false positives are listed by fingerprint in `.gitleaksignore` | — |
| `build-and-test` | green only if every job above is green. It keeps the old status-check name for branch protection | all |
| `core-edit-authorization` | separate workflow, pull requests only (MFT-092) | — |

## Dependency security

- **Dependabot alerts** and **Dependabot security updates** are on (repository settings). A vulnerable package gets an alert and a fix PR automatically.
- **Dependabot version updates** (`.github/dependabot.yml`) cover GitHub Actions only, weekly, in one grouped PR. Python pins are not bumped automatically, because a library version change can change research results (MFT-073). A pin moves when there is a security fix or a person decides to move it.
- **When `deps-audit` goes red with no code change**, a new advisory was published. Bump the pin (and re-run any study the package affects), or add `--ignore-vuln <ID>` to the job with a written reason.
- **No GitHub dependency review.** It needs the paid Advanced Security add-on on this account, even for a public repository. `deps-audit` runs on every PR too, so a PR that adds a vulnerable Python pin still fails.
- **Not covered:** the C++ toolchain's apt packages, which get patches from Ubuntu on `apt-get update`, and GoogleTest, which is pinned by SHA-256 in `CMakeLists.txt`.

`infrastructure/ops/scripts/ci_test_groups.py` puts each test file in a group based on what it imports, so a new test file is always in a group. Run it with `--demo` to check.
