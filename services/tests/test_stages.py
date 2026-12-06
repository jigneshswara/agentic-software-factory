import json

import pytest

from factory.stages import RunContext, run_stage
from factory.workspace import LocalWorkspace
from conftest import FakeRunner, blocking_review


def make_ctx(tmp_path, templates_dir, runner, tier="prototype"):
    events = []
    ctx = RunContext(run_id="r1", brief="Book meeting rooms", tier=tier, workspace=LocalWorkspace(tmp_path),
                     runner=runner, templates_dir=templates_dir, emit=lambda s, m: events.append((s, m)))
    return ctx, events


def test_full_prototype_flow_writes_every_document(tmp_path, templates_dir):
    runner = FakeRunner()
    ctx, events = make_ctx(tmp_path, templates_dir, runner)
    assert run_stage("requirements", ctx) == {"title": "Room Booker", "stories": 1, "openQuestions": 1}
    assert run_stage("architecture", ctx) == {"components": 1, "routes": 2}
    dev = run_stage("develop", ctx)
    assert dev["files"] > 10
    assert run_stage("review", ctx, {"round": 1}) == {"passed": True, "blocking": 0, "round": 1}
    docs = ctx.workspace.list("docs")
    for name in ("spec.md", "architecture.md", "design.md", "deployment.md", "review-1.md", "develop-summary.md"):
        assert f"docs/{name}" in docs
    assert "app/api/src/developer.ts" in ctx.workspace.list("app")
    assert "US-1" in ctx.workspace.read("docs/spec.md")
    assert "POST" in ctx.workspace.read("docs/design.md")
    assert events


def test_review_failure_then_fix(tmp_path, templates_dir):
    runner = FakeRunner(reviews=[blocking_review()])
    ctx, _ = make_ctx(tmp_path, templates_dir, runner)
    run_stage("requirements", ctx)
    run_stage("architecture", ctx)
    run_stage("develop", ctx)
    result = run_stage("review", ctx, {"round": 1})
    assert result == {"passed": False, "blocking": 1, "round": 1}
    fixed = run_stage("fix", ctx, {"round": 1, "reason": "review"})
    assert fixed == {"fixed": 1, "round": 1}
    assert "app/api/src/fixer.ts" in ctx.workspace.list("app")


def test_build_failure_feeds_log_to_fixer(tmp_path, templates_dir):
    ctx, _ = make_ctx(tmp_path, templates_dir, FakeRunner())
    ctx.workspace.write("logs/build.log", "error TS2304: Cannot find name 'Booking'")
    assert run_stage("fix", ctx, {"round": 2, "reason": "build"}) == {"fixed": 1, "round": 2}
    assert ctx.workspace.exists("docs/fix-build-2.md")


def test_requirements_revision_uses_feedback(tmp_path, templates_dir):
    ctx, _ = make_ctx(tmp_path, templates_dir, FakeRunner())
    run_stage("requirements", ctx)
    ctx.feedback = "Add recurring bookings"
    assert run_stage("requirements", ctx)["title"] == "Room Booker"


def test_unknown_stage(tmp_path, templates_dir):
    ctx, _ = make_ctx(tmp_path, templates_dir, FakeRunner())
    with pytest.raises(ValueError):
        run_stage("deploy-to-prod", ctx)


def test_results_are_json(tmp_path, templates_dir):
    ctx, _ = make_ctx(tmp_path, templates_dir, FakeRunner())
    json.dumps(run_stage("requirements", ctx))
