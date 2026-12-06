"""Step Functions task (waitForTaskToken): pause a run until the user answers an approval gate."""

from __future__ import annotations

from factory.runstore import RunStore


def handler(event: dict, _context) -> dict:
    store = RunStore()
    run_id, gate = event["runId"], event["gate"]
    store.update(run_id, status="AWAITING_APPROVAL", stage=f"approve-{gate}", gate=gate, taskToken=event["taskToken"])
    store.event(run_id, f"approve-{gate}", f"Waiting for you to approve the {gate}")
    return {"waiting": gate}
