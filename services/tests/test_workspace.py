import pytest

from factory.workspace import LocalWorkspace, WorkspaceError, clean_path


@pytest.mark.parametrize("bad", ["/etc/passwd", "../x", "a/../../x", "", "C:/x", "\\\\server\\share"])
def test_clean_path_refuses_escapes(bad):
    with pytest.raises(WorkspaceError):
        clean_path(bad)


def test_clean_path_normalises():
    assert clean_path("app/./api//src/x.ts") == "app/api/src/x.ts"


def test_local_roundtrip(tmp_path):
    ws = LocalWorkspace(tmp_path)
    ws.write("docs/a.md", "hello")
    assert ws.read("docs/a.md") == "hello"
    assert ws.list("docs") == ["docs/a.md"]
    assert ws.exists("docs/a.md")
    ws.delete("docs/a.md")
    assert not ws.exists("docs/a.md")
    with pytest.raises(WorkspaceError):
        ws.read("docs/a.md")


def test_copy_template_skips_build_output(tmp_path, templates_dir):
    ws = LocalWorkspace(tmp_path / "ws")
    count = ws.copy_tree_from(f"{templates_dir}/serverless-webapp", "app")
    files = ws.list("app")
    assert count == len(files)
    assert "app/package.json" in files
    assert "app/infra/stack.ts" in files
    assert not [f for f in files if "node_modules" in f or "/dist/" in f or "cdk.out" in f]
