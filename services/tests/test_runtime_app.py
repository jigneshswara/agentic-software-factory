import threading

from factory import runtime_app


def test_rejects_incomplete_payload():
    assert runtime_app.invoke({"stage": "develop"})["accepted"] is False
    assert runtime_app.invoke({"stage": "nope", "runId": "r", "taskToken": "t"})["accepted"] is False


def test_accepts_and_runs_in_background(monkeypatch):
    done = threading.Event()
    seen = {}

    def fake_execute(payload, task_id):
        seen.update(payload)
        runtime_app.app.complete_async_task(task_id)
        done.set()

    monkeypatch.setattr(runtime_app, "_execute", fake_execute)
    result = runtime_app.invoke({"stage": "requirements", "runId": "r1", "taskToken": "tok"})
    assert result == {"accepted": True, "stage": "requirements", "runId": "r1"}
    assert done.wait(5)
    assert seen["taskToken"] == "tok"


def test_failure_is_reported_to_step_functions(monkeypatch):
    calls = {}

    class Sfn:
        def send_task_failure(self, **kw):
            calls["failure"] = kw

        def send_task_success(self, **kw):
            calls["success"] = kw

    class Store:
        def get(self, run_id):
            return None

        def event(self, *a, **k):
            calls.setdefault("events", []).append(a)

    monkeypatch.setattr(runtime_app, "sfn", Sfn())
    monkeypatch.setattr(runtime_app, "RunStore", Store)
    task_id = runtime_app.app.add_async_task("t")
    runtime_app._execute({"runId": "missing", "stage": "develop", "taskToken": "tok"}, task_id)
    assert "failure" in calls and "success" not in calls
    assert calls["failure"]["taskToken"] == "tok"
