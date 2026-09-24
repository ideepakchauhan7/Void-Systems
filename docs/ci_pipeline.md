# CI pipeline

Every push to `master` and every pull request runs `.github/workflows/build-and-test.yml`,
one job per component. GitHub also draws this graph live on each run's summary page.

```mermaid
flowchart LR
    subgraph gov["Governance (PRs only)"]
        cea["core-edit-authorization<br/>MFT-092 record check"]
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
| `build-and-test` | green only if every job above is green. It keeps the old status-check name for branch protection | all |
| `core-edit-authorization` | separate workflow, pull requests only (MFT-092) | — |

`infrastructure/ops/scripts/ci_test_groups.py` puts each test file in a group based on what it imports, so a new test file is always in a group. Run it with `--demo` to check.
