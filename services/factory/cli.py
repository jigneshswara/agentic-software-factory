"""Run the planning and coding stages on your machine: python -m factory.cli "brief" --tier prototype

Uses Claude on Bedrock with your local AWS credentials. Writes docs and app source to ./out/<run-id>/.
Building and deploying the generated app is done by `npm run build && npm test && npx cdk deploy` in
out/<run-id>/app, or by the platform's CodeBuild step in the cloud.
"""

from __future__ import annotations

import argparse
import sys
import uuid
from pathlib import Path

from .agents.runner import StrandsRunner
from .stages import RunContext, run_stage
from .workspace import LocalWorkspace


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("brief", help="The brief, or @path/to/brief.md")
    parser.add_argument("--tier", default="prototype", choices=["prototype", "demo", "production"])
    parser.add_argument("--out", default="out")
    parser.add_argument("--stop-after", choices=["requirements", "architecture", "develop", "review"])
    args = parser.parse_args(argv)

    brief = Path(args.brief[1:]).read_text() if args.brief.startswith("@") else args.brief
    run_id = uuid.uuid4().hex[:12]
    ws = LocalWorkspace(Path(args.out) / run_id)
    ctx = RunContext(
        run_id=run_id,
        brief=brief,
        tier=args.tier,
        workspace=ws,
        runner=StrandsRunner(),
        emit=lambda stage, msg: print(f"[{stage}] {msg}", flush=True),
    )
    print(f"Run {run_id}: writing to {ws.root}")
    for stage in ("requirements", "architecture", "develop"):
        print(f"[{stage}] {run_stage(stage, ctx)}")
        if args.stop_after == stage:
            return 0
    for round_no in range(1, ctx.policy.max_fix_rounds + 1):
        result = run_stage("review", ctx, {"round": round_no})
        print(f"[review] {result}")
        if result["passed"] or args.stop_after == "review":
            break
        print(f"[fix] {run_stage('fix', ctx, {'round': round_no, 'reason': 'review'})}")
    print(f"Done. Docs in {ws.root / 'docs'}, app in {ws.root / 'app'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
