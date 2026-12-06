import http.server
import json
import threading

import pytest

from handlers import api, verify


class FakeStore:
    def __init__(self):
        self.runs, self.events_log, self.updates = {}, [], []

    def create(self, owner, brief, tier, name):
        run = {"runId": "abc", "owner": owner, "brief": brief, "tier": tier, "name": name, "status": "QUEUED"}
        self.runs["abc"] = run
        return run

    def get(self, run_id):
        return self.runs.get(run_id)

    def update(self, run_id, **fields):
        self.runs[run_id].update(fields)
        self.updates.append(fields)

    def remove(self, run_id, *attrs):
        for a in attrs:
            self.runs[run_id].pop(a, None)

    def event(self, run_id, stage, message, level="info"):
        self.events_log.append((stage, message))

    def list_for(self, owner):
        return [r for r in self.runs.values() if r["owner"] == owner]


class FakeSfn:
    def __init__(self):
        self.started, self.answers = [], []

    def start_execution(self, **kw):
        self.started.append(kw)

    def send_task_success(self, **kw):
        self.answers.append(kw)


@pytest.fixture
def env(monkeypatch):
    store, sfn = FakeStore(), FakeSfn()
    monkeypatch.setattr(api, "_store", lambda: store)
    monkeypatch.setattr(api, "sfn", sfn)
    monkeypatch.setenv("STATE_MACHINE_ARN", "arn:aws:states:us-east-1:111111111111:stateMachine:asf")
    return store, sfn


def http_event(route, body=None, sub="user-1", params=None):
    return {
        "routeKey": route,
        "pathParameters": params or {},
        "body": json.dumps(body) if body is not None else None,
        "requestContext": {"authorizer": {"jwt": {"claims": {"sub": sub}}}},
    }


def test_create_run_starts_workflow_with_tier_gates(env):
    store, sfn = env
    res = api.handler(http_event("POST /runs", {"name": "Booker", "brief": "Book rooms", "tier": "demo"}), None)
    assert res["statusCode"] == 201
    started = json.loads(sfn.started[0]["input"])
    assert started["gates"] == {"spec": True, "architecture": True, "deploy": False}
    assert started["maxFixRounds"] == 3


def test_prototype_can_opt_into_spec_approval(env):
    _, sfn = env
    api.handler(http_event("POST /runs", {"brief": "x", "tier": "prototype", "requireSpecApproval": True}), None)
    assert json.loads(sfn.started[0]["input"])["gates"]["spec"] is True


@pytest.mark.parametrize("body", [{"brief": ""}, {"brief": "x", "tier": "enterprise"}, {"brief": "x" * 20001}])
def test_create_run_validates(env, body):
    assert api.handler(http_event("POST /runs", body), None)["statusCode"] == 400


def test_requires_auth(env):
    event = http_event("GET /runs")
    event["requestContext"] = {}
    assert api.handler(event, None)["statusCode"] == 401


def test_approval_flow(env):
    store, sfn = env
    api.handler(http_event("POST /runs", {"brief": "x"}), None)
    store.runs["abc"].update(status="AWAITING_APPROVAL", taskToken="tok", gate="spec")
    other = api.handler(http_event("POST /runs/{runId}/approval", {"approved": True}, sub="intruder",
                                   params={"runId": "abc"}), None)
    assert other["statusCode"] == 409
    no_feedback = api.handler(http_event("POST /runs/{runId}/approval", {"approved": False},
                                         params={"runId": "abc"}), None)
    assert no_feedback["statusCode"] == 400
    ok = api.handler(http_event("POST /runs/{runId}/approval", {"approved": True}, params={"runId": "abc"}), None)
    assert ok["statusCode"] == 200
    assert json.loads(sfn.answers[0]["output"]) == {"approved": True, "feedback": ""}
    assert "taskToken" not in store.runs["abc"]


def test_doc_names_are_checked(env):
    res = api.handler(http_event("GET /runs/{runId}/docs/{name}", params={"runId": "abc", "name": "../x"}), None)
    assert res["statusCode"] == 400


@pytest.fixture
def site():
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = {"/": b'<div id="root"></div>', "/health": b'{"status":"ok"}',
                    "/config.json": b'{"apiUrl":"x"}'}.get(self.path)
            self.send_response(200 if body else 404)
            self.end_headers()
            self.wfile.write(body or b"")

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_verify_checks_pass_on_a_working_app(site):
    checks = verify.check(site + "/", site, attempts=1, wait=0)
    assert all(c["passed"] for c in checks), checks
    assert "pass" in verify.report_md("App", site, site, checks)


def test_verify_fails_on_broken_api(site):
    checks = verify.check(site + "/", site + "/missing", attempts=1, wait=0)
    assert not checks[1]["passed"]
