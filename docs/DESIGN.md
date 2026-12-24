# Design: DAG Coding Agent

## Goal
Turn one coding request into a working website. The team is not fixed: the planner
writes the DAG and one subagent spec per task at runtime.

```mermaid
flowchart LR
  U[User task] --> P[Planner agent]
  P -->|DAG + team spec| S[Scheduler]
  S -->|Send ready tasks| W[Dynamic subagents]
  W -->|results| S
  S -->|a node failed| R[Repair: planner rewrites the spec]
  R --> S
  S -->|all nodes ran| V[Verify + merge]
  V -->|a file is bad| R
  V --> F[Final website]
```

## Parts
| Part | File | Role |
|---|---|---|
| Brief and contract | `site_spec.py` | pages to build, shared class names and JS API |
| Planner | `planner.py` | writes the plan JSON, repairs failed specs |
| Plan schema | `schemas.py` | validates specs, one owner per file, no cycles |
| Graph and scheduler | `graph.py` | LangGraph nodes, `Send` for parallel work |
| Subagent loop | `subagent.py` | prompt, tool actions, tests, retry |
| Tools | `tools.py` | read_file, write_file, edit_file, run_tests |
| Checks | `checks.py` | used by run_tests and by the final verify |
| LLM layer | `llm.py` | Groq, rate limiter, model fallback, mock |
| Trace | `trace.py` | trace.jsonl and trace.md |

## Execution rules
- **deps**: a task is ready only when every dependency is `done`.
- **parallel**: all ready tasks are sent in the same LangGraph step, up to 4 at a time.
- **recover**, three levels:
  1. The subagent sees its failed checks and fixes its file (up to 3 LLM calls).
  2. The planner rewrites the failed node's spec or switches its model (up to 2 repairs). Finished nodes are kept.
  3. `--resume` continues a run that stopped, for example on a daily quota.

## Decisions
- **A shared contract** fixes CSS class names and the JS API before any code is written. That is what lets five pages be built in parallel and still fit together.
- **One owner per file.** Two workers can never overwrite each other, so merge is a tested copy, not conflict resolution.
- **Tools are enforced.** A subagent can only use the tools in its spec and only change its own file.
- **Text action blocks instead of JSON function calls.** A whole HTML file inside a JSON string is easy to escape wrongly.
- **Compact prompts.** Each step sends the task, the contract and a short interface summary of the dependencies, not the full chat history.
- **The runtime tests every file itself.** A worker saying "done" is not enough.

- **Trivial boilerplate is fixed by code.** A missing doctype or viewport tag is added on write, without an LLM call.
- **Native function calls are handled.** gpt-oss may emit one even when no tools are sent, and Groq answers 400. The client reuses the content or asks again in plain text.
- **Three models, three quotas.** The spec names smart or fast; the scheduler may use the backup model when both are busy.

## Limits
- Parallel work moves in waves: the next wave starts when the current one ends.
- The checks are static (structure, links, ids, API names, JS syntax when Node is installed). They do not click through the site, so try it by hand after a real run.
- Login is a browser-only demo. A real site needs a server, hashed passwords and sessions.
