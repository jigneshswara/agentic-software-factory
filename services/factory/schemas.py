"""Structured outputs the planning agents return. Rendered to Markdown for people to read."""

from __future__ import annotations

from pydantic import BaseModel, Field


class UserStory(BaseModel):
    id: str = Field(description="Short id such as US-1")
    as_a: str
    i_want: str
    so_that: str
    acceptance_criteria: list[str]


class EntityField(BaseModel):
    name: str
    type: str = Field(description="string, number, boolean, date or a reference to another entity")
    required: bool = True


class Entity(BaseModel):
    name: str = Field(description="Singular PascalCase name such as Booking")
    fields: list[EntityField]


class Spec(BaseModel):
    title: str
    summary: str = Field(description="Two or three sentences on what the app does and for whom")
    user_stories: list[UserStory]
    entities: list[Entity]
    non_functional: list[str] = Field(default_factory=list)
    out_of_scope: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(
        default_factory=list, description="Questions for the user; assumptions made are stated in the spec"
    )


class Component(BaseModel):
    name: str
    aws_service: str
    responsibility: str


class ApiRoute(BaseModel):
    method: str
    path: str
    description: str


class Decision(BaseModel):
    title: str
    decision: str
    rationale: str


class Architecture(BaseModel):
    overview: str
    components: list[Component]
    api: list[ApiRoute]
    data_model: str = Field(description="How entities map to DynamoDB keys and indexes")
    ui_screens: list[str]
    decisions: list[Decision]
    deployment: str = Field(description="Stacks, accounts, regions and how the app is deployed")
    security: str
    estimated_monthly_cost: str = Field(description="Rough monthly AWS cost at low traffic, with assumptions")


class Finding(BaseModel):
    severity: str = Field(description="blocker, major or minor")
    file: str
    issue: str
    suggestion: str


class Review(BaseModel):
    passed: bool = Field(description="True when there are no blocker or major findings")
    summary: str
    findings: list[Finding] = Field(default_factory=list)

    def blocking(self) -> list[Finding]:
        return [f for f in self.findings if f.severity.lower() in ("blocker", "major")]
