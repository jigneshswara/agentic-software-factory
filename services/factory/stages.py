"""Pipeline stages. Each stage reads and writes the run workspace and returns a small JSON-able result.

The same functions run inside AgentCore Runtime (driven by Step Functions) and locally (driven by cli.py).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import render
from .agents import prompts
from .agents.runner import AgentRunner
from .schemas import Architecture, Review, Spec
from .tiers import TierPolicy, policy
from .tools import file_tools
from .workspace import Workspace, WorkspaceError

TEMPLATE = "serverless-webapp"
BUILD_LOG = "logs/build.log"
MAX_LOG_CHARS = 12_000


@dataclass
class RunContext:
    run_id: str
    brief: str
    tier: str
    workspace: Workspace
    runner: AgentRunner
    feedback: str = ""
    templates_dir: str = field(
        default_factory=lambda: os.environ.get(
            "ASF_TEMPLATES_DIR", str(Path(__file__).resolve().parents[2] / "templates")
        )
    )
    emit: Callable[[str, str], None] = lambda stage, message: None

    @property
    def policy(self) -> TierPolicy:
        return policy(self.tier)

    def load_spec(self) -> Spec:
        return Spec.model_validate_json(self.workspace.read("docs/spec.json"))

    def load_architecture(self) -> Architecture:
        return Architecture.model_validate_json(self.workspace.read("docs/architecture.json"))


def requirements(ctx: RunContext) -> dict:
    prompt = f"Brief from the user:\n\n{ctx.brief.strip()}\n"
    if ctx.feedback:
        prev = ctx.workspace.read("docs/spec.md") if ctx.workspace.exists("docs/spec.md") else ""
        prompt += f"\nA previous spec was reviewed. Revise it.\n\nPrevious spec:\n{prev}\n\nFeedback:\n{ctx.feedback}\n"
    ctx.emit("requirements", "Writing the requirements spec")
    spec = ctx.runner.structured(
        "requirements", prompts.with_tier(prompts.REQUIREMENTS, ctx.policy, "docs"), prompt, Spec
    )
    ctx.workspace.write("docs/spec.json", spec.model_dump_json(indent=2))
    ctx.workspace.write("docs/spec.md", render.spec_md(spec, ctx.tier))
    return {"title": spec.title, "stories": len(spec.user_stories), "openQuestions": len(spec.open_questions)}


def architecture(ctx: RunContext) -> dict:
    spec = ctx.load_spec()
    prompt = f"Requirements spec:\n\n{ctx.workspace.read('docs/spec.md')}"
    if ctx.feedback:
        prompt += f"\n\nFeedback on the previous architecture, address it:\n{ctx.feedback}"
    ctx.emit("architecture", "Designing the architecture")
    arch = ctx.runner.structured(
        "architect", prompts.with_tier(prompts.ARCHITECT, ctx.policy, "docs"), prompt, Architecture
    )
    ws = ctx.workspace
    ws.write("docs/architecture.json", arch.model_dump_json(indent=2))
    ws.write("docs/architecture.md", render.architecture_md(arch, spec.title))
    ws.write("docs/design.md", render.design_md(arch, spec.title))
    ws.write("docs/deployment.md", render.deployment_md(arch, spec.title, ctx.tier))
    return {"components": len(arch.components), "routes": len(arch.api)}


def develop(ctx: RunContext) -> dict:
    ws = ctx.workspace
    if not ws.list("app"):
        copied = ws.copy_tree_from(Path(ctx.templates_dir) / TEMPLATE, "app")
        ctx.emit("develop", f"Copied the {TEMPLATE} template ({copied} files)")
    ctx.emit("develop", "Writing the application code")
    prompt = (
        f"Implement the app described in docs/spec.md and docs/design.md for run {ctx.run_id}. "
        "The template is already in app/."
    )
    summary = ctx.runner.with_tools(
        "developer",
        prompts.with_tier(prompts.DEVELOPER, ctx.policy, "tests"),
        prompt,
        file_tools(ws),
    )
    ws.write("docs/develop-summary.md", f"# Development summary\n\n{summary}\n")
    return {"files": len(ws.list("app"))}


def review(ctx: RunContext, round_no: int) -> dict:
    ctx.emit("review", f"Reviewing the code (round {round_no})")
    result = ctx.runner.with_tools(
        "reviewer",
        prompts.with_tier(prompts.REVIEWER, ctx.policy, "review"),
        "Review the app under app/ against docs/spec.md and docs/design.md. "
        "When you have read enough, give your verdict.",
        file_tools(ctx.workspace, read_only=True),
    )
    verdict = ctx.runner.structured(
        "reviewer",
        "Convert this code review into the structured format. Keep every finding.",
        result,
        Review,
    )
    ws = ctx.workspace
    ws.write(f"docs/review-{round_no}.json", verdict.model_dump_json(indent=2))
    ws.write(f"docs/review-{round_no}.md", render.review_md(verdict, round_no))
    passed = verdict.passed and not verdict.blocking()
    return {"passed": passed, "blocking": len(verdict.blocking()), "round": round_no}


def fix(ctx: RunContext, round_no: int, reason: str = "review") -> dict:
    ws = ctx.workspace
    problems: list[str] = []
    review_file = f"docs/review-{round_no}.json"
    if reason == "review" and ws.exists(review_file):
        rv = Review.model_validate_json(ws.read(review_file))
        problems += [f"[{f.severity}] {f.file}: {f.issue} Suggested fix: {f.suggestion}" for f in rv.blocking()]
    if reason == "build":
        try:
            log = ws.read(BUILD_LOG)[-MAX_LOG_CHARS:]
            problems.append(f"The build, tests or deploy failed. End of the log:\n```\n{log}\n```")
        except WorkspaceError:
            problems.append("The build failed but no log was captured. Check package.json scripts and imports.")
    if not problems:
        return {"fixed": 0, "round": round_no}
    ctx.emit("fix", f"Fixing {len(problems)} problem(s) from {reason}")
    summary = ctx.runner.with_tools(
        "fixer",
        prompts.with_tier(prompts.FIXER, ctx.policy, "tests"),
        "Fix these problems in app/:\n\n" + "\n\n".join(problems),
        file_tools(ws),
    )
    ws.write(f"docs/fix-{reason}-{round_no}.md", f"# Fixes, round {round_no} ({reason})\n\n{summary}\n")
    return {"fixed": len(problems), "round": round_no}


STAGES = {
    "requirements": lambda ctx, p: requirements(ctx),
    "architecture": lambda ctx, p: architecture(ctx),
    "develop": lambda ctx, p: develop(ctx),
    "review": lambda ctx, p: review(ctx, int(p.get("round", 1))),
    "fix": lambda ctx, p: fix(ctx, int(p.get("round", 1)), p.get("reason", "review")),
}


def run_stage(name: str, ctx: RunContext, params: dict | None = None) -> dict:
    if name not in STAGES:
        raise ValueError(f"unknown stage {name!r}; expected one of {sorted(STAGES)}")
    result = STAGES[name](ctx, params or {})
    json.dumps(result)  # results travel through Step Functions; fail early if not JSON
    return result
