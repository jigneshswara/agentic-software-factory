"""HTTP API for the web UI. Routes (all require a Cognito JWT):

POST /runs                      start a run: {"name", "brief", "tier", "requireSpecApproval"?}
GET  /runs                      list my runs
GET  /runs/{runId}              one run with its progress events and documents
GET  /runs/{runId}/docs/{name}  a generated Markdown document (spec.md, architecture.md, ...)
POST /runs/{runId}/approval     answer an approval gate: {"approved": bool, "feedback"?: str}
"""

from __future__ import annotations

import json
import os
import re

import boto3

from factory.runstore import RunStore
from factory.tiers import Tier, policy

from .common import body_of, owner_of, respond

MAX_BRIEF_CHARS = 20_000
DOC_NAME = re.compile(r"^[a-z0-9-]+\.md$")
PUBLIC_FIELDS = (
    "runId", "name", "brief", "tier", "status", "stage", "gate", "createdAt", "updatedAt",
    "webUrl", "apiUrl", "error", "fixRound",
)

sfn = boto3.client("stepfunctions")
s3 = boto3.client("s3")


def _store() -> RunStore:
    return RunStore()


def _public(run: dict) -> dict:
    return {k: run[k] for k in PUBLIC_FIELDS if k in run}


def _owned_run(store: RunStore, run_id: str, owner: str) -> dict | None:
    run = store.get(run_id)
    return run if run and run.get("owner") == owner else None


def create_run(event: dict, owner: str) -> dict:
    data = body_of(event)
    brief = str(data.get("brief", "")).strip()
    name = str(data.get("name", "")).strip()[:80] or "Untitled app"
    tier = str(data.get("tier", "prototype"))
    if not brief or len(brief) > MAX_BRIEF_CHARS:
        return respond(400, {"error": f"brief is required and must be under {MAX_BRIEF_CHARS} characters"})
    if tier not in {t.value for t in Tier}:
        return respond(400, {"error": "tier must be prototype, demo or production"})
    pol = policy(tier)
    store = _store()
    run = store.create(owner=owner, brief=brief, tier=tier, name=name)
    execution_input = {
        "runId": run["runId"],
        "tier": tier,
        "gates": {
            "spec": bool(data.get("requireSpecApproval", pol.require_spec_approval)),
            "architecture": pol.require_architecture_approval,
            "deploy": pol.require_deploy_approval,
        },
        "maxFixRounds": pol.max_fix_rounds,
        "fixRound": 0,
        "feedback": "",
    }
    sfn.start_execution(
        stateMachineArn=os.environ["STATE_MACHINE_ARN"],
        name=f"run-{run['runId']}",
        input=json.dumps(execution_input),
    )
    store.event(run["runId"], "queued", f"Run started at the {tier} tier")
    return respond(201, _public(run))


def get_run(run_id: str, owner: str) -> dict:
    store = _store()
    run = _owned_run(store, run_id, owner)
    if not run:
        return respond(404, {"error": "run not found"})
    prefix = f"runs/{run_id}/workspace/docs/"
    resp = s3.list_objects_v2(Bucket=os.environ["ARTIFACTS_BUCKET"], Prefix=prefix)
    docs = sorted(o["Key"][len(prefix):] for o in resp.get("Contents", []) if o["Key"].endswith(".md"))
    return respond(200, {**_public(run), "events": store.events(run_id), "docs": docs})


def get_doc(run_id: str, name: str, owner: str) -> dict:
    if not DOC_NAME.match(name):
        return respond(400, {"error": "bad document name"})
    if not _owned_run(_store(), run_id, owner):
        return respond(404, {"error": "run not found"})
    try:
        obj = s3.get_object(Bucket=os.environ["ARTIFACTS_BUCKET"], Key=f"runs/{run_id}/workspace/docs/{name}")
    except s3.exceptions.NoSuchKey:
        return respond(404, {"error": "document not found"})
    return respond(200, {"name": name, "markdown": obj["Body"].read().decode("utf-8")})


def answer_gate(event: dict, run_id: str, owner: str) -> dict:
    store = _store()
    run = _owned_run(store, run_id, owner)
    if not run or run.get("status") != "AWAITING_APPROVAL" or not run.get("taskToken"):
        return respond(409, {"error": "this run is not waiting for approval"})
    data = body_of(event)
    approved = bool(data.get("approved"))
    feedback = str(data.get("feedback", ""))[:5000]
    if not approved and not feedback.strip():
        return respond(400, {"error": "say what to change when you request changes"})
    sfn.send_task_success(
        taskToken=run["taskToken"], output=json.dumps({"approved": approved, "feedback": feedback})
    )
    store.remove(run_id, "taskToken")
    store.update(run_id, status="RUNNING")
    verb = "approved" if approved else "requested changes to"
    store.event(run_id, run.get("gate", "gate"), f"You {verb} the {run.get('gate', 'gate')}")
    return respond(200, {"ok": True})


def handler(event: dict, _context) -> dict:
    try:
        owner = owner_of(event)
        route = event.get("routeKey", "")
        params = event.get("pathParameters") or {}
        if route == "POST /runs":
            return create_run(event, owner)
        if route == "GET /runs":
            return respond(200, {"runs": [_public(r) for r in _store().list_for(owner)]})
        if route == "GET /runs/{runId}":
            return get_run(params["runId"], owner)
        if route == "GET /runs/{runId}/docs/{name}":
            return get_doc(params["runId"], params["name"], owner)
        if route == "POST /runs/{runId}/approval":
            return answer_gate(event, params["runId"], owner)
        return respond(404, {"error": "no such route"})
    except PermissionError as exc:
        return respond(401, {"error": str(exc)})
    except (ValueError, json.JSONDecodeError) as exc:
        return respond(400, {"error": str(exc)})
