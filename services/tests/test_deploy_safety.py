import importlib.util
import io
import json
import zipfile
from pathlib import Path

import pytest

from handlers import prepare_build

CHECKER = Path(__file__).resolve().parents[2] / "infra" / "deploy-scripts" / "check_assembly.py"
spec = importlib.util.spec_from_file_location("check_assembly", CHECKER)
check_assembly = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_assembly)


def write_assembly(tmp_path, resources, stack="asf-r1", env="aws://222222222222/us-east-1", docker=False):
    (tmp_path / "manifest.json").write_text(json.dumps({
        "artifacts": {stack: {"type": "aws:cloudformation:stack", "environment": env}},
    }))
    (tmp_path / f"{stack}.template.json").write_text(json.dumps({"Resources": resources}))
    (tmp_path / f"{stack}.assets.json").write_text(json.dumps({"dockerImages": {"x": {}} if docker else {}}))
    return str(tmp_path)


def role(statements=None, managed=None):
    props = {"AssumeRolePolicyDocument": {}}
    if managed:
        props["ManagedPolicyArns"] = managed
    if statements:
        props["Policies"] = [{"PolicyDocument": {"Statement": statements}}]
    return {"Type": "AWS::IAM::Role", "Properties": props}


def run_check(path):
    return check_assembly.check(path, "asf-r1", "222222222222", "us-east-1")


def test_template_like_assembly_passes(tmp_path):
    path = write_assembly(tmp_path, {
        "Table": {"Type": "AWS::DynamoDB::GlobalTable"},
        "Fn": {"Type": "AWS::Lambda::Function"},
        "Role": role([{"Effect": "Allow", "Action": ["dynamodb:GetItem"], "Resource": "*"}],
                     [{"Fn::Join": ["", ["arn:", {"Ref": "AWS::Partition"}, ":iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"]]}]),
    })
    assert run_check(path) == []


@pytest.mark.parametrize("resources,expected", [
    ({"U": {"Type": "AWS::IAM::User"}}, "AWS::IAM::User"),
    ({"E": {"Type": "AWS::EC2::Instance"}}, "AWS::EC2::Instance"),
    ({"R": role([{"Effect": "Allow", "Action": "*", "Resource": "*"}])}, "IAM action *"),
    ({"R": role([{"Effect": "Allow", "Action": ["iam:CreateUser"], "Resource": "*"}])}, "iam:CreateUser"),
    ({"R": role([{"Effect": "Allow", "Action": "sts:AssumeRole", "Resource": "*"}])}, "sts:AssumeRole"),
    ({"R": role(managed=["arn:aws:iam::aws:policy/AdministratorAccess"])}, "AdministratorAccess"),
])
def test_dangerous_resources_are_refused(tmp_path, resources, expected):
    problems = run_check(write_assembly(tmp_path, resources))
    assert any(expected in p for p in problems), problems


@pytest.mark.parametrize("kwargs", [{"stack": "other"}, {"env": "aws://999999999999/us-east-1"}, {"docker": True}])
def test_wrong_stack_environment_or_docker_assets_are_refused(tmp_path, kwargs):
    stack = kwargs.get("stack", "asf-r1")
    path = write_assembly(tmp_path, {}, **kwargs)
    assert check_assembly.check(path, "asf-r1", "222222222222", "us-east-1"), stack


class FakeS3:
    def __init__(self, objects):
        self.objects, self.put = objects, {}

    def get_paginator(self, _):
        objects = self.objects

        class P:
            def paginate(self, Bucket, Prefix):
                yield {"Contents": [{"Key": k, "Size": len(v)} for k, v in objects.items() if k.startswith(Prefix)]}
        return P()

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[Key])}

    def put_object(self, Bucket, Key, Body):
        self.put[Key] = Body

    def generate_presigned_url(self, op, Params, ExpiresIn):
        return f"https://signed/{op}/{Params['Key']}?expires={ExpiresIn}"


def test_prepare_build_packages_only_this_run(monkeypatch):
    fake = FakeS3({
        "runs/r1/workspace/app/package.json": b"{}",
        "runs/r1/workspace/app/node_modules/x/index.js": b"",
        "runs/r1/workspace/docs/spec.md": b"# spec",
        "runs/r2/workspace/app/secret.ts": b"other run",
    })
    monkeypatch.setattr(prepare_build, "s3", fake)
    monkeypatch.setenv("ARTIFACTS_BUCKET", "bucket")
    out = prepare_build.handler({"runId": "r1"}, None)
    assert out["files"] == 1
    names = zipfile.ZipFile(io.BytesIO(fake.put["runs/r1/build/source.zip"])).namelist()
    assert names == ["package.json"]
    assert "get_object/runs/r1/build/source.zip" in out["sourceUrl"]
    assert "put_object/runs/r1/build/assembly.zip" in out["assemblyUrl"]
    assert "put_object/runs/r1/workspace/logs/build.log" in out["logUrl"]
