"""The plan the planner writes: a DAG where every node carries its own subagent."""
import json
import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from .config import FAST, SMART
from .site_spec import PAGES, SHARED_FILES
from .tools import TOOL_NAMES


class SubagentSpec(BaseModel):
    name: str
    system_prompt: str
    tools: list[str]
    model: Literal["smart-model", "fast-model"]


class Task(BaseModel):
    id: str = Field(pattern=r"^T\d+$")
    title: str
    instructions: str
    output: str               # the single file this task owns
    deps: list[str] = []
    subagent: SubagentSpec


class Plan(BaseModel):
    tasks: list[Task]

    def get(self, task_id: str) -> Task:
        return next(t for t in self.tasks if t.id == task_id)

    def owner_of(self, path: str) -> Task | None:
        return next((t for t in self.tasks if t.output == path), None)


class PlanError(ValueError):
    pass


def extract_json(text: str):
    """Read the first JSON object in a model reply (tolerates fences and prose)."""
    start = text.find("{")
    if start < 0:
        raise PlanError("the reply has no JSON object")
    try:
        return json.JSONDecoder().raw_decode(text[start:])[0]
    except json.JSONDecodeError as e:
        raise PlanError(f"invalid JSON: {e}") from e


def topological_waves(plan: Plan) -> list[list[str]]:
    """Group tasks into waves that can run in parallel. Raises on a cycle."""
    done: set[str] = set()
    left = {t.id: set(t.deps) for t in plan.tasks}
    waves = []
    while left:
        ready = [i for i, deps in left.items() if deps <= done]
        if not ready:
            raise PlanError(f"dependency cycle between {sorted(left)}")
        waves.append(ready)
        done.update(ready)
        for i in ready:
            del left[i]
    return waves


def parse_plan(text: str) -> Plan:
    """Parse and validate a plan. The error text is sent back to the planner."""
    try:
        plan = Plan.model_validate(extract_json(text))
    except ValidationError as e:
        raise PlanError("; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:6])) from e

    # Planners sometimes write a file name as a dependency; turn it into the id of its owner.
    owner = {t.output: t.id for t in plan.tasks}
    for t in plan.tasks:
        t.deps = [owner.get(d, d) for d in t.deps]

    errors = []
    ids = [t.id for t in plan.tasks]
    if len(set(ids)) != len(ids):
        errors.append("task ids must be unique")
    required = [*SHARED_FILES, *PAGES]
    outputs = [t.output for t in plan.tasks]
    for path in required:
        if outputs.count(path) != 1:
            errors.append(f"{path} must be the output of exactly one task (found {outputs.count(path)})")
    errors += [f"{t.id}: unexpected output {t.output}" for t in plan.tasks if t.output not in required]
    for t in plan.tasks:
        errors += [f"{t.id}: unknown dependency {d}" for d in t.deps if d not in ids]
        errors += [f"{t.id}: unknown tool {x}" for x in t.subagent.tools if x not in TOOL_NAMES]
        if "write_file" not in t.subagent.tools:
            errors.append(f"{t.id}: its subagent needs the write_file tool")
    if errors:
        raise PlanError("; ".join(errors))

    # Pages use the shared files, so guarantee those edges even if the planner forgot one.
    shared_ids = [plan.owner_of(p).id for p in SHARED_FILES]
    for t in plan.tasks:
        if t.output in PAGES:
            t.deps = list(dict.fromkeys([*t.deps, *shared_ids]))
    topological_waves(plan)
    return plan


def other_model(alias: str) -> str:
    return FAST if alias == SMART else SMART


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
