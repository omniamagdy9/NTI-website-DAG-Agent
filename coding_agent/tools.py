"""Tools the subagents can use, plus the parser for their action blocks.

Subagents use tools with tagged blocks instead of JSON function calls. A whole
HTML file inside a JSON string is easy for a model to escape wrongly; a raw
block is not. Several calls fit in one reply, which also saves tokens.
"""
import re
from dataclasses import dataclass
from pathlib import Path

from . import checks

TOOL_NAMES = ["read_file", "write_file", "edit_file", "run_tests"]

TOOL_HELP = {
    "read_file": '<action name="read_file" path="app.js"></action>   read a finished file',
    "write_file": '<action name="write_file" path="FILE">\nfull raw file content, no markdown fences\n</action>   create or replace your file',
    "edit_file": ('<action name="edit_file" path="FILE">\n<<<<<<< SEARCH\nexact old lines\n=======\nnew lines\n>>>>>>> REPLACE\n</action>'
                  "   change part of your file; several SEARCH/REPLACE pairs are allowed"),
    "run_tests": '<action name="run_tests" path="FILE"></action>   check your file',
}

_ACTION = re.compile(r'<action\s+(?:name|tool)="(\w+)"\s+path="([^"]+)"\s*(?:/>|>(.*?)</action>)', re.S)
_EDIT = re.compile(r"<{5,} SEARCH\r?\n(.*?)\r?\n={5,}\r?\n(.*?)\r?\n?>{5,} REPLACE", re.S)
_FENCE = re.compile(r"^```\w*\n(.*?)\n?```$", re.S)


@dataclass
class Action:
    tool: str
    path: str
    body: str = ""


def parse_actions(text: str) -> list[Action]:
    actions = []
    for tool, path, body in _ACTION.findall(text):
        body = body.strip("\r\n")
        fenced = _FENCE.match(body.strip())
        actions.append(Action(tool, path.strip(), fenced.group(1) if fenced else body))
    return actions


def tidy_html(text: str) -> str:
    """Add fixed boilerplate a page forgot. Not worth an LLM call."""
    if not re.match(r"\s*<!doctype", text, re.I):
        text = "<!DOCTYPE html>\n" + text.lstrip()
    if not re.search(r"<meta[^>]+viewport", text, re.I):
        tag = '<meta name="viewport" content="width=device-width, initial-scale=1">'
        text = re.sub(r"(<head[^>]*>)", r"\1\n  " + tag, text, count=1, flags=re.I)
    return text


class ToolError(Exception):
    """Shown to the subagent as the tool result."""


class Workspace:
    """A folder the tools are locked into."""

    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, name: str) -> Path:
        p = (self.root / name).resolve()
        if not p.is_relative_to(self.root) or p == self.root:
            raise ToolError(f"{name} is outside the workspace")
        return p

    def exists(self, name: str) -> bool:
        return self.path(name).is_file()

    def read(self, name: str) -> str:
        if not self.exists(name):
            raise ToolError(f"{name} does not exist")
        return self.path(name).read_text(encoding="utf-8")

    def write(self, name: str, content: str) -> None:
        if name.endswith(".html"):
            content = tidy_html(content)
        self.path(name).write_text(content.rstrip() + "\n", encoding="utf-8")


class Toolbox:
    """Runs actions for one subagent, using only the tools in its spec."""

    def __init__(self, ws: Workspace, allowed: list[str], owned_file: str):
        self.ws, self.allowed, self.owned = ws, allowed, owned_file

    def run(self, a: Action) -> str:
        if a.tool not in self.allowed:
            raise ToolError(f"tool {a.tool} is not in your spec")
        if a.tool in ("write_file", "edit_file") and a.path != self.owned:
            raise ToolError(f"you may only change {self.owned}")
        return getattr(self, a.tool)(a)

    def read_file(self, a: Action) -> str:
        return self.ws.read(a.path)[:6000]

    def write_file(self, a: Action) -> str:
        if len(a.body) < 40:
            raise ToolError("write_file got (almost) no content")
        self.ws.write(a.path, a.body)
        return f"wrote {len(a.body)} characters"

    def edit_file(self, a: Action) -> str:
        text = self.ws.read(a.path)
        edits = _EDIT.findall(a.body)
        if not edits:
            raise ToolError("no SEARCH/REPLACE pair found")
        for old, new in edits:
            if text.count(old) != 1:
                raise ToolError(f"SEARCH text must match exactly once, matched {text.count(old)}: {old[:80]!r}")
            text = text.replace(old, new)
        self.ws.write(a.path, text)
        return f"applied {len(edits)} edit(s)"

    def run_tests(self, a: Action) -> str:
        problems = checks.check_file(self.ws.root, a.path)
        return "all checks passed" if not problems else "\n".join(problems)
