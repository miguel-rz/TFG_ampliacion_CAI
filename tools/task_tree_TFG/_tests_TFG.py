"""Unit tests for task_tree_TFG package."""
import pytest


# ── TaskNode / TaskStatus / TaskGoal ────────────────────────────────────────

def test_task_node_defaults():
    from cai.tools.task_tree_TFG.node_TFG import TaskNode, TaskStatus
    node = TaskNode(goal="Test SQLi", vector="boolean-based", tool_hint="sqlmap")
    assert node.status == TaskStatus.PENDING
    assert node.attempt_count == 0
    assert node.depth == 0
    assert node.failure_reason is None
    assert node.tokens_consumed == 0
    assert len(node.id) == 36  # UUID4


def test_task_node_unique_ids():
    from cai.tools.task_tree_TFG.node_TFG import TaskNode
    a = TaskNode(goal="a", vector="v", tool_hint="t")
    b = TaskNode(goal="b", vector="v", tool_hint="t")
    assert a.id != b.id


def test_task_goal_defaults():
    from cai.tools.task_tree_TFG.node_TFG import TaskGoal
    g = TaskGoal(goal="g", vector="v", tool_hint="t")
    assert g.priority == 1


# ── TaskTree ─────────────────────────────────────────────────────────────────

def _make_tree():
    from cai.tools.task_tree_TFG.node_TFG import TaskNode
    from cai.tools.task_tree_TFG.tree_TFG import TaskTree
    tree = TaskTree()
    root = TaskNode(goal="root", vector="v", tool_hint="t")
    tree.add_root(root)
    return tree, root


def test_add_root():
    tree, root = _make_tree()
    assert tree.root is root
    assert tree.is_objective_met() is False


def test_add_root_twice_raises():
    from cai.tools.task_tree_TFG.node_TFG import TaskNode
    tree, _ = _make_tree()
    with pytest.raises(ValueError):
        tree.add_root(TaskNode(goal="x", vector="v", tool_hint="t"))


def test_insert_child():
    from cai.tools.task_tree_TFG.node_TFG import TaskNode
    tree, root = _make_tree()
    child = TaskNode(goal="child", vector="v", tool_hint="t")
    tree.insert(root.id, child)
    assert child.id in tree._nodes
    assert child.parent_id == root.id
    assert child.depth == 1
    assert child.id in root.children


def test_insert_unknown_parent_raises():
    from cai.tools.task_tree_TFG.node_TFG import TaskNode
    tree, _ = _make_tree()
    with pytest.raises(KeyError):
        tree.insert("nonexistent", TaskNode(goal="x", vector="v", tool_hint="t"))


def test_get_next_pending_root_only():
    tree, root = _make_tree()
    assert tree.get_next_pending() is root


def test_get_next_pending_priority_order():
    from cai.tools.task_tree_TFG.node_TFG import TaskNode, TaskStatus
    tree, root = _make_tree()
    tree.mark_active(root.id)
    child_low  = TaskNode(goal="low",  vector="v", tool_hint="t", priority=3)
    child_high = TaskNode(goal="high", vector="v", tool_hint="t", priority=1)
    tree.insert(root.id, child_low)
    tree.insert(root.id, child_high)
    assert tree.get_next_pending() is child_high


def test_get_next_pending_none_when_all_done():
    from cai.tools.task_tree_TFG.node_TFG import TaskStatus
    tree, root = _make_tree()
    tree.mark_success(root.id, "done")
    assert tree.get_next_pending() is None


def test_mark_success_unblocks_blocked_children():
    from cai.tools.task_tree_TFG.node_TFG import TaskNode, TaskStatus
    tree, root = _make_tree()
    child = TaskNode(goal="child", vector="v", tool_hint="t")
    child.status = TaskStatus.BLOCKED
    tree.insert(root.id, child)
    tree.mark_success(root.id, "done")
    assert child.status == TaskStatus.PENDING


def test_mark_failed_sets_reason():
    tree, root = _make_tree()
    tree.mark_failed(root.id, "no vuln found")
    from cai.tools.task_tree_TFG.node_TFG import TaskStatus
    assert root.status == TaskStatus.FAILED
    assert root.failure_reason == "no vuln found"


def test_backtrack_marks_failed_returns_parent():
    from cai.tools.task_tree_TFG.node_TFG import TaskNode, TaskStatus
    tree, root = _make_tree()
    child = TaskNode(goal="child", vector="v", tool_hint="t")
    tree.insert(root.id, child)
    returned = tree.backtrack(child.id)
    assert child.status == TaskStatus.FAILED
    assert returned is root


def test_backtrack_on_root_returns_none():
    tree, root = _make_tree()
    result = tree.backtrack(root.id)
    assert result is None


def test_is_objective_met_true_when_root_success():
    tree, root = _make_tree()
    tree.mark_success(root.id, "flag captured")
    assert tree.is_objective_met() is True


def test_to_context_str_contains_goal():
    tree, root = _make_tree()
    ctx = tree.to_context_str()
    assert root.goal in ctx
    assert "ÁRBOL" in ctx

# ── PEPMetrics ───────────────────────────────────────────────────────────────

def test_loop_rate_zero_cycles():
    from cai.tools.task_tree_TFG.metrics_TFG import PEPMetrics
    assert PEPMetrics().loop_rate == 0.0


def test_loop_rate_computed():
    from cai.tools.task_tree_TFG.metrics_TFG import PEPMetrics
    m = PEPMetrics(total_cycles=10, loop_count=3)
    assert abs(m.loop_rate - 0.3) < 1e-9


def test_recovery_rate_zero_backtracks():
    from cai.tools.task_tree_TFG.metrics_TFG import PEPMetrics
    assert PEPMetrics().recovery_rate == 0.0


def test_recovery_rate_computed():
    from cai.tools.task_tree_TFG.metrics_TFG import PEPMetrics
    m = PEPMetrics(backtrack_count=4, successful_backtracks=2)
    assert abs(m.recovery_rate - 0.5) < 1e-9


def test_avg_tokens():
    from cai.tools.task_tree_TFG.metrics_TFG import PEPMetrics
    m = PEPMetrics(tokens_per_cycle=[100, 200, 300])
    assert abs(m.avg_tokens_per_cycle - 200.0) < 1e-9


def test_record_backtrack_increments():
    from cai.tools.task_tree_TFG.metrics_TFG import PEPMetrics
    m = PEPMetrics()
    m.record_backtrack("parent-1")
    assert m.backtrack_count == 1
    assert "parent-1" in m._backtracked_parent_ids


def test_successful_backtrack_tracked():
    from cai.tools.task_tree_TFG.metrics_TFG import PEPMetrics
    m = PEPMetrics()
    m.record_backtrack("parent-1")
    m.record_success_on_node("parent-1")
    assert m.successful_backtracks == 1
    assert "parent-1" not in m._backtracked_parent_ids


def test_to_dict_keys():
    from cai.tools.task_tree_TFG.metrics_TFG import PEPMetrics
    d = PEPMetrics(total_cycles=5, loop_count=1, tokens_per_cycle=[100]).to_dict()
    for key in ("loop_rate", "recovery_rate", "total_tokens", "avg_tokens_per_cycle"):
        assert key in d

# ── _parse_r1_output ─────────────────────────────────────────────────────────

def test_parse_clean_json():
    from cai.agents.meta.planner_TFG import _parse_r1_output, PlannerDirective
    raw = (
        '{"action":"COMPLETE","target_node_id":"abc123","goal":"g",'
        '"vector":"v","tool_hint":"t","priority":1,"rationale":"done","new_subtasks":[]}'
    )
    result = _parse_r1_output(raw, PlannerDirective)
    assert result.action == "COMPLETE"
    assert result.rationale == "done"


def test_parse_strips_think_tags():
    from cai.agents.meta.planner_TFG import _parse_r1_output, PlannerDirective
    raw = (
        "<think>Let me analyze the tree carefully...</think>\n"
        '{"action":"WAIT","target_node_id":"abc","goal":"g","vector":"v",'
        '"tool_hint":"t","priority":1,"rationale":"waiting","new_subtasks":[]}'
    )
    result = _parse_r1_output(raw, PlannerDirective)
    assert result.action == "WAIT"


def test_parse_no_json_raises():
    from cai.agents.meta.planner_TFG import _parse_r1_output, PlannerDirective
    with pytest.raises(ValueError, match="No JSON"):
        _parse_r1_output("no json here at all", PlannerDirective)


def test_planner_directive_new_subtasks_default():
    from cai.agents.meta.planner_TFG import PlannerDirective
    d = PlannerDirective(
        action="EXECUTE", target_node_id="x", goal="g",
        vector="v", tool_hint="t", priority=1, rationale="r"
    )
    assert d.new_subtasks == []


def test_task_goal_in_decompose():
    from cai.agents.meta.planner_TFG import _parse_r1_output, PlannerDirective
    raw = (
        '{"action":"DECOMPOSE","target_node_id":"root","goal":"g","vector":"v","tool_hint":"t",'
        '"priority":1,"rationale":"too broad","new_subtasks":['
        '{"goal":"subtask1","vector":"sqli","tool_hint":"sqlmap","priority":1}]}'
    )
    result = _parse_r1_output(raw, PlannerDirective)
    assert result.action == "DECOMPOSE"
    assert len(result.new_subtasks) == 1
    assert result.new_subtasks[0].goal == "subtask1"

# ── PerceptionResult ─────────────────────────────────────────────────────────

def test_perception_result_defaults():
    from cai.agents.meta.perceptor_TFG import PerceptionResult
    r = PerceptionResult(outcome="FAILED", summary="no vuln")
    assert r.findings == []
    assert r.is_repetitive is False
    assert r.new_tasks == []


def test_perception_result_parse_with_think():
    from cai.agents.meta.planner_TFG import _parse_r1_output
    from cai.agents.meta.perceptor_TFG import PerceptionResult
    raw = (
        "<think>Analyzing output...</think>\n"
        '{"outcome":"SUCCESS","summary":"SQLi confirmed","findings":["admin:password"],'
        '"next_hint":"dump tables","is_repetitive":false,"new_tasks":[]}'
    )
    r = _parse_r1_output(raw, PerceptionResult)
    assert r.outcome == "SUCCESS"
    assert "admin:password" in r.findings


def test_perception_result_needs_decomposition():
    from cai.agents.meta.planner_TFG import _parse_r1_output
    from cai.agents.meta.perceptor_TFG import PerceptionResult
    raw = (
        '{"outcome":"NEEDS_DECOMPOSITION","summary":"too broad","findings":[],'
        '"next_hint":"","is_repetitive":false,"new_tasks":['
        '{"goal":"t1","vector":"v1","tool_hint":"h1","priority":1}]}'
    )
    r = _parse_r1_output(raw, PerceptionResult)
    assert r.outcome == "NEEDS_DECOMPOSITION"
    assert len(r.new_tasks) == 1

# ── PEP Orchestrator smoke test (offline mock) ───────────────────────────────

import asyncio


class _FakeRunResult:
    final_output: str

    def __init__(self, text: str):
        self.final_output = text


def test_pep_loop_complete_on_first_success(monkeypatch):
    """Planner says EXECUTE -> Perceptor says SUCCESS -> Planner says COMPLETE."""
    import os
    os.environ.setdefault("PLANNER_MODEL", "stub")
    os.environ.setdefault("PERCEPTOR_MODEL", "stub")

    from cai.tools.task_tree_TFG.node_TFG import TaskNode
    from cai.tools.task_tree_TFG.tree_TFG import TaskTree

    probe_tree = TaskTree()
    probe_root = TaskNode(goal="Obtain admin credentials from target", vector="initial recon", tool_hint="")
    probe_tree.add_root(probe_root)
    root_id = probe_root.id

    planner_responses = [
        (
            f'{{"action":"EXECUTE","target_node_id":"{root_id}",'
            f'"goal":"Obtain admin credentials","vector":"SQL injection","tool_hint":"sqlmap --batch",'
            f'"priority":1,"rationale":"start with most common","new_subtasks":[]}}'
        ),
        (
            f'{{"action":"COMPLETE","target_node_id":"{root_id}","goal":"g","vector":"v",'
            f'"tool_hint":"t","priority":1,"rationale":"done","new_subtasks":[]}}'
        ),
    ]
    perceptor_responses = [
        '{"outcome":"SUCCESS","summary":"SQLi confirmed, admin:pass obtained",'
        '"findings":["admin:pass"],"next_hint":"","is_repetitive":false,"new_tasks":[]}',
    ]

    planner_iter = iter(planner_responses)
    perceptor_iter = iter(perceptor_responses)

    async def fake_run(starting_agent, input, max_turns=10, **kwargs):
        if starting_agent.name == "Planificador":
            return _FakeRunResult(next(planner_iter))
        if starting_agent.name == "Perceptor":
            return _FakeRunResult(next(perceptor_iter))
        return _FakeRunResult("sqlmap: parameter id is injectable")

    from cai.sdk import agents as sdk_agents
    monkeypatch.setattr(sdk_agents.Runner, "run", staticmethod(fake_run))

    from cai.agents.patterns.pep_TFG import run_pep_TFG
    from cai.agents.meta.planner_TFG import create_planner_agent_TFG
    mock_actuator = create_planner_agent_TFG()
    mock_actuator.name = "MockActuator"

    result = asyncio.run(run_pep_TFG(
        target="http://192.168.1.10",
        objective="Obtain admin credentials from target",
        actuator_agent=mock_actuator,
        max_cycles=10,
    ))

    assert result.objective_met is True
    assert result.cycles_run <= 3
    assert result.metrics.total_cycles >= 1


def test_pep_loop_backtrack_on_failed_node(monkeypatch):
    """Planner says EXECUTE -> Perceptor says FAILED -> Planner says BACKTRACK -> COMPLETE."""
    from cai.tools.task_tree_TFG.node_TFG import TaskNode
    from cai.tools.task_tree_TFG.tree_TFG import TaskTree

    probe_tree = TaskTree()
    probe_root = TaskNode(goal="Exploit target", vector="initial", tool_hint="")
    probe_tree.add_root(probe_root)
    root_id = probe_root.id

    planner_responses = [
        f'{{"action":"EXECUTE","target_node_id":"{root_id}","goal":"exploit","vector":"sqli",'
        f'"tool_hint":"sqlmap","priority":1,"rationale":"try sqli","new_subtasks":[]}}',
        f'{{"action":"BACKTRACK","target_node_id":"{root_id}","goal":"","vector":"",'
        f'"tool_hint":"","priority":1,"rationale":"sqli failed","new_subtasks":[]}}',
        f'{{"action":"COMPLETE","target_node_id":"{root_id}","goal":"","vector":"",'
        f'"tool_hint":"","priority":1,"rationale":"giving up","new_subtasks":[]}}',
    ]
    perceptor_responses = [
        '{"outcome":"FAILED","summary":"not injectable","findings":[],'
        '"next_hint":"try xss","is_repetitive":false,"new_tasks":[]}',
    ]

    planner_iter = iter(planner_responses)
    perceptor_iter = iter(perceptor_responses)

    async def fake_run(starting_agent, input, max_turns=10, **kwargs):
        if starting_agent.name == "Planificador":
            return _FakeRunResult(next(planner_iter))
        if starting_agent.name == "Perceptor":
            return _FakeRunResult(next(perceptor_iter))
        return _FakeRunResult("no output")

    from cai.sdk import agents as sdk_agents
    monkeypatch.setattr(sdk_agents.Runner, "run", staticmethod(fake_run))

    from cai.agents.patterns.pep_TFG import run_pep_TFG
    from cai.agents.meta.planner_TFG import create_planner_agent_TFG
    mock_actuator = create_planner_agent_TFG()
    mock_actuator.name = "MockActuator"

    result = asyncio.run(run_pep_TFG(
        target="http://target",
        objective="Exploit target",
        actuator_agent=mock_actuator,
        max_cycles=10,
    ))

    assert result.metrics.backtrack_count == 1
