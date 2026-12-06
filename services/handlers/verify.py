"""Step Functions task: smoke-test the deployed app and write the delivery report."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

import boto3

from factory.runstore import RunStore

s3 = boto3.client("s3")


def _get(url: str, attempts: int = 6, wait: float = 10.0) -> tuple[int, str]:
    """GET with retries: a fresh CloudFront distribution can take a minute to answer."""
    last: tuple[int, str] = (0, "")
    for i in range(attempts):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=15) as resp:
                return resp.status, resp.read(2000).decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            last = (exc.code, exc.read(500).decode("utf-8", "replace"))
        except (urllib.error.URLError, TimeoutError) as exc:
            last = (0, str(exc))
        if i < attempts - 1:
            time.sleep(wait)
    return last


def check(web_url: str, api_url: str, attempts: int = 6, wait: float = 10.0) -> list[dict]:
    checks = []
    for name, url, expect in (
        ("Web app loads", web_url, "<div id=\"root\""),
        ("API health", api_url.rstrip("/") + "/health", '"ok"'),
        ("Web config", web_url.rstrip("/") + "/config.json", "apiUrl"),
    ):
        status, body = _get(url, attempts, wait)
        checks.append({"name": name, "url": url, "status": status, "passed": status == 200 and expect in body})
    return checks


def report_md(name: str, web_url: str, api_url: str, checks: list[dict]) -> str:
    rows = "\n".join(
        f"| {c['name']} | {c['url']} | {c['status']} | {'pass' if c['passed'] else 'FAIL'} |" for c in checks
    )
    return (
        f"# {name}: delivery report\n\n"
        f"- Web app: {web_url}\n- API: {api_url}\n\n"
        "| Check | URL | HTTP status | Result |\n| --- | --- | --- | --- |\n"
        f"{rows}\n"
    )


def handler(event: dict, _context) -> dict:
    run_id = event["runId"]
    bucket = os.environ["ARTIFACTS_BUCKET"]
    base = f"runs/{run_id}/workspace/"
    outputs = json.loads(s3.get_object(Bucket=bucket, Key=base + "logs/outputs.json")["Body"].read())
    stack = next(iter(outputs.values()))
    web_url, api_url = stack["WebUrl"], stack["ApiUrl"]
    store = RunStore()
    run = store.get(run_id) or {}
    checks = check(web_url, api_url)
    s3.put_object(
        Bucket=bucket,
        Key=base + "docs/delivery.md",
        Body=report_md(run.get("name", "App"), web_url, api_url, checks).encode("utf-8"),
    )
    passed = all(c["passed"] for c in checks)
    store.update(run_id, webUrl=web_url, apiUrl=api_url)
    return {"passed": passed, "webUrl": web_url, "apiUrl": api_url, "checks": checks}
