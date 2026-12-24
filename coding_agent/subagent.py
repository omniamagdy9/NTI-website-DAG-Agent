"""Runs one dynamic subagent: spec + task in, a tested file out."""
import time

from . import checks
from .llm import FatalLLMError
from .schemas import Task
from .site_spec import CONTRACT
from .tools import TOOL_HELP, Toolbox, ToolError, Workspace, parse_actions


def build_system(task: Task) -> str:
    tools = "\n".join(TOOL_HELP[t] for t in task.subagent.tools)
    # The contract comes first: the same prefix for every worker lets Groq cache it.
    return f"""{CONTRACT}

YOUR ROLE
{task.subagent.system_prompt}

You own exactly one file: {task.output}. Answer in plain text made of action blocks, several per reply.
There is no function-calling API here, so never emit a function call. The blocks you can write:
{tools}

Write the complete file, then run the tests, in the same reply. No explanations outside the blocks.
Keep the file under 220 lines and 8000 characters: compact, readable, complete. Never leave placeholders or TODOs."""


def build_user(task: Task, handoffs: list[str], ws: Workspace, results: list[str], budget_left) -> str:
    parts = [f"TASK {task.id}: {task.title}\n{task.instructions}"]
    if handoffs:
        parts.append("FINISHED DEPENDENCIES\n" + "\n".join(handoffs))
    if results:
        parts.append("RESULTS OF YOUR LAST ACTIONS\n" + "\n".join(results))
    if results and ws.exists(task.output):
        current = f"CURRENT {task.output}\n{ws.read(task.output)}"
        # Show the file only if there is still room to answer within the token limit.
        if budget_left("\n\n".join([*parts, current])) >= 1500 and "edit_file" in task.subagent.tools:
            parts += [current, "Fix the problems with small edit_file actions, then run_tests."]
        else:
            parts.append("Write the whole file again, shorter, with the problems fixed, then run_tests.")
    return "\n\n".join(parts)


def run_subagent(task: Task, deps: list[Task], ws: Workspace, llm, emit, max_steps: int,
                 known_problems: list[str] | None = None) -> dict:
    """The agent loop. Each step sends a fresh, compact prompt instead of a growing chat history."""
    start = time.time()
    spec = task.subagent
    emit("subagent_started", task=task.id, subagent=spec.name, model=spec.model, output=task.output)
    box = Toolbox(ws, spec.tools, task.output)
    system = build_system(task)
    handoffs = [checks.interface_of(ws.root, d.output) for d in deps if ws.exists(d.output)]
    results = list(known_problems or [])
    problems, tokens, steps, models = ["the subagent did not run"], 0, 0, []

    def budget_left(user: str) -> int:
        return llm.output_budget(spec.model, system + user)

    try:
        for steps in range(1, max_steps + 1):
            user = build_user(task, handoffs, ws, results, budget_left)
            fixing = "Fix the problems with small edit_file" in user
            reply = llm.complete(system, user, spec.model, task.output, 1800 if fixing else None)
            tokens += reply.tokens
            models.append(reply.model)
            results = []
            for action in parse_actions(reply.text):
                try:
                    out = box.run(action)
                    ok = True
                except ToolError as e:
                    out, ok = f"ERROR: {e}", False
                emit("tool_call", task=task.id, tool=action.tool, path=action.path, ok=ok, result=out[:200])
                results.append(f"{action.tool} {action.path}: {out}")
            if reply.truncated:
                results.append("Your reply hit the length limit and was cut off. Write a clearly shorter file.")
            elif not results:
                results.append("No action block found in your reply. Use the action format exactly.")

            # The runtime always tests the file itself; a subagent cannot just claim success.
            problems = checks.check_file(ws.root, task.output)
            if not problems and not reply.truncated and not any("ERROR:" in r for r in results if "write_file" in r):
                break
            results += [p for p in problems if not any(p in r for r in results)]
            emit("tests_failed", task=task.id, step=steps, problems=problems or results[-1:])
            if not problems:
                problems = results[-1:]
    except FatalLLMError:
        raise  # stop the whole run, keep the workspace for --resume
    except Exception as e:  # noqa: BLE001 - one broken node must not kill the graph
        problems = [f"{type(e).__name__}: {e}"]

    result = {"status": "failed" if problems else "done", "problems": problems, "steps": steps,
              "tokens": tokens, "models": models, "seconds": round(time.time() - start, 1)}
    emit("subagent_finished", task=task.id, subagent=spec.name, **result)
    return result
