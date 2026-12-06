"""Step Functions task: record a status change and a progress event for the UI."""

from __future__ import annotations

from factory.runstore import RunStore

TERMINAL = {"SUCCEEDED", "FAILED"}


def handler(event: dict, _context) -> dict:
    store = RunStore()
    run_id = event["runId"]
    fields = {k: event[k] for k in ("status", "stage", "fixRound") if k in event}
    if event.get("error"):
        fields["error"] = str(event["error"])[:2000]
    if fields:
        store.update(run_id, **fields)
    if event.get("message"):
        store.event(run_id, event.get("stage", "status"), event["message"],
                    level="error" if event.get("status") == "FAILED" else "info")
    if event.get("status") in TERMINAL:
        store.remove(run_id, "taskToken")
    return {"ok": True}
