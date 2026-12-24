import json
import re
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from coding_agent import checks  # noqa: E402
from coding_agent.config import ROOT, SMART, Settings  # noqa: E402
from coding_agent.graph import ready_tasks  # noqa: E402
from coding_agent.llm import MockLLM, Reply, TokenLimiter, parse_retry_seconds  # noqa: E402
from coding_agent.runner import run_agent  # noqa: E402
from coding_agent.schemas import PlanError, parse_plan  # noqa: E402
from coding_agent.tools import Action, Toolbox, ToolError, Workspace, parse_actions  # noqa: E402

PLAN = (ROOT / "mock_data" / "plan.json").read_text(encoding="utf-8")


@pytest.fixture
def settings(tmp_path):
    return Settings(api_key="", output_dir=tmp_path)


def run(settings, monkeypatch, llm, **kw):
    monkeypatch.setattr("coding_agent.runner.MockLLM", lambda: llm)
    events = []
    return run_agent("build", settings, mock=True, listener=events.append, **kw), events


def test_plan_errors():
    data = json.loads(PLAN)
    data["tasks"][0]["deps"] = ["T3"]
    with pytest.raises(PlanError, match="cycle"):
        parse_plan(json.dumps(data))
    data = json.loads(PLAN)
    data["tasks"].pop()
    with pytest.raises(PlanError, match="admin.html"):
        parse_plan(json.dumps(data))


def test_ready_tasks_respect_dependencies():
    plan = parse_plan("Here is the plan:\n```json\n" + PLAN + "\n```")
    status = {t.id: "pending" for t in plan.tasks}
    assert ready_tasks(plan, status) == ["T1", "T2"]
    assert ready_tasks(plan, {**status, "T1": "done"}) == ["T2"]


def test_tools_follow_the_spec(tmp_path):
    ws = Workspace(tmp_path)
    box = Toolbox(ws, ["write_file", "edit_file"], "login.html")
    a, b = parse_actions('<action tool="write_file" path="login.html">\n```html\n' + "<p>hello</p>\n" * 5 +
                         '```\n</action> <action tool="run_tests" path="login.html"/>')
    box.run(a)
    assert ws.read("login.html").startswith("<!DOCTYPE html>\n<p>")  # fence removed, boilerplate added
    for bad in (b, Action("write_file", "app.js", "x" * 99), Action("write_file", "../x", "x" * 99)):
        with pytest.raises(ToolError):
            box.run(bad)
    ws.write("login.html", "one\ntwo")
    box.run(Action("edit_file", "login.html", "<<<<<<< SEARCH\ntwo\n=======\nthree\n>>>>>>> REPLACE"))
    assert ws.read("login.html").endswith("one\nthree\n")


def test_limiter_waits_for_the_window():
    lim = TokenLimiter(100, window=0.4)
    lim.acquire(80)
    start = time.monotonic()
    lim.acquire(80)
    assert time.monotonic() - start >= 0.35
    assert parse_retry_seconds("Please try again in 1m12.5s.") == 72.5
    assert parse_retry_seconds("Please try again in 350ms.") == 20.0


def test_full_run_in_parallel_with_self_correction(settings, monkeypatch):
    ok, events = run(settings, monkeypatch, MockLLM(delay=0.2))
    assert ok
    assert all(checks.check_file(settings.site_dir, f.name) == [] for f in settings.site_dir.iterdir())
    t5 = next(e for e in events if e["event"] == "subagent_finished" and e["task"] == "T5")
    assert t5["steps"] == 2  # login.html was broken on purpose, then fixed
    order = [(e["event"], e["task"]) for e in events if e["event"].startswith("subagent_")]
    assert order.index(("subagent_started", "T2")) < order.index(("subagent_finished", "T1"))  # parallel
    assert order.index(("subagent_finished", "T2")) < order.index(("subagent_started", "T3"))  # deps
    assert "admin-dashboard-worker" in (settings.output_dir / "trace.md").read_text(encoding="utf-8")


class Stubborn(MockLLM):
    """courses.html never works until the planner repairs its spec."""
    repaired = False

    def complete(self, system, user, alias, tag, max_output=None):
        if tag == "repair":
            self.repaired = True
            return Reply('{"repairs": [{"id": "T4", "instructions": "keep it simple", "model": "smart-model"}]}')
        if tag == "courses.html" and not self.repaired:
            return Reply("Sorry, here is some prose with no action.")
        return super().complete(system, user, alias, tag, max_output)


def test_planner_repairs_a_failed_node(settings, monkeypatch):
    ok, events = run(settings, monkeypatch, Stubborn(delay=0, break_first=None))
    assert ok
    assert [e["tasks"] for e in events if e["event"] == "repaired"] == [["T4"]]
    assert sum(e["event"] == "subagent_started" and e["task"] == "T3" for e in events) == 1  # finished work is kept


def test_resume_only_runs_missing_files(settings, monkeypatch):
    run(settings, monkeypatch, MockLLM(delay=0, break_first=None))
    (settings.workspace_dir / "admin.html").unlink()
    ok, events = run(settings, monkeypatch, MockLLM(delay=0, break_first=None), resume=True)
    assert ok
    assert [e["task"] for e in events if e["event"] == "subagent_started"] == ["T7"]


@pytest.mark.parametrize("old,new,message", [
    ("</html>", "", "cut off"),
    ('href="login.html"', 'href="signup.html"', "broken link"),
    ("NTI.getCourses()", "NTI.fetchAll()", "NTI has no"),
    ('id="stats"', 'id="numbers"', "ids that do not exist"),
])
def test_checks_catch_broken_pages(tmp_path, old, new, message):
    for f in (ROOT / "mock_data" / "site").iterdir():
        (tmp_path / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    page = tmp_path / "index.html"
    page.write_text(re.sub(re.escape(old), new, page.read_text(encoding="utf-8")), encoding="utf-8")
    assert any(message in p for p in checks.check_file(tmp_path, "index.html"))


# --- Groq client, with the network call replaced ---

def fake_groq(monkeypatch, behaviour):
    import langchain_groq
    calls = []

    class Fake:
        def __init__(self, **kw):
            self.kw = kw

        def invoke(self, messages):
            calls.append(self.kw)
            return behaviour(self.kw, len(calls))
    monkeypatch.setattr(langchain_groq, "ChatGroq", Fake)
    return calls


def groq_error(cls, status, text):
    import httpx
    return cls(text, response=httpx.Response(status, request=httpx.Request("POST", "http://x")), body=None)


def test_daily_quota_switches_model(monkeypatch):
    import groq
    from langchain_core.messages import AIMessage
    from coding_agent.llm import FatalLLMError, GroqLLM
    s = Settings(api_key="k")

    def one_empty(kw, n):
        if kw["model"] == s.models[SMART].name:
            raise groq_error(groq.RateLimitError, 429, "Limit on tokens per day (TPD). Please try again in 7m12s")
        return AIMessage("ok", response_metadata={"finish_reason": "length"},
                         usage_metadata={"input_tokens": 1, "output_tokens": 2, "total_tokens": 3})
    calls = fake_groq(monkeypatch, one_empty)
    reply = GroqLLM(s, lambda *a, **k: None).complete("s", "u", SMART, "x")
    assert (reply.text, reply.truncated, reply.tokens, len(calls)) == ("ok", True, 3, 2)

    def all_empty(kw, n):
        raise groq_error(groq.RateLimitError, 429, "Limit on tokens per day (TPD). Please try again in 7m12s")
    fake_groq(monkeypatch, all_empty)
    with pytest.raises(FatalLLMError, match="Resume"):
        GroqLLM(s, lambda *a, **k: None).complete("s", "u", SMART, "x")


def reply_ok(text="ok"):
    from langchain_core.messages import AIMessage
    return AIMessage(text, response_metadata={"finish_reason": "stop"})


def tool_400(failed):
    import groq
    e = groq_error(groq.BadRequestError, 400, "tool_use_failed: Tool choice is none, but model called a tool")
    e.body = {"error": {"code": "tool_use_failed", "failed_generation": failed}}
    return e


def test_native_function_call_is_reused_or_asked_again(monkeypatch):
    from coding_agent.llm import GroqLLM

    def native(kw, n):
        raise tool_400(json.dumps({"name": "write_file", "arguments": {"path": "a.html", "content": "<p>hi</p>"}}))
    calls = fake_groq(monkeypatch, native)
    reply = GroqLLM(Settings(api_key="k"), lambda *a, **k: None).complete("s", "u", SMART, "x")
    assert parse_actions(reply.text) == [Action("write_file", "a.html", "<p>hi</p>")] and len(calls) == 1

    def broken_once(kw, n):
        if n == 1:
            raise tool_400('{"name": "write_fi')
        return reply_ok()
    calls = fake_groq(monkeypatch, broken_once)
    assert GroqLLM(Settings(api_key="k"), lambda *a, **k: None).complete("s", "u", SMART, "x").text == "ok"
    assert len(calls) == 2


def test_rejected_model_is_dropped_and_others_continue(monkeypatch):
    import groq
    from coding_agent.llm import GroqLLM
    s = Settings(api_key="k")

    def behaviour(kw, n):
        if kw["model"] == s.models[SMART].name:
            raise groq_error(groq.BadRequestError, 400, "unsupported parameter")
        return reply_ok()
    fake_groq(monkeypatch, behaviour)
    llm = GroqLLM(s, lambda *a, **k: None)
    assert llm.complete("s", "u", SMART, "x").text == "ok" and llm.exhausted == {SMART}


def test_resume_repairs_missing_viewport_without_llm(settings, monkeypatch):
    """The state left by a run where every page forgot the viewport tag."""
    run(settings, monkeypatch, MockLLM(delay=0, break_first=None))
    for f in settings.workspace_dir.glob("*.html"):
        f.write_text(re.sub(r".*viewport.*\n", "", f.read_text(encoding="utf-8")), encoding="utf-8")
        assert any("viewport" in p for p in checks.check_file(settings.workspace_dir, f.name))
    ok, events = run(settings, monkeypatch, None, resume=True)  # llm=None: any call would crash
    assert ok and not any(e["event"] == "subagent_started" for e in events)


def test_file_names_as_dependencies_are_accepted():
    data = json.loads(PLAN)
    data["tasks"][2]["deps"] = ["styles.css", "app.js"]
    assert parse_plan(json.dumps(data)).get("T3").deps == ["T1", "T2"]


def test_waiting_tasks_share_all_models(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from coding_agent.llm import GroqLLM
    calls = fake_groq(monkeypatch, lambda kw, n: reply_ok())
    llm = GroqLLM(Settings(api_key="k"), lambda *a, **k: None)
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda i: llm.complete("s", "u" * 9000, "fast-model", str(i)), range(3)))
    assert len({c["model"] for c in calls}) == 3


def test_earlier_trace_is_kept(settings, monkeypatch):
    run(settings, monkeypatch, MockLLM(delay=0, break_first=None))
    run(settings, monkeypatch, None, resume=True)
    kept = list((settings.output_dir / "history").glob("*/trace.jsonl"))
    assert len(kept) == 1 and "subagent_started" in kept[0].read_text(encoding="utf-8")
