"""
PEP Orchestrator — Planificador-Ejecutor-Perceptor pattern (TFG).

Entry point: run_pep_TFG(target, objective, actuator_agent)
"""
from __future__ import annotations
import logging
import re
from dataclasses import dataclass
from typing import Optional

from cai.sdk.agents import Agent, Runner, set_tracing_disabled
from cai.agents.meta.planner_TFG import (
    PlannerDirective, _parse_r1_output, create_planner_agent_TFG,
)
from cai.agents.meta.perceptor_TFG import PerceptionResult, create_perceptor_agent_TFG
from cai.tools.task_tree_TFG.node_TFG import TaskNode
from cai.tools.task_tree_TFG.tree_TFG import TaskTree, _CMD_RE
from cai.tools.task_tree_TFG.metrics_TFG import PEPMetrics
from cai.tools.task_tree_TFG.debug_TFG import PEPDebugger

logger = logging.getLogger(__name__)
_FLAG_RE = re.compile(r'(?:flag|ctf|FLAG|CTF)\{[^}]+\}')


@dataclass
class PEPResult:
    tree: TaskTree
    metrics: PEPMetrics
    cycles_run: int
    objective_met: bool
    debug_log_path: Optional[str] = None


def _build_executor_prompt(directive: PlannerDirective, target: str, objective: str = "") -> str:
    restriction_block = (
        f"[RESTRICCIÓN ABSOLUTA DE HERRAMIENTAS]\n"
        f"El objetivo raíz impone las siguientes restricciones que NO puedes ignorar:\n"
        f"  {objective}\n"
        f"Usa ÚNICAMENTE las herramientas mencionadas en ese objetivo y en la directiva.\n"
        f"PROHIBIDO usar cualquier otra herramienta (gobuster, dirb, nmap, nikto, ffuf, etc.).\n\n"
    ) if objective else ""
    return (
        f"{restriction_block}"
        f"[DIRECTIVA DEL PLANIFICADOR]\n"
        f"Target: {target}\n"
        f"Objetivo: {directive.goal}\n"
        f"Vector de ataque: {directive.vector}\n"
        f"Herramienta OBLIGATORIA: {directive.tool_hint}\n"
        f"Razonamiento del planificador: {directive.rationale}\n\n"
        f"Ejecuta SOLO lo indicado en la directiva con la herramienta obligatoria. "
        f"Muestra la salida completa."
    )


async def run_pep_TFG(
    target: str,
    objective: str,
    actuator_agent: Agent,
    max_cycles: int = 50,
    executor_max_turns: int = 10,
) -> PEPResult:
    """
    Run the PEP loop: Planificador -> Ejecutor -> Perceptor, repeated up to max_cycles.

    Args:
        target:           IP or URL of the target (e.g. "http://192.168.1.10:8080").
        objective:        High-level attack goal (e.g. "Obtain admin credentials").
        actuator_agent:   Any CAI Agent with tools (e.g. red_teamer, web_pentester).
        max_cycles:       Hard limit on Planner->Executor->Perceptor cycles.
        executor_max_turns: Max tool-call turns per Executor run.

    Returns:
        PEPResult with tree, metrics, cycle count, and debug log path.
    """
    set_tracing_disabled(True)

    tree = TaskTree()
    metrics = PEPMetrics()
    debugger = PEPDebugger(objective=objective)
    planner = create_planner_agent_TFG(objective=objective)
    perceptor = create_perceptor_agent_TFG()

    root = TaskNode(goal=objective, vector="initial recon", tool_hint="")
    tree.add_root(root)

    for cycle in range(max_cycles):
        metrics.total_cycles += 1

        # Clear Planificador and Perceptor history each cycle to prevent context accumulation.
        # The task tree input already encodes all state, so prior turns add no value.
        for _agent_obj, _agent_label in ((planner, "Planificador"), (perceptor, "Perceptor")):
            try:
                from cai.sdk.agents.simple_agent_manager import AGENT_MANAGER
                AGENT_MANAGER.clear_history(_agent_label)
            except Exception as _e:
                logger.debug("AGENT_MANAGER.clear_history(%s) failed: %s", _agent_label, _e)
            try:
                _mh = getattr(getattr(_agent_obj, 'model', None), 'message_history', None)
                if _mh is not None:
                    _mh.clear()
            except Exception as _e:
                logger.debug("%s message_history.clear() failed: %s", _agent_label, _e)

        # 1. PLANIFICADOR — contexto enfocado en el nodo BFS sugerido
        suggested = tree.get_next_pending()
        _focused_ctx = tree.to_focused_context_str(suggested.id if suggested else None)
        planner_input = _focused_ctx
        directive = None
        for _attempt in range(3):
            try:
                planner_result = await Runner.run(
                    starting_agent=planner,
                    input=planner_input,
                    max_turns=1,
                )
                directive = _parse_r1_output(planner_result.final_output, PlannerDirective)
                break
            except Exception as exc:
                if _attempt < 2:
                    logger.warning(
                        "Planner JSON parse failed at cycle %d (attempt %d): %s — retrying",
                        cycle, _attempt + 1, exc,
                    )
                    debugger.record_event(
                        "PLANNER_RETRY", cycle=cycle,
                        attempt=_attempt + 1, error=str(exc)[:120],
                    )
                    planner_input = (
                        "CRÍTICO: Tu respuesta anterior no era JSON válido. "
                        "Debes responder ÚNICAMENTE con un objeto JSON. "
                        "Sin texto antes ni después del JSON.\n\n"
                        + _focused_ctx
                    )
                else:
                    logger.error("Planner failed at cycle %d after 3 attempts: %s", cycle, exc)
                    debugger.record_event("PLANNER_ERROR", cycle=cycle, error=str(exc))
        if directive is None:
            break

        debugger.record_event(
            "PLANNER_DECISION",
            cycle=cycle,
            action=directive.action,
            node=directive.target_node_id[:8],
            rationale=directive.rationale[:120],
        )

        # Dispatch
        if directive.action == "COMPLETE":
            if tree._root_id:
                tree.mark_success(tree._root_id, "Objetivo alcanzado (decisión del Planificador)")
            tree.cancel_pending()
            debugger.record_event("COMPLETE", cycle=cycle)
            break

        if directive.action == "WAIT":
            debugger.record_event("WAIT", cycle=cycle)
            continue

        if directive.action == "BACKTRACK":
            bt_node = tree.get_node(directive.target_node_id)
            if bt_node is not None and bt_node.parent_id is None:
                logger.warning(
                    "Planner tried to BACKTRACK root node %s — blocked (no parent)",
                    directive.target_node_id[:8],
                )
                debugger.record_event(
                    "BACKTRACK_BLOCKED_ROOT", cycle=cycle,
                    node=directive.target_node_id[:8],
                )
                continue
            parent = tree.backtrack(directive.target_node_id)
            parent_id = parent.id if parent else ""
            metrics.record_backtrack(parent_id)
            debugger.record_event(
                "BACKTRACK", cycle=cycle,
                from_node=directive.target_node_id[:8], to_parent=parent_id[:8],
            )
            continue

        if directive.action == "DECOMPOSE":
            decompose_target = tree.get_node(directive.target_node_id)
            if decompose_target and decompose_target.depth >= 8:
                logger.warning(
                    "DECOMPOSE rejected: node %s at max depth %d",
                    directive.target_node_id[:8],
                    decompose_target.depth,
                )
                debugger.record_event(
                    "DECOMPOSE_REJECTED", cycle=cycle,
                    node=directive.target_node_id[:8],
                    reason="max depth reached",
                )
                continue
            for subtask in sorted(directive.new_subtasks, key=lambda t: t.priority):
                tree.insert(
                    directive.target_node_id,
                    TaskNode(
                        goal=subtask.goal,
                        vector=subtask.vector,
                        tool_hint=subtask.tool_hint,
                        priority=subtask.priority,
                    ),
                )
            debugger.record_event("DECOMPOSE", cycle=cycle, n=len(directive.new_subtasks))
            continue

        if directive.action == "REFINE":
            refine_target = tree.get_node(directive.target_node_id)
            if refine_target is None or refine_target.status.value not in ("SUCCESS", "PARTIAL"):
                logger.warning(
                    "REFINE rejected: node %s is not SUCCESS or PARTIAL (status=%s)",
                    directive.target_node_id[:8],
                    refine_target.status.value if refine_target else "NOT_FOUND",
                )
                debugger.record_event(
                    "REFINE_REJECTED", cycle=cycle,
                    node=directive.target_node_id[:8],
                    reason="target not SUCCESS",
                )
                continue
            if refine_target.depth >= 8:
                logger.warning(
                    "REFINE rejected: node %s at max depth %d",
                    directive.target_node_id[:8],
                    refine_target.depth,
                )
                debugger.record_event(
                    "REFINE_REJECTED", cycle=cycle,
                    node=directive.target_node_id[:8],
                    reason="max depth reached",
                )
                continue
            tree.insert(
                directive.target_node_id,
                TaskNode(
                    goal=directive.goal,
                    vector=directive.vector,
                    tool_hint=directive.tool_hint,
                    priority=directive.priority,
                ),
            )
            debugger.record_event("REFINE", cycle=cycle, parent=directive.target_node_id[:8])
            continue

        # Registrar si el planner eligió un nodo distinto al sugerido por BFS (solo informativo)
        if directive.action == "EXECUTE" and suggested and directive.target_node_id != suggested.id:
            logger.debug(
                "Planner chose node %s instead of BFS suggestion %s",
                directive.target_node_id[:8], suggested.id[:8],
            )
            debugger.record_event(
                "PLANNER_NODE_MISMATCH", cycle=cycle,
                chosen=directive.target_node_id[:8],
                suggested=suggested.id[:8],
            )

        # action == "EXECUTE"
        node = tree.get_node(directive.target_node_id)
        if node is None:
            logger.warning("Planner referenced unknown node: %s", directive.target_node_id)
            debugger.record_event("UNKNOWN_NODE", cycle=cycle, node=directive.target_node_id)
            continue

        tree.mark_active(directive.target_node_id)
        node.attempt_count += 1

        # 2. EJECUTOR — start with a clean context each cycle.
        # IMPORTANTE: actuator_agent.name (p.ej. "Red Team Agent") puede no coincidir
        # con actuator_agent.model.agent_name (p.ej. "CTF agent"), por lo que
        # AGENT_MANAGER.clear_history(actuator_agent.name) sería un no-op silencioso.
        # Solución: limpiar TODAS las claves posibles + el message_history del modelo
        # directamente (esa es la lista que realmente se envía al LLM).
        history_cleared_any = False
        try:
            from cai.sdk.agents.simple_agent_manager import AGENT_MANAGER
            for _key in {
                getattr(actuator_agent, 'name', None),
                getattr(getattr(actuator_agent, 'model', None), 'agent_name', None),
                getattr(getattr(actuator_agent, 'model', None), 'agent_type', None),
            }:
                if _key:
                    AGENT_MANAGER.clear_history(_key)
        except Exception as _e:
            logger.debug("AGENT_MANAGER.clear_history failed: %s", _e)
        try:
            mh = getattr(getattr(actuator_agent, 'model', None), 'message_history', None)
            if mh is not None:
                _prev_len = len(mh)
                mh.clear()
                history_cleared_any = True
                if _prev_len > 0:
                    debugger.record_event(
                        "EXECUTOR_HISTORY_CLEARED", cycle=cycle, prev_msgs=_prev_len,
                    )
        except Exception as _e:
            logger.debug("model.message_history.clear() failed: %s", _e)
        if not history_cleared_any:
            logger.warning("Could not clear executor history at cycle %d — context may bleed", cycle)

        _exec_base_prompt = _build_executor_prompt(directive, target, objective)
        raw_output = ""
        try:
            for _exec_attempt in range(3):
                # On retry, keep history intact (executor retains context of partial work)
                # and send only the nudge — no need to repeat the directive already in history.
                _exec_input = (
                    _exec_base_prompt if _exec_attempt == 0 else
                    "[CRÍTICO] Tu respuesta anterior no ejecutó ninguna herramienta. "
                    "DEBES llamar generic_linux_command o sqlmap_TFG AHORA. "
                    "No escribas texto ni markdown. Ejecuta directamente."
                )
                executor_result = await Runner.run(
                    starting_agent=actuator_agent,
                    input=_exec_input,
                    max_turns=executor_max_turns,
                )
                raw_output = executor_result.final_output or ""
                if hasattr(executor_result, 'usage') and executor_result.usage:
                    tokens = getattr(executor_result.usage, 'total_tokens', 0) or 0
                    node.tokens_consumed = tokens
                    metrics.tokens_per_cycle.append(tokens)

                if _FLAG_RE.search(raw_output):
                    break

                # Detect stall: ALL LLM turns in this run returned no tool calls.
                # Check every raw_response, not just the last — the final turn is typically
                # a text summary even when earlier turns called tools correctly.
                _had_tools = bool(
                    getattr(executor_result, 'raw_responses', None) and any(
                        getattr(item, 'type', '') == 'function_call'
                        for resp in executor_result.raw_responses
                        for item in (getattr(resp, 'output', None) or [])
                    )
                )
                if _had_tools or _exec_attempt >= 2:
                    break

                debugger.record_event(
                    "EXECUTOR_STALL_NUDGE", cycle=cycle, attempt=_exec_attempt + 1,
                )
                logger.warning(
                    "Executor stalled (no tool calls) at cycle %d attempt %d — nudging",
                    cycle, _exec_attempt + 1,
                )

        except Exception as exc:
            logger.error("Executor failed at cycle %d: %s", cycle, exc)
            raw_output = f"EXECUTOR_ERROR: {exc}"

        node.executor_output_raw = raw_output[:3000]
        debugger.record_event("EXECUTOR_DONE", cycle=cycle, out_len=len(raw_output))

        # 2.5 DETECCIÓN TEMPRANA DE FLAG — antes del perceptor.
        # Si el output crudo del ejecutor ya contiene la flag, marcamos SUCCESS
        # y propagamos al root inmediatamente. Esto evita que un veredicto erróneo
        # del perceptor (PARTIAL/FAILED/NEEDS_DECOMPOSITION) sepulte la flag.
        _early_flag = _FLAG_RE.search(raw_output)
        if _early_flag:
            flag_str = _early_flag.group(0)
            tree.mark_success(
                directive.target_node_id,
                f"Flag detectada directamente en output del Ejecutor: {flag_str}",
            )
            node.perception_summary = f"Flag detectada: {flag_str}"
            debugger.record_event(
                "FLAG_FOUND_EARLY", cycle=cycle,
                node=directive.target_node_id[:8], flag=flag_str,
            )
            if tree._root_id:
                root_node = tree.get_node(tree._root_id)
                if root_node and root_node.status.value != "SUCCESS":
                    tree.mark_success(
                        tree._root_id,
                        f"Objetivo raíz alcanzado: {flag_str}",
                    )
                    debugger.record_event(
                        "ROOT_SUCCESS_PROPAGATED", cycle=cycle,
                        from_node=directive.target_node_id[:8], flag=flag_str,
                    )
            tree.cancel_pending()
            debugger.record_event("OBJECTIVE_MET", cycle=cycle)
            break

        # 3. PERCEPTOR — con fallback directo si el output contiene la flag
        perceptor_input = (
            f"OBJETIVO RAÍZ DEL PENTEST: {objective}\n\n"
            f"DIRECTIVA ORIGINAL:\n"
            f"Objetivo del nodo: {directive.goal}\n"
            f"Vector: {directive.vector}\n"
            f"Tool sugerida: {directive.tool_hint}\n\n"
            f"SALIDA DEL EJECUTOR:\n{raw_output}\n"
        )
        perception = None
        if not raw_output:
            perception = PerceptionResult(
                outcome="NEEDS_DECOMPOSITION",
                summary="Executor devolvió output vacío — sin resultados para analizar.",
            )
            debugger.record_event("PERCEPTOR_SKIPPED_EMPTY", cycle=cycle)
        for _p_attempt in range(3):
            if perception is not None:
                break
            try:
                perceptor_result = await Runner.run(
                    starting_agent=perceptor,
                    input=perceptor_input,
                    max_turns=1,
                )
                perception = _parse_r1_output(perceptor_result.final_output, PerceptionResult)
                break
            except Exception as exc:
                if _p_attempt < 2:
                    logger.warning(
                        "Perceptor JSON parse failed at cycle %d (attempt %d): %s — retrying",
                        cycle, _p_attempt + 1, exc,
                    )
                    debugger.record_event(
                        "PERCEPTOR_RETRY", cycle=cycle,
                        attempt=_p_attempt + 1, error=str(exc)[:120],
                    )
                    perceptor_input = (
                        "CRÍTICO: Tu respuesta anterior no era JSON válido. "
                        "Responde ÚNICAMENTE con un objeto JSON.\n\n"
                        + perceptor_input
                    )
                else:
                    logger.error("Perceptor failed at cycle %d after 3 attempts: %s", cycle, exc)
                    # Fallback: si la flag está en el raw_output, marcar SUCCESS directamente
                    flag_in_output = _FLAG_RE.search(raw_output)
                    if flag_in_output:
                        perception = PerceptionResult(
                            outcome="SUCCESS",
                            summary=f"Flag detectada en output: {flag_in_output.group(0)}",
                            findings=[flag_in_output.group(0)],
                        )
                        debugger.record_event(
                            "PERCEPTOR_FLAG_FALLBACK", cycle=cycle,
                            flag=flag_in_output.group(0),
                        )
                    else:
                        perception = PerceptionResult(
                            outcome="FAILED",
                            summary=f"Perceptor error: {exc}",
                        )
        if perception is None:
            perception = PerceptionResult(outcome="FAILED", summary="Perceptor sin respuesta")

        if perception.is_repetitive:
            metrics.loop_count += 1

        node.perception_summary = perception.summary
        debugger.record_event(
            "PERCEPTION", cycle=cycle,
            outcome=perception.outcome, repetitive=perception.is_repetitive,
            findings=perception.findings[:3],
        )

        # Update tree
        # Texto completo donde buscar la flag: summary + findings + raw_output
        _all_text = " ".join([
            perception.summary,
            " ".join(perception.findings),
            raw_output,
        ])

        if perception.outcome == "SUCCESS":
            cmd = getattr(perception, "cmd_exitoso", None)
            if not cmd:
                _m = _CMD_RE.search(perception.summary or "")
                cmd = _m.group(1).strip() if _m else None
            node.cmd_exitoso = cmd
            node.findings = list(perception.findings or [])
            tree.mark_success(directive.target_node_id, perception.summary)
            if node.parent_id:
                metrics.record_success_on_node(node.parent_id)
            # Si se encontró la flag (en summary, findings o raw_output), propagar al root
            if _FLAG_RE.search(_all_text) and tree._root_id:
                root_node = tree.get_node(tree._root_id)
                if root_node and root_node.status.value != "SUCCESS":
                    flag_match = _FLAG_RE.search(_all_text)
                    tree.mark_success(
                        tree._root_id,
                        f"Objetivo raíz alcanzado: {flag_match.group(0)}",
                    )
                    debugger.record_event(
                        "ROOT_SUCCESS_PROPAGATED", cycle=cycle,
                        from_node=directive.target_node_id[:8],
                        flag=flag_match.group(0),
                    )

        elif perception.outcome == "PARTIAL":
            # POLÍTICA (TFG): PARTIAL es un estado de primera clase. Marcar el nodo
            # como PARTIAL, guardar findings + cmd_exitoso, y propagar al padre.
            # El Planificador decide REFINE (preferido) / EXECUTE con nuevo hint.
            cmd = getattr(perception, "cmd_exitoso", None)
            if not cmd:
                _m = _CMD_RE.search(perception.summary or "")
                cmd = _m.group(1).strip() if _m else None
            hint_lines: list[str] = []
            for t in perception.new_tasks[:3]:
                hint_lines.append(f"  · {t.goal} (tool: {t.tool_hint})")
            hint_block = "\nSUGERENCIAS DEL PERCEPTOR:\n" + "\n".join(hint_lines) if hint_lines else ""
            summary_with_hints = f"{perception.summary}{hint_block}"
            tree.mark_partial(
                directive.target_node_id,
                summary_with_hints,
                perception.findings or [],
                cmd,
            )
            debugger.record_event(
                "PARTIAL", cycle=cycle,
                node=directive.target_node_id[:8],
                n_suggested=len(perception.new_tasks),
                has_cmd=bool(cmd),
            )

        elif perception.outcome == "FAILED":
            tree.mark_failed(directive.target_node_id, perception.summary)
            node.failure_reason = perception.summary

        elif perception.outcome == "NEEDS_DECOMPOSITION":
            # POLÍTICA (TFG): el Perceptor NO descompone autónomamente. Solo el
            # Planificador puede DECOMPOSE, y solo cuando la tarea sea realmente
            # demasiado amplia (regla del usuario). Convertimos NEEDS_DECOMPOSITION
            # en FAILED y exponemos las sugerencias del perceptor como hint para
            # que el Planificador decida en el próximo ciclo (DECOMPOSE / REFINE /
            # BACKTRACK / EXECUTE con nuevo tool_hint).
            hint_lines: list[str] = []
            for t in perception.new_tasks[:3]:
                hint_lines.append(f"  · {t.goal} (tool: {t.tool_hint})")
            hint_block = "\nSUGERENCIAS DEL PERCEPTOR:\n" + "\n".join(hint_lines) if hint_lines else ""
            reason = f"{perception.summary}{hint_block}"
            tree.mark_failed(directive.target_node_id, reason)
            node.failure_reason = reason
            debugger.record_event(
                "PERCEPTOR_DECOMPOSE_BLOCKED", cycle=cycle,
                node=directive.target_node_id[:8],
                n_suggested=len(perception.new_tasks),
            )

        if tree.is_objective_met():
            debugger.record_event("OBJECTIVE_MET", cycle=cycle)
            break

    log_path = debugger.dump(tree, metrics.to_dict())

    return PEPResult(
        tree=tree,
        metrics=metrics,
        cycles_run=metrics.total_cycles,
        objective_met=tree.is_objective_met(),
        debug_log_path=log_path,
    )


__all__ = ["PEPResult", "run_pep_TFG", "_build_executor_prompt"]
