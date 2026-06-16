from __future__ import annotations
import os
import re
from typing import List, Literal

from pydantic import BaseModel
from openai import AsyncOpenAI

from cai.sdk.agents import Agent, OpenAIChatCompletionsModel
from cai.util import load_prompt_template, create_system_prompt_renderer


class TaskGoal(BaseModel):
    goal: str
    vector: str
    tool_hint: str
    priority: int = 1


class PlannerDirective(BaseModel):
    action: Literal["EXECUTE", "DECOMPOSE", "BACKTRACK", "COMPLETE", "WAIT", "REFINE"]
    target_node_id: str
    goal: str
    vector: str
    tool_hint: str
    priority: int = 1
    rationale: str
    new_subtasks: List[TaskGoal] = []


def _extract_json_objects(text: str):
    """Yield (start, json_str) for every top-level JSON object in text."""
    pos = 0
    while True:
        start = text.find('{', pos)
        if start == -1:
            return
        depth = 0
        in_string = False
        escape_next = False
        for i, ch in enumerate(text[start:], start):
            if escape_next:
                escape_next = False
                continue
            if ch == '\\' and in_string:
                escape_next = True
                continue
            if ch == '"':
                in_string = not in_string
                continue
            if in_string:
                continue
            if ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    yield start, text[start:i + 1]
                    pos = i + 1
                    break
        else:
            break


def _parse_r1_output(raw: str, model_cls: type[BaseModel]) -> BaseModel:
    clean = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
    clean = re.sub(r"^```(?:json)?\s*", "", clean)
    clean = re.sub(r"\s*```\s*$", "", clean)
    first_brace = clean.find('{')
    if first_brace > 0:
        clean = clean[first_brace:]
    last_exc: Exception = ValueError(f"No JSON object found in model output: {clean[:300]}")
    for _, json_str in _extract_json_objects(clean):
        try:
            return model_cls.model_validate_json(json_str)
        except Exception as exc:
            last_exc = exc
    raise last_exc


def create_planner_agent_TFG(objective: str = "") -> Agent:
    model_name = os.getenv("PLANNER_MODEL") or os.getenv("CAI_MODEL", "deepseek-r1:70b")
    api_key = os.getenv("ALIAS_API_KEY", os.getenv("OPENAI_API_KEY", "sk-alias-1234567890"))
    base_instructions = load_prompt_template("prompts/system_planner_TFG.md")
    instructions = create_system_prompt_renderer(base_instructions)
    return Agent(
        name="Planificador",
        model=OpenAIChatCompletionsModel(
            model=model_name,
            openai_client=AsyncOpenAI(api_key=api_key),
        ),
        instructions=instructions,
    )


__all__ = ["TaskGoal", "PlannerDirective", "_parse_r1_output", "create_planner_agent_TFG"]
