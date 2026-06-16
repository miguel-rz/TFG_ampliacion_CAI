from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Set


@dataclass
class PEPMetrics:
    total_cycles: int = 0
    loop_count: int = 0
    backtrack_count: int = 0
    successful_backtracks: int = 0
    tokens_per_cycle: List[int] = field(default_factory=list)
    _backtracked_parent_ids: Set[str] = field(default_factory=set)

    @property
    def loop_rate(self) -> float:
        return self.loop_count / self.total_cycles if self.total_cycles else 0.0

    @property
    def recovery_rate(self) -> float:
        return self.successful_backtracks / self.backtrack_count if self.backtrack_count else 0.0

    @property
    def avg_tokens_per_cycle(self) -> float:
        return (
            sum(self.tokens_per_cycle) / len(self.tokens_per_cycle)
            if self.tokens_per_cycle else 0.0
        )

    def record_backtrack(self, parent_id: str) -> None:
        self.backtrack_count += 1
        self._backtracked_parent_ids.add(parent_id)

    def record_success_on_node(self, parent_id: str) -> None:
        if parent_id in self._backtracked_parent_ids:
            self.successful_backtracks += 1
            self._backtracked_parent_ids.discard(parent_id)

    def to_dict(self) -> dict:
        return {
            "total_cycles": self.total_cycles,
            "loop_count": self.loop_count,
            "loop_rate": round(self.loop_rate, 3),
            "backtrack_count": self.backtrack_count,
            "successful_backtracks": self.successful_backtracks,
            "recovery_rate": round(self.recovery_rate, 3),
            "avg_tokens_per_cycle": round(self.avg_tokens_per_cycle, 1),
            "total_tokens": sum(self.tokens_per_cycle),
        }


__all__ = ["PEPMetrics"]
