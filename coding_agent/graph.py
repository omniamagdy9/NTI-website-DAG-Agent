"""The LangGraph graph.

START -> planner -> scheduler =Send=> subagent (xN, parallel) -> scheduler ...
scheduler -> repair -> scheduler      (a node failed)
scheduler -> verify -> END | repair   (everything ran)
"""
import operator
import shutil
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from . import checks
from .config import Settings
from .planner import create_plan, repair_plan
from .schemas import Plan, topological_waves
from .subagent import run_subagent
from .tools import Workspace
from .trace import Trace


class State(TypedDict, total=False):
    request: str
    resume: bool
    plan: dict
    status: Annotated[dict[str, str], operator.or_]          # task id -> pending | done | failed
    problems: Annotated[dict[str, list[str]], operator.or_]  # task id -> last problems
    repairs: int
    ok: bool


def ready_tasks(plan: Plan, status: dict[str, str]) -> list[str]:
    """A task is ready when it is pending and all of its dependencies are done."""
    return [t.id for t in plan.tasks
            if status.get(t.id) == "pending" and all(status.get(d) == "done" for d in t.deps)]


def build_graph(settings: Settings, llm, trace: Trace):
    ws = Workspace(settings.workspace_dir)
    plan_file = settings.output_dir / "plan.json"

    def save_plan(plan: Plan) -> None:
        plan_file.write_text(plan.model_dump_json(indent=2), encoding="utf-8")

    def planner(state: State) -> State:
        if state.get("resume") and plan_file.is_file():
            plan = Plan.model_validate_json(plan_file.read_text(encoding="utf-8"))
            for t in plan.tasks:  # apply free fixes before spending any LLM call
                if ws.exists(t.output):
                    ws.write(t.output, ws.read(t.output))
            status = {t.id: "pending" if checks.check_file(ws.root, t.output) else "done" for t in plan.tasks}
        else:
            for old in ws.root.iterdir():
                if old.is_file():
                    old.unlink()
            plan = create_plan(llm, state["request"], trace.emit)
            status = {t.id: "pending" for t in plan.tasks}
            save_plan(plan)
        trace.emit("plan_ready", plan=plan.model_dump(), waves=topological_waves(plan), status=status)
        return {"plan": plan.model_dump(), "status": status, "problems": {}, "repairs": 0}

    def scheduler(state: State) -> State:
        ready = ready_tasks(Plan.model_validate(state["plan"]), state["status"])
        if ready:
            trace.emit("wave", tasks=ready)
        return {}

    def dispatch(state: State):
        ready = ready_tasks(Plan.model_validate(state["plan"]), state["status"])
        if ready:  # independent branches run at the same time
            return [Send("subagent", {"plan": state["plan"], "task_id": i,
                                      "known": state["problems"].get(i, [])}) for i in ready]
        if "failed" in state["status"].values() and state["repairs"] < settings.max_repairs:
            return "repair"
        return "verify"

    def subagent(job: dict) -> State:
        plan = Plan.model_validate(job["plan"])
        task = plan.get(job["task_id"])
        r = run_subagent(task, [plan.get(d) for d in task.deps], ws, llm, trace.emit,
                         settings.max_steps, job["known"])
        return {"status": {task.id: r["status"]}, "problems": {task.id: r["problems"]}}

    def repair(state: State) -> State:
        failed = {i: state["problems"].get(i, []) for i, s in state["status"].items() if s == "failed"}
        plan = repair_plan(llm, Plan.model_validate(state["plan"]), failed, trace.emit)
        save_plan(plan)
        trace.emit("repaired", tasks=list(failed), specs=[plan.get(i).model_dump() for i in failed])
        return {"plan": plan.model_dump(), "status": {i: "pending" for i in failed}, "repairs": state["repairs"] + 1}

    def verify(state: State) -> State:
        """Test every file again now that all of them exist, then merge the good result."""
        plan = Plan.model_validate(state["plan"])
        bad = {t.id: p for t in plan.tasks if (p := checks.check_file(ws.root, t.output))}
        trace.emit("verified", ok=not bad, problems=bad)
        if bad:
            return {"ok": False, "status": {i: "failed" for i in bad}, "problems": bad}
        shutil.rmtree(settings.site_dir, ignore_errors=True)
        settings.site_dir.mkdir(parents=True)
        for t in plan.tasks:
            shutil.copy2(ws.path(t.output), settings.site_dir / t.output)
        trace.emit("merged", files=[t.output for t in plan.tasks])
        return {"ok": True}

    def after_verify(state: State):
        return "repair" if not state["ok"] and state["repairs"] < settings.max_repairs else END

    g = StateGraph(State)
    for node in (planner, scheduler, subagent, repair, verify):
        g.add_node(node.__name__, node)
    g.add_edge(START, "planner")
    g.add_edge("planner", "scheduler")
    g.add_conditional_edges("scheduler", dispatch, ["subagent", "repair", "verify"])
    g.add_edge("subagent", "scheduler")
    g.add_edge("repair", "scheduler")
    g.add_conditional_edges("verify", after_verify, ["repair", END])
    return g.compile()
