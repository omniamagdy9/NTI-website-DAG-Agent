"""Streamlit UI, local or deployed: streamlit run app.py"""
import hmac
import io
import json
import queue
import shutil
import threading
import uuid
import zipfile
from pathlib import Path

import streamlit as st

from coding_agent.config import ROOT, Settings
from coding_agent.runner import run_agent
from coding_agent.site_spec import DEFAULT_REQUEST
from coding_agent.trace import describe

st.set_page_config(page_title="DAG Coding Agent", page_icon="🧩", layout="wide")
COLORS = {"pending": "#E5E7EB", "running": "#FDE68A", "done": "#A7F3D0", "failed": "#FECACA"}
STATIC = ROOT / "static"
LOCAL = (ROOT / ".env").is_file()  # .env is never pushed, so it only exists on your own computer


def secret(name: str) -> str:
    try:
        return str(st.secrets.get(name, ""))
    except FileNotFoundError:
        return ""


@st.cache_resource
def run_lock() -> threading.Lock:
    """One run at a time: every visitor shares the same Groq quota."""
    return threading.Lock()


def session_settings() -> tuple[Settings, str]:
    """Locally use output/. Online give each visitor a private folder."""
    s = Settings()
    if LOCAL:
        return s, "local"
    sid = st.session_state.setdefault("sid", uuid.uuid4().hex)
    s.api_key = ""  # the owner's key is only used after the access code
    s.output_dir = ROOT / "output" / "sessions" / sid
    return s, sid


def show_site(folder: Path) -> None:
    """Embed a site that lives under static/. The relative URL also works on Streamlit Cloud."""
    url = f"app/static/{folder.relative_to(STATIC).as_posix()}/index.html"
    st.iframe(f"""<style>body{{margin:0;font:15px system-ui}}a{{color:#1f6f78;font-weight:600}}
      iframe{{width:100%;height:700px;border:1px solid #cfdcdf;border-radius:12px;margin-top:10px}}</style>
      <a href="{url}" target="_blank">Open the website in a new tab</a><iframe src="{url}" title="Website"></iframe>""",
              height=750)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(folder.iterdir()):
            z.write(f, f.name)
    st.download_button("Download the site", buffer.getvalue(), "nti-site.zip", key=f"zip-{folder.name}")


def show_team(plan: dict, status: dict) -> None:
    st.graphviz_chart(dag_dot(plan, status))
    for t in plan["tasks"]:
        with st.expander(f"{t['id']}: {t['title']}"):
            st.write(t["instructions"])
            st.code(json.dumps(t["subagent"], indent=2, ensure_ascii=False), language="json")


def log_text(events: list[dict]) -> str:
    return "\n".join(f"{e['t']:>6}s  {e['event']:<18} {describe(e)}" for e in events)


def dag_dot(plan: dict, status: dict) -> str:
    rows = ["digraph{rankdir=LR; bgcolor=transparent; node[shape=box style=\"rounded,filled\" fontname=Helvetica];"]
    for t in plan["tasks"]:
        label = f"{t['id']}  {t['output']}\\n" + t["subagent"]["name"].replace('"', "'")
        rows.append(f'{t["id"]}[label="{label}" fillcolor="{COLORS[status.get(t["id"], "pending")]}"];')
        rows += [f"{d}->{t['id']};" for d in t["deps"]]
    return "\n".join(rows) + "}"


def replay(events: list[dict]) -> tuple[dict | None, dict]:
    """Rebuild the plan and the task states from the events."""
    plan, status = None, {}
    for e in events:
        if e["event"] == "plan_ready":
            plan, status = e["plan"], dict(e["status"])
        elif e["event"] == "subagent_started":
            status[e["task"]] = "running"
        elif e["event"] == "subagent_finished":
            status[e["task"]] = e["status"]
        elif e["event"] == "verified":
            status.update({i: "failed" for i in e["problems"]})
        elif e["event"] == "repaired":
            status.update({i: "pending" for i in e["tasks"]})
    return plan, status


def published_tab() -> None:
    site, info = STATIC / "site", ROOT / "published"
    if not (site / "index.html").is_file():
        st.info("Nothing is published yet. Build the website, then run: python publish.py")
        return
    names = ["Website", "DAG and team"]
    log = info / "trace.jsonl"
    if log.is_file():
        names.append("Trace")
    tabs = st.tabs(names)
    with tabs[0]:
        show_site(site)
    with tabs[1]:
        plan = json.loads((info / "plan.json").read_text(encoding="utf-8"))
        show_team(plan, {t["id"]: "done" for t in plan["tasks"]})
    if log.is_file():
        with tabs[2]:
            st.code(log_text([json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]), language=None)


def choose_key(settings: Settings) -> bool:
    """Fill settings.api_key. Returns False while a real run is not allowed yet."""
    if LOCAL and settings.api_key:
        return True
    owner_key, password = secret("GROQ_API_KEY"), secret("APP_PASSWORD")
    if owner_key and password:
        code = st.text_input("Access code", type="password", help="Lets you use the owner's Groq quota.")
        if code and hmac.compare_digest(code.encode(), password.encode()):
            settings.api_key = owner_key
            return True
        if code:
            st.error("Wrong access code.")
    settings.api_key = st.text_input("Or use your own Groq API key" if owner_key and password else "Groq API key",
                                     type="password", help="Used for this run only. It is not saved.")
    return bool(settings.api_key)


def build_tab() -> None:
    settings, sid = session_settings()
    mock = st.toggle("Mock mode (no API key)", value=True if not LOCAL else not settings.api_key,
                     help="Replays saved replies to show the pipeline. No LLM is called.")
    allowed = mock or choose_key(settings)
    resume = st.checkbox("Resume the last run", help="Keep the files that already pass the checks")
    request = st.text_area("What should the team build?", DEFAULT_REQUEST, height=150)

    if st.button("Build the website", type="primary", disabled=not allowed):
        lock = run_lock()
        if not lock.acquire(blocking=False):
            st.warning("Another run is in progress. Try again in a few minutes.")
            return
        events, q, outcome = [], queue.Queue(), {}

        def work():
            try:
                outcome["ok"] = run_agent(request, settings, mock, resume, q.put)
            except Exception as e:  # noqa: BLE001
                outcome["error"] = str(e)
            finally:
                lock.release()
                q.put(None)

        threading.Thread(target=work, daemon=True).start()
        graph_box, log_box = st.empty(), st.empty()
        while (event := q.get()) is not None:
            events.append(event)
            plan, status = replay(events)
            if plan:
                graph_box.graphviz_chart(dag_dot(plan, status))
            log_box.code(log_text(events[-12:]), language=None)
        graph_box.empty()
        log_box.empty()
        if outcome.get("ok"):
            shutil.copytree(settings.site_dir, STATIC / "runs" / sid, dirs_exist_ok=True)
        st.session_state["run"] = {"events": events, "mock": mock, "sid": sid, **outcome}

    run = st.session_state.get("run")
    if not run:
        return
    if run.get("error"):
        st.error(run["error"])
    elif run["ok"]:
        st.success("The website passed all checks." + (" (mock mode: saved replies)" if run["mock"] else ""))
    else:
        st.warning("Some tasks still fail. Look at the trace, then run again with Resume.")
    plan, status = replay(run["events"])
    tabs = st.tabs(["New website", "New DAG and team", "New trace"])
    with tabs[0]:
        if run.get("ok"):
            show_site(STATIC / "runs" / run["sid"])
    with tabs[1]:
        if plan:
            show_team(plan, status)
    with tabs[2]:
        st.code(log_text(run["events"]), language=None)


st.title("🧩 DAG Coding Agent")
st.caption("The planner designs the DAG and invents a subagent for each task. The subagents write the website.")
result, build = st.tabs(["Result", "Build a new one"])
with result:
    published_tab()
with build:
    build_tab()
