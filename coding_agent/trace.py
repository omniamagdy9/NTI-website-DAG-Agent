"""Records every event of a run and writes trace.jsonl and trace.md."""
import json
import threading
import time
from pathlib import Path


class Trace:
    def __init__(self, out_dir: Path, listener=None):
        out_dir.mkdir(parents=True, exist_ok=True)
        self.dir, self.listener = out_dir, listener
        self.start, self.events, self.lock = time.time(), [], threading.Lock()
        self.file = out_dir / "trace.jsonl"
        if self.file.is_file() and self.file.stat().st_size:  # never lose the trace of an earlier run
            old = out_dir / "history" / time.strftime("%Y%m%d-%H%M%S", time.localtime(self.file.stat().st_mtime))
            old.mkdir(parents=True, exist_ok=True)
            for name in ("trace.jsonl", "trace.md"):
                if (out_dir / name).is_file():
                    (out_dir / name).replace(old / name)
        self.file.write_text("", encoding="utf-8")

    def emit(self, kind: str, **data) -> None:
        event = {"t": round(time.time() - self.start, 1), "event": kind, **data}
        with self.lock:
            self.events.append(event)
            with self.file.open("a", encoding="utf-8") as f:
                f.write(json.dumps(event, ensure_ascii=False) + "\n")
        if self.listener:
            self.listener(event)

    def write_report(self, mode: str) -> Path:
        """Human-readable trace: the generated subagents and the order they ran in."""
        plans = [e for e in self.events if e["event"] == "plan_ready"]
        lines = ["# Run trace", "", f"Mode: **{mode}**, total time: {self.events[-1]['t'] if self.events else 0}s", ""]
        if plans:
            tasks = plans[-1]["plan"]["tasks"]
            lines += ["## DAG", "", "```mermaid", "flowchart LR"]
            lines += [f'  {t["id"]}["{t["id"]}: {t["output"]}<br/>{t["subagent"]["name"]}"]' for t in tasks]
            lines += [f"  {d} --> {t['id']}" for t in tasks for d in t["deps"]]
            lines += ["```", "", "Waves: " + " → ".join("(" + ", ".join(w) + ")" for w in plans[-1]["waves"]), "",
                      "## Generated subagents", ""]
            for t in tasks:
                lines += [f"### {t['id']}: {t['title']}", "", f"Depends on: {', '.join(t['deps']) or 'nothing'}", "",
                          "```json", json.dumps(t["subagent"], indent=2, ensure_ascii=False), "```", ""]
        lines += ["## Timeline", "", "| time | event | details |", "|---|---|---|"]
        for e in self.events:
            if text := describe(e):
                lines.append(f"| {e['t']}s | {e['event']} | {text.replace('|', '/').replace(chr(10), ' ')} |")
        path = self.dir / "trace.md"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path


def describe(e: dict) -> str:
    """One line per event, shared by the terminal, the UI and trace.md."""
    k = e["event"]
    if k == "plan_ready":
        return f"{len(e['plan']['tasks'])} tasks in {len(e['waves'])} waves"
    if k == "plan_rejected":
        return e["error"][:200]
    if k == "wave":
        return "running in parallel: " + ", ".join(e["tasks"])
    if k == "subagent_started":
        return f"{e['task']} {e['subagent']} ({e['model']}) writes {e['output']}"
    if k == "tool_call":
        return f"{e['task']} {e['tool']} {e['path']}: {e['result'][:100]}"
    if k == "tests_failed":
        return f"{e['task']} step {e['step']}: {'; '.join(e['problems'])[:220]}"
    if k == "subagent_finished":
        return f"{e['task']} {e['status']} after {e['steps']} step(s), {e['seconds']}s, {e['tokens']} tokens" + (
            f". Reason: {'; '.join(e['problems'])[:220]}" if e["problems"] else "")
    if k == "waiting":
        return f"{e['tag']} waits about {e['seconds']}s for the {e['model']} rate limit"
    if k == "rerouted":
        return f"{e['tag']}: {e['wanted']} is busy, using {e['used']}"
    if k == "repaired":
        return "planner rewrote the specs of " + ", ".join(e["tasks"])
    if k == "verified":
        return "all files passed" if e["ok"] else "; ".join(f"{i}: {p[0]}" for i, p in e["problems"].items())[:400]
    if k == "merged":
        return ", ".join(e["files"])
    return e.get("message", "")
