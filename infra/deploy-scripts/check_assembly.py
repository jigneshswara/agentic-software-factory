"""Check a generated app's CDK cloud assembly before the trusted deploy step deploys it.

The assembly was synthesized by untrusted, agent-written code, so this refuses anything outside what
the app template is meant to produce: one stack with the expected name and environment, no Docker
image assets, only allowed resource types, and no IAM statements that grant broad or IAM powers.

Usage: python3 check_assembly.py <cdk.out dir> <stack name> <account> <region>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ALLOWED_TYPE_PREFIXES = (
    "AWS::ApiGatewayV2::",
    "AWS::CDK::Metadata",
    "AWS::CloudFront::",
    "AWS::DynamoDB::",
    "AWS::Events::Rule",
    "AWS::IAM::Policy",
    "AWS::IAM::Role",
    "AWS::Lambda::",
    "AWS::Logs::",
    "AWS::S3::Bucket",
    "AWS::S3::BucketPolicy",
    "AWS::SQS::Queue",
    "Custom::CDKBucketDeployment",
    "Custom::S3AutoDeleteObjects",
)
FORBIDDEN_ACTIONS = ("*", "*:*", "iam:*", "sts:*", "organizations:*")
FORBIDDEN_ACTION_PREFIXES = ("iam:", "sts:", "organizations:", "account:")
ALLOWED_IAM_ACTIONS: set[str] = set()


def _actions(statement: dict) -> list[str]:
    action = statement.get("Action", [])
    return [action] if isinstance(action, str) else [a for a in action if isinstance(a, str)]


def _policy_documents(resource: dict):
    props = resource.get("Properties", {})
    if "PolicyDocument" in props:
        yield props["PolicyDocument"]
    for policy in props.get("Policies", []) or []:
        if isinstance(policy, dict) and "PolicyDocument" in policy:
            yield policy["PolicyDocument"]


def check(assembly_dir: str, stack_name: str, account: str, region: str) -> list[str]:
    root = Path(assembly_dir)
    manifest = json.loads((root / "manifest.json").read_text())
    problems: list[str] = []

    stacks = {k: v for k, v in manifest.get("artifacts", {}).items() if v.get("type") == "aws:cloudformation:stack"}
    if list(stacks) != [stack_name]:
        problems.append(f"expected exactly one stack named {stack_name}, found {sorted(stacks)}")
    for name, art in stacks.items():
        if art.get("environment") != f"aws://{account}/{region}":
            problems.append(f"stack {name} targets {art.get('environment')}, expected aws://{account}/{region}")

    for assets_file in root.glob("*.assets.json"):
        assets = json.loads(assets_file.read_text())
        if assets.get("dockerImages"):
            problems.append(f"{assets_file.name}: Docker image assets are not allowed")

    for template_file in root.glob("*.template.json"):
        template = json.loads(template_file.read_text())
        for logical_id, resource in template.get("Resources", {}).items():
            rtype = resource.get("Type", "")
            if not rtype.startswith(ALLOWED_TYPE_PREFIXES):
                problems.append(f"{logical_id}: resource type {rtype} is not allowed")
            for arn in resource.get("Properties", {}).get("ManagedPolicyArns", []) or []:
                if "service-role/AWSLambda" not in json.dumps(arn):
                    problems.append(f"{logical_id}: managed policy {json.dumps(arn)} is not allowed")
            for doc in _policy_documents(resource):
                statements = doc.get("Statement", [])
                for st in [statements] if isinstance(statements, dict) else statements:
                    if st.get("Effect") != "Allow":
                        continue
                    for action in _actions(st):
                        lowered = action.lower()
                        if lowered in FORBIDDEN_ACTIONS or (
                            lowered.startswith(FORBIDDEN_ACTION_PREFIXES) and lowered not in ALLOWED_IAM_ACTIONS
                        ):
                            problems.append(f"{logical_id}: IAM action {action} is not allowed")
    return problems


def main(argv: list[str]) -> int:
    if len(argv) != 5:
        print(__doc__)
        return 2
    problems = check(*argv[1:])
    if problems:
        print("The generated app's CDK assembly failed the deploy checks:")
        for p in problems:
            print(f"- {p}")
        return 1
    print("Assembly checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
