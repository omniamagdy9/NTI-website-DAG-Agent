"""One entry point shared by the CLI and the Streamlit app."""
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .config import Settings
from .graph import build_graph
from .llm import GroqLLM, MockLLM
from .trace import Trace


def run_agent(request: str, settings: Settings, mock: bool = False, resume: bool = False, listener=None) -> bool:
    trace = Trace(settings.output_dir, listener)
    llm = MockLLM() if mock else GroqLLM(settings, trace.emit)
    graph = build_graph(settings, llm, trace)
    try:
        state = graph.invoke({"request": request, "resume": resume},
                             {"max_concurrency": settings.max_parallel, "recursion_limit": 60})
        return state["ok"]
    except Exception as e:
        trace.emit("stopped", message=str(e))
        raise
    finally:
        trace.write_report("mock (saved replies, no LLM was called)" if mock else "live Groq models")


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def serve(folder: Path, port: int = 8765) -> tuple[ThreadingHTTPServer, str]:
    """Serve a folder on localhost in the background."""
    folder.mkdir(parents=True, exist_ok=True)
    handler = partial(_Quiet, directory=str(folder))
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    except OSError:  # port already used
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/index.html"
