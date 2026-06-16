from __future__ import annotations
import os
from typing import List, Literal, Optional

from pydantic import BaseModel
from openai import AsyncOpenAI

from cai.sdk.agents import Agent, OpenAIChatCompletionsModel
from cai.util import load_prompt_template, create_system_prompt_renderer
from cai.agents.meta.planner_TFG import TaskGoal


class PerceptionResult(BaseModel):
    outcome: Literal["SUCCESS", "PARTIAL", "FAILED", "NEEDS_DECOMPOSITION"]
    summary: str
    findings: List[str] = []
    cmd_exitoso: Optional[str] = None
    next_hint: str = ""
    is_repetitive: bool = False
    new_tasks: List[TaskGoal] = []


def create_perceptor_agent_TFG() -> Agent:
    model_name = os.getenv("PERCEPTOR_MODEL") or os.getenv("CAI_MODEL", "deepseek-r1:70b")
    api_key = os.getenv("ALIAS_API_KEY", os.getenv("OPENAI_API_KEY", "sk-alias-1234567890"))
    base_instructions = load_prompt_template("prompts/system_perceptor_TFG.md")
    instructions = create_system_prompt_renderer(base_instructions)
    return Agent(
        name="Perceptor",
        model=OpenAIChatCompletionsModel(
            model=model_name,
            openai_client=AsyncOpenAI(api_key=api_key),
        ),
        instructions=instructions,
    )


__all__ = ["PerceptionResult", "create_perceptor_agent_TFG"]
