from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional
import uuid


class TaskStatus(Enum):
    PENDING  = "PENDING"
    ACTIVE   = "ACTIVE"
    SUCCESS  = "SUCCESS"
    PARTIAL  = "PARTIAL"
    FAILED   = "FAILED"
    BLOCKED  = "BLOCKED"
    CANCELLED = "CANCELLED"


@dataclass
class TaskGoal:
    goal: str
    vector: str
    tool_hint: str
    priority: int = 1


@dataclass
class TaskNode:
    goal: str
    vector: str
    tool_hint: str
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    status: TaskStatus = TaskStatus.PENDING
    parent_id: Optional[str] = None
    children: List[str] = field(default_factory=list)
    depth: int = 0
    priority: int = 1
    attempt_count: int = 0
    perception_summary: str = ""
    executor_output_raw: str = ""
    failure_reason: Optional[str] = None
    tokens_consumed: int = 0
    cmd_exitoso: Optional[str] = None
    findings: List[str] = field(default_factory=list)
    accumulated_findings: List[str] = field(default_factory=list)
    accumulated_cmds: List[str] = field(default_factory=list)


__all__ = ["TaskStatus", "TaskGoal", "TaskNode"]
