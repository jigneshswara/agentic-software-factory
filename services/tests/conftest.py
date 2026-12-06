import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from factory.schemas import (  # noqa: E402
    ApiRoute, Architecture, Component, Decision, Entity, EntityField, Finding, Review, Spec, UserStory,
)

TEMPLATES = Path(__file__).resolve().parents[2] / "templates"


def sample_spec() -> Spec:
    return Spec(
        title="Room Booker",
        summary="Lets staff book meeting rooms.",
        user_stories=[
            UserStory(id="US-1", as_a="staff member", i_want="to book a room", so_that="I have a place to meet",
                      acceptance_criteria=["A booking needs a room, a date and a time slot"]),
        ],
        entities=[Entity(name="Booking", fields=[EntityField(name="room", type="string")])],
        open_questions=["Should bookings need approval?"],
    )


def sample_architecture() -> Architecture:
    return Architecture(
        overview="A serverless web app.",
        components=[Component(name="API", aws_service="Lambda", responsibility="Business logic")],
        api=[ApiRoute(method="GET", path="/health", description="Health check"),
             ApiRoute(method="POST", path="/bookings", description="Create a booking")],
        data_model="pk=BOOKING#id, sk=META",
        ui_screens=["Booking list", "New booking form"],
        decisions=[Decision(title="Serverless", decision="Use Lambda", rationale="Low traffic")],
        deployment="One CDK stack in the sandbox account.",
        security="IAM least privilege.",
        estimated_monthly_cost="Under $5 at low traffic.",
    )


class FakeRunner:
    """Stands in for Claude: returns canned structured outputs and drives tools like an agent would."""

    def __init__(self, reviews: list[Review] | None = None):
        self.reviews = list(reviews or [Review(passed=True, summary="Looks good")])
        self.calls: list[tuple[str, str]] = []

    def structured(self, role, system_prompt, prompt, output):
        self.calls.append((role, "structured"))
        if output is Spec:
            return sample_spec()
        if output is Architecture:
            return sample_architecture()
        if output is Review:
            return self.reviews.pop(0) if len(self.reviews) > 1 else self.reviews[0]
        raise AssertionError(output)

    def with_tools(self, role, system_prompt, prompt, tools):
        self.calls.append((role, "tools"))
        by_name = {t.tool_name: t for t in tools}
        if "write_file" in by_name:
            by_name["write_file"](path=f"app/api/src/{role}.ts", content=f"// written by {role}\n")
        else:
            assert "app/package.json" in by_name["list_files"](prefix="app")
        return f"{role} finished"


@pytest.fixture
def fake_runner():
    return FakeRunner()


@pytest.fixture
def templates_dir():
    return str(TEMPLATES)


def blocking_review() -> Review:
    return Review(passed=False, summary="Broken",
                  findings=[Finding(severity="blocker", file="app/api/src/routes.ts", issue="Missing route",
                                    suggestion="Add POST /bookings")])
