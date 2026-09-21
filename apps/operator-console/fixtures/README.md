# Fixtures

`snapshot.json` is the canonical v1 fixture consumed by the Phase 1 gateway.
It matches `/api/v1/snapshot` and is refreshed with current envelope timestamps
when `gateway.py --mock` runs.

The older endpoint-specific fixtures are retained as historical design inputs;
they are not served, imported, or claimed to match the current C++ payloads.
