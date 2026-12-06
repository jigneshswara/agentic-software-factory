"""File tools for coding agents, bound to one workspace and limited to allowed prefixes."""

from __future__ import annotations

from strands import tool

from .workspace import Workspace, WorkspaceError, clean_path

MAX_LIST = 400


def file_tools(ws: Workspace, writable_prefixes: tuple[str, ...] = ("app/",), read_only: bool = False):
    """Return Strands tools that read anywhere in the workspace and write only under writable_prefixes."""

    def _check_writable(path: str) -> str:
        norm = clean_path(path)
        if read_only or not norm.startswith(writable_prefixes):
            raise WorkspaceError(f"writing is allowed only under {', '.join(writable_prefixes)}: {path}")
        if "/node_modules/" in f"/{norm}" or norm.endswith((".lock", "package-lock.json")):
            raise WorkspaceError(f"refusing to write generated or vendored file: {path}")
        return norm

    @tool
    def list_files(prefix: str = "") -> str:
        """List files in the project workspace.

        Args:
            prefix: Optional folder to list, such as "app/api". Empty lists everything.
        """
        try:
            files = ws.list(prefix)
        except WorkspaceError as exc:
            return f"error: {exc}"
        if len(files) > MAX_LIST:
            return "\n".join(files[:MAX_LIST]) + f"\n... {len(files) - MAX_LIST} more"
        return "\n".join(files) or "(no files)"

    @tool
    def read_file(path: str) -> str:
        """Read a text file from the project workspace.

        Args:
            path: Relative path, such as "app/api/src/handler.ts".
        """
        try:
            return ws.read(path)
        except WorkspaceError as exc:
            return f"error: {exc}"

    tools = [list_files, read_file]
    if read_only:
        return tools

    @tool
    def write_file(path: str, content: str) -> str:
        """Create or overwrite a text file in the app source. Always write the whole file.

        Args:
            path: Relative path under app/, such as "app/web/src/App.tsx".
            content: The complete file content.
        """
        try:
            ws.write(_check_writable(path), content)
        except WorkspaceError as exc:
            return f"error: {exc}"
        return f"wrote {path} ({len(content)} chars)"

    @tool
    def delete_file(path: str) -> str:
        """Delete a file from the app source.

        Args:
            path: Relative path under app/.
        """
        try:
            ws.delete(_check_writable(path))
        except WorkspaceError as exc:
            return f"error: {exc}"
        return f"deleted {path}"

    return tools + [write_file, delete_file]
