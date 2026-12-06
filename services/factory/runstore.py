"""Run records in DynamoDB. Single table: pk=RUN#<id>, sk=META for the run, sk=EVENT#<ts> for progress."""

from __future__ import annotations

import os
import time
import uuid
from datetime import datetime, timezone
from typing import Any

STATUSES = (
    "QUEUED",
    "RUNNING",
    "AWAITING_APPROVAL",
    "DEPLOYING",
    "SUCCEEDED",
    "FAILED",
)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class RunStore:
    def __init__(self, table_name: str | None = None, dynamodb=None):
        import boto3

        self.table = (dynamodb or boto3.resource("dynamodb")).Table(table_name or os.environ["RUNS_TABLE"])

    def create(self, owner: str, brief: str, tier: str, name: str) -> dict[str, Any]:
        run_id = uuid.uuid4().hex[:12]
        item = {
            "pk": f"RUN#{run_id}",
            "sk": "META",
            "runId": run_id,
            "owner": owner,
            "name": name,
            "brief": brief,
            "tier": tier,
            "status": "QUEUED",
            "stage": "queued",
            "createdAt": now_iso(),
            "updatedAt": now_iso(),
            "gsi1pk": f"OWNER#{owner}",
            "gsi1sk": now_iso(),
        }
        self.table.put_item(Item=item)
        return item

    def get(self, run_id: str) -> dict[str, Any] | None:
        return self.table.get_item(Key={"pk": f"RUN#{run_id}", "sk": "META"}).get("Item")

    def update(self, run_id: str, **fields: Any) -> None:
        fields["updatedAt"] = now_iso()
        names = {f"#{k}": k for k in fields}
        values = {f":{k}": v for k, v in fields.items()}
        expr = "SET " + ", ".join(f"#{k} = :{k}" for k in fields)
        self.table.update_item(
            Key={"pk": f"RUN#{run_id}", "sk": "META"},
            UpdateExpression=expr,
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
        )

    def remove(self, run_id: str, *attrs: str) -> None:
        self.table.update_item(
            Key={"pk": f"RUN#{run_id}", "sk": "META"},
            UpdateExpression="REMOVE " + ", ".join(f"#{a}" for a in attrs),
            ExpressionAttributeNames={f"#{a}": a for a in attrs},
        )

    def event(self, run_id: str, stage: str, message: str, level: str = "info") -> None:
        ts = now_iso()
        self.table.put_item(
            Item={
                "pk": f"RUN#{run_id}",
                "sk": f"EVENT#{ts}#{uuid.uuid4().hex[:4]}",
                "ts": ts,
                "stage": stage,
                "message": message,
                "level": level,
                "expiresAt": int(time.time()) + 90 * 86400,
            }
        )

    def events(self, run_id: str, limit: int = 200) -> list[dict[str, Any]]:
        from boto3.dynamodb.conditions import Key

        resp = self.table.query(
            KeyConditionExpression=Key("pk").eq(f"RUN#{run_id}") & Key("sk").begins_with("EVENT#"),
            ScanIndexForward=False,
            Limit=limit,
        )
        return list(reversed(resp.get("Items", [])))

    def list_for(self, owner: str, limit: int = 50) -> list[dict[str, Any]]:
        from boto3.dynamodb.conditions import Key

        resp = self.table.query(
            IndexName="gsi1",
            KeyConditionExpression=Key("gsi1pk").eq(f"OWNER#{owner}"),
            ScanIndexForward=False,
            Limit=limit,
        )
        return resp.get("Items", [])
