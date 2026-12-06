"""Render structured agent outputs as Markdown documents."""

from __future__ import annotations

from .schemas import Architecture, Review, Spec


def spec_md(spec: Spec, tier: str) -> str:
    lines = [f"# {spec.title}: requirements spec", "", f"Quality tier: **{tier}**", "", spec.summary, ""]
    lines += ["## User stories", ""]
    for s in spec.user_stories:
        lines += [f"### {s.id}", "", f"As a {s.as_a}, I want {s.i_want}, so that {s.so_that}.", ""]
        lines += [f"- [ ] {c}" for c in s.acceptance_criteria] + [""]
    lines += ["## Data", ""]
    for e in spec.entities:
        lines += [f"### {e.name}", "", "| Field | Type | Required |", "| --- | --- | --- |"]
        lines += [f"| {f.name} | {f.type} | {'yes' if f.required else 'no'} |" for f in e.fields] + [""]
    for title, items in (
        ("Non-functional requirements", spec.non_functional),
        ("Out of scope", spec.out_of_scope),
        ("Open questions", spec.open_questions),
    ):
        if items:
            lines += [f"## {title}", ""] + [f"- {i}" for i in items] + [""]
    return "\n".join(lines)


def architecture_md(arch: Architecture, title: str) -> str:
    lines = [f"# {title}: architecture", "", arch.overview, "", "## Components", ""]
    lines += ["| Component | AWS service | Responsibility |", "| --- | --- | --- |"]
    lines += [f"| {c.name} | {c.aws_service} | {c.responsibility} |" for c in arch.components]
    lines += ["", "## Decisions", ""]
    for d in arch.decisions:
        lines += [f"### {d.title}", "", f"**Decision:** {d.decision}", "", f"**Why:** {d.rationale}", ""]
    lines += ["## Security", "", arch.security, "", "## Estimated cost", "", arch.estimated_monthly_cost, ""]
    return "\n".join(lines)


def design_md(arch: Architecture, title: str) -> str:
    lines = [f"# {title}: design", "", "## API", "", "| Method | Path | Description |", "| --- | --- | --- |"]
    lines += [f"| {r.method} | `{r.path}` | {r.description} |" for r in arch.api]
    lines += ["", "## Data model", "", arch.data_model, "", "## Screens", ""]
    lines += [f"- {s}" for s in arch.ui_screens] + [""]
    return "\n".join(lines)


def deployment_md(arch: Architecture, title: str, tier: str) -> str:
    return "\n".join([f"# {title}: deployment architecture", "", f"Quality tier: **{tier}**", "", arch.deployment, ""])


def review_md(review: Review, round_no: int) -> str:
    verdict = "passed" if review.passed else "changes needed"
    lines = [f"# Code review, round {round_no}: {verdict}", "", review.summary, ""]
    if review.findings:
        lines += ["| Severity | File | Issue | Suggestion |", "| --- | --- | --- | --- |"]
        lines += [f"| {f.severity} | `{f.file}` | {f.issue} | {f.suggestion} |" for f in review.findings]
    return "\n".join(lines) + "\n"
