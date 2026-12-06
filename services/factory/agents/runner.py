"""How stages talk to models. StrandsRunner calls Claude on Bedrock; tests pass a fake."""

from __future__ import annotations

from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

from ..config import model_for

T = TypeVar("T", bound=BaseModel)


class AgentRunner(Protocol):
    def structured(self, role: str, system_prompt: str, prompt: str, output: type[T]) -> T: ...

    def with_tools(self, role: str, system_prompt: str, prompt: str, tools: list[Any]) -> str: ...


class StrandsRunner:
    """Runs each role as a Strands agent on Amazon Bedrock."""

    def __init__(self, region: str | None = None, trace_attributes: dict[str, str] | None = None):
        self.region = region
        self.trace_attributes = trace_attributes or {}

    def _agent(self, role: str, system_prompt: str, tools: list[Any] | None = None):
        from strands import Agent
        from strands.models import BedrockModel

        model = BedrockModel(model_id=model_for(role), region_name=self.region)
        return Agent(
            model=model,
            system_prompt=system_prompt,
            tools=tools or [],
            callback_handler=None,
            name=role,
            trace_attributes={"asf.role": role, **self.trace_attributes},
        )

    def structured(self, role: str, system_prompt: str, prompt: str, output: type[T]) -> T:
        result = self._agent(role, system_prompt)(prompt, structured_output_model=output)
        value = result.structured_output
        if not isinstance(value, output):
            raise RuntimeError(f"{role} agent returned no {output.__name__}")
        return value

    def with_tools(self, role: str, system_prompt: str, prompt: str, tools: list[Any]) -> str:
        return str(self._agent(role, system_prompt, tools)(prompt))
