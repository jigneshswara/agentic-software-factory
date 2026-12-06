"""AgentCore Runtime entrypoint.

Step Functions calls a small Lambda that invokes this runtime with:
    {"stage": "develop", "runId": "...", "taskToken": "...", "params": {...}}
The runtime accepts the job at once, runs the stage in the background (agents can take many
minutes, longer than a Lambda can wait), then reports back with SendTaskSuccess or SendTaskFailure.
"""

from __future__ import annotations

import json
import logging
import threading
import traceback

import boto3
from bedrock_agentcore.runtime import BedrockAgentCoreApp

from .agents.runner import StrandsRunner
from .runstore import RunStore
from .stages import STAGES, RunContext, run_stage
from .workspace import workspace_for

log = logging.getLogger("asf.runtime")
app = BedrockAgentCoreApp()
sfn = boto3.client("stepfunctions")


def _execute(payload: dict, task_id: int) -> None:
    run_id, stage, token = payload["runId"], payload["stage"], payload["taskToken"]
    store = RunStore()
    try:
        run = store.get(run_id)
        if not run:
            raise ValueError(f"run {run_id} not found")
        store.update(run_id, status="RUNNING", stage=stage)
        ctx = RunContext(
            run_id=run_id,
            brief=run["brief"],
            tier=run["tier"],
            workspace=workspace_for(run_id),
            runner=StrandsRunner(trace_attributes={"asf.run_id": run_id}),
            feedback=(payload.get("params") or {}).get("feedback", ""),
            emit=lambda s, m: store.event(run_id, s, m),
        )
        result = run_stage(stage, ctx, payload.get("params"))
        store.event(run_id, stage, f"Finished {stage}")
        sfn.send_task_success(taskToken=token, output=json.dumps({"stage": stage, **result}))
    except Exception as exc:  # report every failure to the workflow so it never hangs
        log.exception("stage %s failed for run %s", stage, run_id)
        try:
            store.event(run_id, stage, f"{stage} failed: {exc}", level="error")
        except Exception:
            log.exception("could not record failure event")
        sfn.send_task_failure(
            taskToken=token,
            error=f"Stage.{type(exc).__name__}"[:256],
            cause=traceback.format_exc()[-32000:],
        )
    finally:
        app.complete_async_task(task_id)


@app.entrypoint
def invoke(payload: dict) -> dict:
    stage = payload.get("stage")
    if stage not in STAGES or not payload.get("runId") or not payload.get("taskToken"):
        return {"accepted": False, "error": "payload needs stage, runId and taskToken"}
    task_id = app.add_async_task(f"{stage}:{payload['runId']}")
    threading.Thread(target=_execute, args=(payload, task_id), daemon=True).start()
    return {"accepted": True, "stage": stage, "runId": payload["runId"]}


if __name__ == "__main__":
    app.run()
