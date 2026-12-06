"""Step Functions task: package a run's app source for the sandboxed build.

The build project runs agent-written code (npm install scripts, tests, CDK synth), so it gets no AWS
permissions of its own. This function hands it short-lived presigned URLs instead: one to download
this run's source, and two to upload this run's build log and CDK assembly. Nothing else is reachable.
"""

from __future__ import annotations

import io
import os
import zipfile

import boto3

s3 = boto3.client("s3")
URL_SECONDS = 2 * 3600
MAX_SOURCE_BYTES = 50 * 1024 * 1024


def package_source(bucket: str, run_id: str) -> int:
    prefix = f"runs/{run_id}/workspace/app/"
    buf = io.BytesIO()
    count = total = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
            for obj in page.get("Contents", []):
                rel = obj["Key"][len(prefix):]
                if not rel or rel.startswith(("node_modules/", "cdk.out/")) or "/node_modules/" in rel:
                    continue
                total += obj["Size"]
                if total > MAX_SOURCE_BYTES:
                    raise ValueError("app source is larger than 50 MB")
                zf.writestr(rel, s3.get_object(Bucket=bucket, Key=obj["Key"])["Body"].read())
                count += 1
    if not count:
        raise ValueError(f"no app source found for run {run_id}")
    s3.put_object(Bucket=bucket, Key=f"runs/{run_id}/build/source.zip", Body=buf.getvalue())
    return count


def presign(bucket: str, key: str, method: str) -> str:
    op = "get_object" if method == "GET" else "put_object"
    return s3.generate_presigned_url(op, Params={"Bucket": bucket, "Key": key}, ExpiresIn=URL_SECONDS)


def handler(event: dict, _context) -> dict:
    bucket, run_id = os.environ["ARTIFACTS_BUCKET"], event["runId"]
    files = package_source(bucket, run_id)
    base = f"runs/{run_id}"
    return {
        "files": files,
        "sourceUrl": presign(bucket, f"{base}/build/source.zip", "GET"),
        "assemblyUrl": presign(bucket, f"{base}/build/assembly.zip", "PUT"),
        "logUrl": presign(bucket, f"{base}/workspace/logs/build.log", "PUT"),
    }
