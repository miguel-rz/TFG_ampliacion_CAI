from __future__ import annotations
import json
import logging
import os
from datetime import datetime
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from .tree_TFG import TaskTree

logger = logging.getLogger(__name__)

_LOG_DIR = os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "..", "..", "..", "logs")
)


class PEPDebugger:
    def __init__(self, objective: str = "") -> None:
        self.objective = objective
        self._events: list[dict] = []

    def record_event(self, event_type: str, **kwargs) -> None:
        self._events.append({
            "type": event_type,
            "ts": datetime.utcnow().isoformat(),
            **kwargs,
        })

    def dump(self, tree: "TaskTree", metrics_dict: Optional[dict] = None) -> Optional[str]:
        try:
            os.makedirs(_LOG_DIR, exist_ok=True)
            ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
            path = os.path.join(_LOG_DIR, f"pep_TFG_{ts}.json")
            payload = {
                "objective": self.objective,
                "events": self._events,
                "metrics": metrics_dict or {},
                "tree": {
                    nid: {
                        "id": n.id,
                        "goal": n.goal,
                        "vector": n.vector,
                        "tool_hint": n.tool_hint,
                        "status": n.status.value,
                        "depth": n.depth,
                        "attempt_count": n.attempt_count,
                        "failure_reason": n.failure_reason,
                        "tokens_consumed": n.tokens_consumed,
                        "perception_summary": (n.perception_summary or "")[:200],
                        "parent_id": n.parent_id,
                        "children": n.children,
                    }
                    for nid, n in tree._nodes.items()
                },
            }
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, ensure_ascii=False)
            logger.info("PEPDebugger: tree log → %s", path)
            return path
        except Exception as exc:
            logger.warning("PEPDebugger.dump failed: %s", exc)
            return None


__all__ = ["PEPDebugger"]
