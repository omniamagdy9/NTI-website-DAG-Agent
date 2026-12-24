# DAG Coding Agent

A small coding agent that designs its own team. It splits a website into a DAG of tasks, writes a subagent spec for each task at runtime, runs independent tasks in parallel, then tests and merges the result.

The example project is a training website for NTI (National Telecommunication Institute, Egypt) with a landing page, a courses page, login, a student dashboard and an admin dashboard.

Built with LangGraph, Groq and Streamlit.

> This is a student project. The generated website is a demo and is not the official NTI website.

## Live Demo
https://jz5izvcjnhv8bby5uqdjte.streamlit.app/


## How it works

```mermaid
flowchart LR
  U[User task] --> P[Planner agent]
  P -->|DAG + subagent specs| S[Scheduler]
  S -->|ready tasks, in parallel| W[Dynamic subagents]
  W -->|results| S
  S -->|a task failed| R[Repair the spec]
  R --> S
  S -->|all tasks ran| V[Verify + merge]
  V -->|a file has problems| R
  V --> F[Finished website]
```

1. **Plan.** The planner writes the DAG as JSON. The plan is validated: one owner per file, known tools, no cycles.
2. **Run.** The scheduler starts every task whose dependencies are done, up to four at a time.
3. **Test.** Each subagent writes one file, runs the checks and fixes its own mistakes.
4. **Recover.** If a task still fails, the planner rewrites its spec or switches its model. Finished work is kept.
5. **Merge.** All files are checked again together before they become the final site.

Each task gets its own generated subagent, for example:

```json
{
  "name": "auth-worker",
  "system_prompt": "You are a front-end engineer who builds clear, accessible login flows.",
  "tools": ["write_file", "edit_file", "run_tests"],
  "model": "smart-model"
}
```

A subagent can only use the tools in its spec, and can only change the file it owns.

## Screenshots

### The DAG from a real run

![DAG with styles.css and app.js feeding five page tasks](docs/images/dag.png)

The planner created seven tasks in two waves:

| Wave | Tasks | Subagents |
|---|---|---|
| 1 | T1 `styles.css`, T2 `app.js` | `design-worker`, `logic-worker` |
| 2 | T3 `index.html`, T4 `courses.html`, T5 `login.html`, T6 `student.html`, T7 `admin.html` | One `page-worker` per page |

Every page depends on both shared files, so no page starts before they are finished. The pages do not depend on each other, so they can run in parallel. Green means the task passed its checks.

### Landing page

![Landing page with a hero section and track cards](docs/images/landing.png)

The hero has a course search box and a button to browse courses. Below it, cards introduce the training tracks.

![Lower part of the landing page](docs/images/landing-bottom.png)

The page ends with a call to action and a footer that marks the site as a demo. The names, quotes and numbers here are placeholder text written by the model, not real testimonials.

### Courses page

![Course catalog with search, track filter and six course cards](docs/images/courses.png)

Visitors can search by text or filter by track. Each card shows the course title, track, level and hours.

### Admin dashboard

![Admin dashboard with statistics and an enrollment requests table](docs/images/admin.png)

Admins see totals for courses, students and enrollments, and a table of enrollment requests with status, progress and actions.

![Form for adding a course](docs/images/admin-add-course.png)

The form adds a course with a title, track, level, hours, icon and summary.

<!-- Save these two screenshots in docs/images, then remove the comment marks:
### Login

![Login page](docs/images/login.png)

### Student dashboard

![Student dashboard](docs/images/student.png)
-->

## Quick start

You need Python 3.12 or newer. For real runs you also need a [Groq API key](https://console.groq.com/keys). If Node.js is installed, the agent also checks JavaScript syntax.

**Windows (PowerShell)**

```powershell
git clone https://github.com/omniamagdy9/nti-dag-agent.git
cd nti-dag-agent
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

**macOS / Linux**

```bash
git clone https://github.com/omniamagdy9/nti-dag-agent.git
cd nti-dag-agent
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Put your key in `.env`:

```env
GROQ_API_KEY=gsk_your_key_here
```

## Usage

| Command | What it does |
|---|---|
| `python main.py --mock --serve` | Replays saved replies. No API key needed and no LLM is called |
| `python main.py --serve` | Real run with Groq, then opens the site |
| `python main.py --resume --serve` | Keeps the files that already pass and finishes the rest |
| `python main.py --task "..."` | Uses your own description of the website |
| `streamlit run app.py` | Web interface with a live view of the DAG |
| `python theme.py` | Applies a calm color palette without an LLM call |
| `python theme.py --undo` | Restores the original colors |
| `python -m pytest -q` | Runs the tests |

Demo accounts on the generated site, both with the password `demo123`:

- Student: `student@nti.demo`
- Admin: `admin@nti.demo`

## Output

| Path | Content |
|---|---|
| `output/site/` | The finished website |
| `output/plan.json` | The DAG and the generated subagent specs |
| `output/trace.md` | Readable trace: DAG, subagents, execution order |
| `output/trace.jsonl` | Every event, one JSON object per line |
| `output/history/` | Traces of earlier runs |

## Configuration

Set these in `.env`:

| Variable | Default | Purpose |
|---|---|---|
| `SMART_MODEL` | `openai/gpt-oss-120b` | Planner and harder tasks |
| `FAST_MODEL` | `openai/gpt-oss-20b` | Simpler tasks |
| `BACKUP_MODEL` | `qwen/qwen3.8-27b` | Used when the other two are busy |
| `SMART_TPM`, `FAST_TPM`, `BACKUP_TPM` | `8000` | Tokens per minute allowed for each model |
| `GROQ_RPM` | `10` | Requests per minute allowed for each model |

Match the limits to your [Groq account](https://console.groq.com/settings/limits). They have the biggest effect on speed, because most of a run is spent waiting for the rate limit.

To change the pages, the style or the shared contract, edit `coding_agent/site_spec.py`.

## Project structure

```text
app.py                 Streamlit interface
main.py                Command line interface
publish.py             Copies the finished site into the folders that get deployed
theme.py               Changes the colors of the finished site
coding_agent/
  site_spec.py         The brief: pages, style and shared contract
  planner.py           Creates the DAG and repairs failed specs
  schemas.py           Plan models and validation
  graph.py             LangGraph graph and scheduler
  subagent.py          Subagent loop: write, test, fix
  tools.py             read_file, write_file, edit_file, run_tests
  checks.py            Automatic checks for HTML, CSS and JavaScript
  llm.py               Groq client, rate limiter, model fallback, mock
  runner.py            Entry point shared by the CLI and the web interface
  trace.py             Event log and trace report
docs/DESIGN.md         Design decisions
docs/images/           Screenshots used in this README
mock_data/             Hand-written replies for mock mode and tests
tests/                 Tests, no API key needed
```

## Deploy to Streamlit Community Cloud

1. Run `python publish.py` to copy the finished site into `static/site`.
2. Commit and push to GitHub. `.env` is ignored by Git, so your key stays on your computer.
3. On [share.streamlit.io](https://share.streamlit.io), create an app from the repository with `app.py` as the main file.
4. In the advanced settings, choose Python 3.12 and add these secrets:

```toml
GROQ_API_KEY = "gsk_your_key_here"
APP_PASSWORD = "choose-a-long-password"
```

Visitors can open the published site and try mock mode. A real run needs the access code (`APP_PASSWORD`) or the visitor's own Groq key.

## Limitations

- Login and data live in the browser only. A production site needs a server, hashed passwords and real sessions.
- Checks are static. They cover structure, links, element ids and API names, but do not click through the pages.
- Tasks run in waves, so the next wave starts only after the current one ends.
- Results vary between runs because an LLM writes the files.
- Sites built on the deployed app are temporary. Use `publish.py` and push to keep one.
