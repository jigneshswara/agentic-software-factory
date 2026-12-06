from factory.tools import file_tools
from factory.workspace import LocalWorkspace


def tools_by_name(ws, **kw):
    return {t.tool_name: t for t in file_tools(ws, **kw)}


def test_writes_only_under_app(tmp_path):
    t = tools_by_name(LocalWorkspace(tmp_path))
    assert t["write_file"](path="app/x.ts", content="ok").startswith("wrote")
    assert "error" in t["write_file"](path="docs/spec.md", content="tampered")
    assert "error" in t["write_file"](path="../escape.txt", content="x")
    assert "error" in t["write_file"](path="app/package-lock.json", content="{}")
    assert "error" in t["write_file"](path="app/node_modules/x/index.js", content="")


def test_read_only_has_no_write(tmp_path):
    t = tools_by_name(LocalWorkspace(tmp_path), read_only=True)
    assert set(t) == {"list_files", "read_file"}


def test_read_and_list(tmp_path):
    ws = LocalWorkspace(tmp_path)
    ws.write("docs/spec.md", "# Spec")
    t = tools_by_name(ws)
    assert t["read_file"](path="docs/spec.md") == "# Spec"
    assert t["list_files"](prefix="docs") == "docs/spec.md"
    assert t["read_file"](path="missing.md").startswith("error")
