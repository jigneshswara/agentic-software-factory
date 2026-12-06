"""Step Functions task (waitForTaskToken): hand a stage to the agent runtime and return at once.

The runtime calls SendTaskSuccess/Failure with the same token when the stage finishes.
"""

from __future__ import annotations

import json
import os

import boto3

agentcore = boto3.client("bedrock-agentcore")


def handler(event: dict, _context) -> dict:
    run_id = event["runId"]
    payload = {
        "stage": event["stage"],
        "runId": run_id,
        "taskToken": event["taskToken"],
        "params": event.get("params") or {},
    }
    # One runtime session per run and stage keeps each stage's microVM isolated.
    session_id = f"{run_id}-{event['stage']}-{event.get('params', {}).get('round', 0)}".ljust(33, "0")
    resp = agentcore.invoke_agent_runtime(
        agentRuntimeArn=os.environ["AGENT_RUNTIME_ARN"],
        runtimeSessionId=session_id,
        contentType="application/json",
        accept="application/json",
        payload=json.dumps(payload).encode("utf-8"),
    )
    body = resp["response"].read().decode("utf-8")
    result = json.loads(body) if body else {}
    if not result.get("accepted"):
        raise RuntimeError(f"agent runtime refused the stage: {body[:500]}")
    return result
