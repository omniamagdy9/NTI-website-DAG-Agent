"""Planner agent: designs the DAG and the team, and repairs them after failures."""
import json

from .config import SMART
from .schemas import Plan, PlanError, Task, extract_json, other_model, parse_plan
from .site_spec import CONTRACT, PAGES, SHARED_FILES
from .tools import TOOL_NAMES

PLANNER_SYSTEM = f"""You are the planner of a coding agent. You do not write code.
You split a website into a DAG of tasks and invent one specialised subagent for each task.

Rules
- One task per file. Every file listed is the output of exactly one task.
- deps lists the task ids that must finish first. Keep the DAG wide: only add an edge when a task really needs another file.
- styles.css and app.js follow a fixed contract, so they do not depend on each other. Pages depend on both.
- system_prompt: 1-2 sentences giving that worker a role that fits its task.
- instructions: 2-4 concrete sentences: sections, interactions, edge cases. Do not repeat the contract.
- tools: choose from {TOOL_NAMES}. Every worker needs write_file; give read_file only if it must inspect other files.
- model: "smart-model" for the hardest logic, "fast-model" for the rest. Balance them, they run in parallel.
- Also decide a palette (hex values) and mood, and put it in the styles.css instructions.

Reply with one JSON object only:
{{"tasks": [{{"id": "T1", "title": "...", "instructions": "...", "output": "styles.css", "deps": [],
  "subagent": {{"name": "design-worker", "system_prompt": "...", "tools": ["write_file", "edit_file", "run_tests"], "model": "fast-model"}}}}]}}"""

REPAIR_SYSTEM = """You are the planner of a coding agent. Some tasks of your DAG failed.
For each failed task write better guidance that fixes the exact problems. You may switch its model.
Reply with one JSON object only:
{"repairs": [{"id": "T3", "system_prompt": "...", "instructions": "...", "model": "smart-model"}]}"""


def _files_block() -> str:
    return "\n".join(f"- {name}: {about}" for name, about in {**SHARED_FILES, **PAGES}.items())


def create_plan(llm, request: str, emit, attempts: int = 3) -> Plan:
    base = f"USER TASK\n{request}\n\nFILES\n{_files_block()}\n\n{CONTRACT}"
    feedback = ""
    for n in range(1, attempts + 1):
        reply = llm.complete(PLANNER_SYSTEM, base + feedback, SMART, "planner", 4500)
        try:
            return parse_plan(reply.text)
        except PlanError as e:
            emit("plan_rejected", attempt=n, error=str(e))
            feedback = f"\n\nYour previous plan was rejected: {e}\nReturn a corrected, complete plan."
    raise RuntimeError("the planner could not produce a valid plan")


def repair_plan(llm, plan: Plan, failed: dict[str, list[str]], emit) -> Plan:
    """Rewrite the specs of failed tasks. The shape of the DAG and finished work are kept."""
    plan = plan.model_copy(deep=True)
    info = [{"id": i, "output": plan.get(i).output, "instructions": plan.get(i).instructions,
             "model": plan.get(i).subagent.model, "problems": errors[:6]} for i, errors in failed.items()]
    fixes = {}
    try:
        reply = llm.complete(REPAIR_SYSTEM, json.dumps(info, ensure_ascii=False, indent=1), SMART, "repair", 2500)
        fixes = {r["id"]: r for r in extract_json(reply.text).get("repairs", []) if isinstance(r, dict) and "id" in r}
    except PlanError as e:
        emit("plan_rejected", attempt=1, error=str(e))
    for i in failed:
        _apply(plan.get(i), fixes.get(i))
    return plan


def _apply(task: Task, fix: dict | None) -> None:
    spec = task.subagent
    if not fix:  # no usable advice: at least try the other model
        spec.model = other_model(spec.model)
        return
    task.instructions = str(fix.get("instructions") or task.instructions)
    spec.system_prompt = str(fix.get("system_prompt") or spec.system_prompt)
    if fix.get("model") in ("smart-model", "fast-model"):
        spec.model = fix["model"]
