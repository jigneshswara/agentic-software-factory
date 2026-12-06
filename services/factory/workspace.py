"""A run's workspace: generated docs and app source, stored locally or in S3.

Paths are always relative and POSIX-style (for example "app/api/src/handler.ts").
"""

from __future__ import annotations

import os
import posixpath
from abc import ABC, abstractmethod
from pathlib import Path

MAX_FILE_BYTES = 400_000


class WorkspaceError(ValueError):
    pass


def clean_path(path: str) -> str:
    """Normalise a relative path and refuse anything that escapes the workspace."""
    if not path or path.startswith(("/", "\\")) or ":" in path.split("/")[0]:
        raise WorkspaceError(f"path must be relative: {path!r}")
    norm = posixpath.normpath(path.replace("\\", "/"))
    if norm == "." or norm.startswith("../") or norm == "..":
        raise WorkspaceError(f"path escapes the workspace: {path!r}")
    return norm


class Workspace(ABC):
    @abstractmethod
    def read(self, path: str) -> str: ...

    @abstractmethod
    def write(self, path: str, content: str) -> None: ...

    @abstractmethod
    def delete(self, path: str) -> None: ...

    @abstractmethod
    def list(self, prefix: str = "") -> list[str]: ...

    def exists(self, path: str) -> bool:
        return clean_path(path) in self.list(posixpath.dirname(clean_path(path)))

    def copy_tree_from(self, source_dir: str | Path, dest_prefix: str) -> int:
        """Copy a local directory (a template) into the workspace. Returns files copied."""
        source = Path(source_dir)
        count = 0
        for file in sorted(source.rglob("*")):
            if file.is_dir() or {"node_modules", "cdk.out", "dist"} & set(file.parts):
                continue
            rel = file.relative_to(source).as_posix()
            self.write(posixpath.join(dest_prefix, rel), file.read_text(encoding="utf-8"))
            count += 1
        return count


class LocalWorkspace(Workspace):
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _full(self, path: str) -> Path:
        return self.root / clean_path(path)

    def read(self, path: str) -> str:
        full = self._full(path)
        if not full.is_file():
            raise WorkspaceError(f"no such file: {path}")
        return full.read_text(encoding="utf-8")

    def write(self, path: str, content: str) -> None:
        if len(content.encode("utf-8")) > MAX_FILE_BYTES:
            raise WorkspaceError(f"file too large: {path}")
        full = self._full(path)
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(content, encoding="utf-8")

    def delete(self, path: str) -> None:
        full = self._full(path)
        if full.is_file():
            full.unlink()

    def list(self, prefix: str = "") -> list[str]:
        base = self.root / clean_path(prefix) if prefix else self.root
        if not base.exists():
            return []
        return sorted(p.relative_to(self.root).as_posix() for p in base.rglob("*") if p.is_file())


class S3Workspace(Workspace):
    """Workspace under s3://bucket/runs/<run_id>/workspace/."""

    def __init__(self, bucket: str, run_id: str, s3_client=None):
        import boto3

        self.bucket = bucket
        self.base = f"runs/{run_id}/workspace/"
        self.s3 = s3_client or boto3.client("s3")

    def _key(self, path: str) -> str:
        return self.base + clean_path(path)

    def read(self, path: str) -> str:
        try:
            obj = self.s3.get_object(Bucket=self.bucket, Key=self._key(path))
        except self.s3.exceptions.NoSuchKey as exc:
            raise WorkspaceError(f"no such file: {path}") from exc
        return obj["Body"].read().decode("utf-8")

    def write(self, path: str, content: str) -> None:
        data = content.encode("utf-8")
        if len(data) > MAX_FILE_BYTES:
            raise WorkspaceError(f"file too large: {path}")
        self.s3.put_object(Bucket=self.bucket, Key=self._key(path), Body=data)

    def delete(self, path: str) -> None:
        self.s3.delete_object(Bucket=self.bucket, Key=self._key(path))

    def list(self, prefix: str = "") -> list[str]:
        full_prefix = self.base + (clean_path(prefix) + "/" if prefix else "")
        keys: list[str] = []
        for page in self.s3.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=full_prefix):
            keys.extend(o["Key"][len(self.base) :] for o in page.get("Contents", []))
        return sorted(keys)


def workspace_for(run_id: str) -> Workspace:
    """S3 in the cloud (ARTIFACTS_BUCKET set), a local folder otherwise."""
    bucket = os.environ.get("ARTIFACTS_BUCKET")
    if bucket:
        return S3Workspace(bucket, run_id)
    return LocalWorkspace(Path(os.environ.get("ASF_LOCAL_ROOT", "out")) / run_id)
