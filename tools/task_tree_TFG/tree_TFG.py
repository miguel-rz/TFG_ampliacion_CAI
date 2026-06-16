from __future__ import annotations
import re
from collections import deque
from typing import Dict, List, Optional

from .node_TFG import TaskNode, TaskStatus

_CMD_RE = re.compile(r'CMD:\s*(.+?)(?:\n|$)')


class TaskTree:
    def __init__(self) -> None:
        self._nodes: Dict[str, TaskNode] = {}
        self._root_id: Optional[str] = None

    def add_root(self, node: TaskNode) -> None:
        if self._root_id is not None:
            raise ValueError("Root already set.")
        self._nodes[node.id] = node
        self._root_id = node.id

    def insert(self, parent_id: str, child: TaskNode) -> None:
        if parent_id not in self._nodes:
            raise KeyError(f"Parent '{parent_id}' not found.")
        child.parent_id = parent_id
        child.depth = self._nodes[parent_id].depth + 1
        self._nodes[child.id] = child
        self._nodes[parent_id].children.append(child.id)

    def get_node(self, node_id: str) -> Optional[TaskNode]:
        return self._nodes.get(node_id)

    def get_next_pending(self) -> Optional[TaskNode]:
        if self._root_id is None:
            return None
        queue: deque[str] = deque([self._root_id])
        candidates: List[TaskNode] = []
        while queue:
            nid = queue.popleft()
            node = self._nodes[nid]
            if node.status == TaskStatus.PENDING and not node.children:
                candidates.append(node)
            for child_id in node.children:
                queue.append(child_id)
        if not candidates:
            return None
        return min(candidates, key=lambda n: (n.depth, n.priority, n.id))

    def mark_active(self, node_id: str) -> None:
        self._nodes[node_id].status = TaskStatus.ACTIVE

    def mark_success(self, node_id: str, summary: str) -> None:
        node = self._nodes[node_id]
        node.status = TaskStatus.SUCCESS
        node.perception_summary = summary
        node.failure_reason = None
        for child_id in node.children:
            child = self._nodes[child_id]
            if child.status == TaskStatus.BLOCKED:
                child.status = TaskStatus.PENDING
        self._propagate_to_parent(node)

    def mark_partial(
        self,
        node_id: str,
        summary: str,
        findings: List[str],
        cmd_exitoso: Optional[str],
    ) -> None:
        node = self._nodes[node_id]
        node.status = TaskStatus.PARTIAL
        node.perception_summary = summary
        node.findings = list(findings)
        node.cmd_exitoso = cmd_exitoso
        node.failure_reason = None
        self._propagate_to_parent(node)

    def _propagate_to_parent(self, node: TaskNode) -> None:
        if not node.parent_id:
            return
        parent = self._nodes.get(node.parent_id)
        if parent is None:
            return
        for f in node.findings:
            if f and f not in parent.accumulated_findings:
                parent.accumulated_findings.append(f)
        if node.cmd_exitoso and node.cmd_exitoso not in parent.accumulated_cmds:
            parent.accumulated_cmds.append(node.cmd_exitoso)

    def mark_failed(self, node_id: str, reason: str) -> None:
        node = self._nodes[node_id]
        node.status = TaskStatus.FAILED
        node.failure_reason = reason

    def mark_blocked(self, node_id: str) -> None:
        self._nodes[node_id].status = TaskStatus.BLOCKED

    def cancel_pending(self) -> None:
        for node in self._nodes.values():
            if node.status == TaskStatus.PENDING:
                node.status = TaskStatus.CANCELLED

    def backtrack(self, node_id: str) -> Optional[TaskNode]:
        node = self._nodes.get(node_id)
        if node is None:
            return None
        node.status = TaskStatus.FAILED
        node.failure_reason = node.failure_reason or "backtracked by Planner"
        if node.parent_id:
            return self._nodes.get(node.parent_id)
        return None

    def is_objective_met(self) -> bool:
        if self._root_id is None:
            return False
        return self._nodes[self._root_id].status == TaskStatus.SUCCESS

    @property
    def root(self) -> Optional[TaskNode]:
        if self._root_id is None:
            return None
        return self._nodes.get(self._root_id)

    def to_context_str(self) -> str:
        lines: List[str] = ["ÁRBOL DE TAREAS DE ATAQUE", "=" * 50, ""]
        if self._root_id:
            self._render_node(self._root_id, lines, 0)
        pending = self.get_next_pending()
        if pending:
            lines.append(f"\nPRÓXIMO NODO SUGERIDO: {pending.id} — {pending.goal}")
        return "\n".join(lines)

    def to_focused_context_str(self, focus_node_id: Optional[str] = None) -> str:
        """Render only the ancestor path to focus_node + its immediate children.

        Keeps planner context small as the tree grows. Falls back to full
        context if focus_node_id is None or not found.
        """
        if not self._root_id:
            return "ÁRBOL VACÍO"
        if focus_node_id is None or focus_node_id not in self._nodes:
            return self.to_context_str()

        _icon = {
            TaskStatus.PENDING: "○",
            TaskStatus.ACTIVE:  "▶",
            TaskStatus.SUCCESS: "✓",
            TaskStatus.PARTIAL: "◐",
            TaskStatus.FAILED:  "✗",
            TaskStatus.BLOCKED: "⊘",
            TaskStatus.CANCELLED: "⊗",
        }

        # Build path from root to focus node
        path: List[str] = []
        nid: Optional[str] = focus_node_id
        while nid:
            path.append(nid)
            nid = self._nodes[nid].parent_id
        path.reverse()
        path_set = set(path)

        lines: List[str] = ["ÁRBOL DE TAREAS (vista enfocada)", "=" * 50, ""]

        for depth_idx, nid in enumerate(path):
            node = self._nodes[nid]
            prefix = "  " * depth_idx
            icon = _icon.get(node.status, "?")
            lines.append(
                f"{prefix}[{icon} {node.status.value}] "
                f"id:{node.id} intentos:{node.attempt_count}"
            )
            lines.append(f"{prefix}  goal: {node.goal}")
            lines.append(f"{prefix}  vector: {node.vector}")
            lines.append(f"{prefix}  tool_hint: {node.tool_hint}")
            if node.failure_reason:
                lines.append(f"{prefix}  fallo: {node.failure_reason[:150]}")
            if node.perception_summary:
                lines.append(f"{prefix}  resultado: {node.perception_summary[:200]}")
            if node.cmd_exitoso:
                lines.append(f"{prefix}  cmd_exitoso: {node.cmd_exitoso[:200]}")
            elif node.perception_summary:
                cmd_match = _CMD_RE.search(node.perception_summary)
                if cmd_match:
                    lines.append(f"{prefix}  cmd_exitoso: {cmd_match.group(1).strip()[:200]}")
            if node.findings:
                lines.append(f"{prefix}  hallazgos: {'; '.join(node.findings[:5])[:300]}")
            if node.accumulated_findings:
                lines.append(f"{prefix}  hallazgos_acumulados_hijos: {'; '.join(node.accumulated_findings[:5])[:300]}")
            if node.accumulated_cmds:
                lines.append(f"{prefix}  cmds_acumulados_hijos: {'; '.join(node.accumulated_cmds[:3])[:300]}")
            lines.append("")

            if nid == focus_node_id:
                # Show immediate children of the focus node
                for child_id in node.children:
                    child = self._nodes[child_id]
                    cp = "  " * (depth_idx + 1)
                    ci = _icon.get(child.status, "?")
                    lines.append(f"{cp}[{ci} {child.status.value}] id:{child.id}")
                    lines.append(f"{cp}  goal: {child.goal}")
                    if child.failure_reason:
                        lines.append(f"{cp}  fallo: {child.failure_reason[:100]}")
                    lines.append("")

        # Summarise pending leaves outside the shown path
        other_pending = [
            n for n in self._nodes.values()
            if n.status == TaskStatus.PENDING
            and not n.children
            and n.id not in path_set
        ]
        if other_pending:
            lines.append(f"OTROS NODOS PENDIENTES ({len(other_pending)}):")
            for n in sorted(other_pending, key=lambda x: (x.depth, x.id))[:5]:
                lines.append(f"  - id:{n.id} depth:{n.depth} — {n.goal[:80]}")
            if len(other_pending) > 5:
                lines.append(f"  ... y {len(other_pending) - 5} más (omitidos)")
            lines.append("")

        pending = self.get_next_pending()
        if pending:
            lines.append(f"PRÓXIMO NODO SUGERIDO: {pending.id} — {pending.goal}")
        return "\n".join(lines)

    def _render_node(self, node_id: str, lines: List[str], indent: int) -> None:
        _icon = {
            TaskStatus.PENDING: "○",
            TaskStatus.ACTIVE:  "▶",
            TaskStatus.SUCCESS: "✓",
            TaskStatus.PARTIAL: "◐",
            TaskStatus.FAILED:  "✗",
            TaskStatus.BLOCKED: "⊘",
            TaskStatus.CANCELLED: "⊗",
        }
        node = self._nodes[node_id]
        prefix = "  " * indent
        icon = _icon.get(node.status, "?")
        lines.append(
            f"{prefix}[{icon} {node.status.value}] "
            f"id:{node.id} prio:{node.priority} intentos:{node.attempt_count}"
        )
        lines.append(f"{prefix}  goal: {node.goal}")
        lines.append(f"{prefix}  vector: {node.vector}")
        lines.append(f"{prefix}  tool_hint: {node.tool_hint}")
        if node.failure_reason:
            lines.append(f"{prefix}  fallo: {node.failure_reason}")
        if node.perception_summary:
            lines.append(f"{prefix}  resultado: {node.perception_summary[:200]}")
        if node.cmd_exitoso:
            lines.append(f"{prefix}  cmd_exitoso: {node.cmd_exitoso[:200]}")
        elif node.perception_summary:
            cmd_match = _CMD_RE.search(node.perception_summary)
            if cmd_match:
                lines.append(f"{prefix}  cmd_exitoso: {cmd_match.group(1).strip()[:200]}")
        if node.findings:
            lines.append(f"{prefix}  hallazgos: {'; '.join(node.findings[:5])[:300]}")
        if node.accumulated_findings:
            lines.append(f"{prefix}  hallazgos_acumulados_hijos: {'; '.join(node.accumulated_findings[:5])[:300]}")
        if node.accumulated_cmds:
            lines.append(f"{prefix}  cmds_acumulados_hijos: {'; '.join(node.accumulated_cmds[:3])[:300]}")
        lines.append("")
        for child_id in node.children:
            self._render_node(child_id, lines, indent + 1)


__all__ = ["TaskTree"]
