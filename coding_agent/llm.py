"""LLM access: Groq with client-side rate limiting, and an offline mock."""
import json
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .config import ROOT, SMART, Settings


class FatalLLMError(RuntimeError):
    """Nothing a retry can fix: bad key, bad model name, daily quota used up."""


NO_MODEL = "No Groq model is available now (daily quota used up). Run again later with Resume to continue from here."


@dataclass
class Reply:
    text: str
    truncated: bool = False
    tokens: int = 0
    model: str = ""


def estimate_tokens(text: str) -> int:
    return int(len(text) / 3.2) + 20  # slightly pessimistic on purpose


class TokenLimiter:
    """Keeps one model under its tokens-per-minute limit (sliding 60s window)."""

    def __init__(self, tpm: int, window: float = 60.0, rpm: int = 1000):
        self.tpm, self.window, self.rpm = tpm, window, rpm
        self.entries: list[list[float]] = []  # [time, tokens]
        self.blocked_until = 0.0
        self.lock = threading.Lock()

    def _wait(self, tokens: int, now: float) -> float:
        self.entries = [e for e in self.entries if now - e[0] < self.window]
        used = sum(e[1] for e in self.entries)
        wait = max(0.0, self.blocked_until - now)
        count = len(self.entries)
        for t, n in self.entries:  # oldest first
            if used + tokens <= self.tpm and count < self.rpm:
                break
            used, count = used - n, count - 1
            wait = max(wait, t + self.window - now)
        return wait

    def wait_time(self, tokens: int) -> float:
        with self.lock:
            return self._wait(tokens, time.monotonic())

    def try_acquire(self, tokens: int) -> list[float] | None:
        with self.lock:
            now = time.monotonic()
            if self._wait(tokens, now) > 0:
                return None
            entry = [now, tokens]
            self.entries.append(entry)
            return entry

    def acquire(self, tokens: int) -> list[float]:
        while (entry := self.try_acquire(tokens)) is None:
            time.sleep(min(max(self.wait_time(tokens), 0.01), 1.0))
        return entry

    def block(self, seconds: float) -> None:
        with self.lock:
            self.blocked_until = max(self.blocked_until, time.monotonic() + seconds)


def parse_retry_seconds(message: str) -> float:
    """'Please try again in 1m12.5s' -> 72.5"""
    m = re.search(r"try again in (?:(\d+)h)?(?:(\d+)m(?!s))?(?:([\d.]+)s)?", message)
    if not m or not any(m.groups()):
        return 20.0
    h, mins, s = (float(x or 0) for x in m.groups())
    return h * 3600 + mins * 60 + s


def other_model_for(alias: str, models: dict, exhausted: set[str]) -> str:
    return next((a for a in models if a != alias and a not in exhausted), alias)


def salvage_function_call(body) -> str | None:
    """gpt-oss sometimes emits a native function call although no tools were sent.

    Groq then answers 400 but includes the text, so reuse it when it is complete.
    """
    raw = ((body or {}).get("error") or {}).get("failed_generation") if isinstance(body, dict) else None
    if not isinstance(raw, str):
        return None
    if "</action>" in raw:
        return raw
    try:
        call = json.loads(raw)
        args = call["arguments"]
        args = json.loads(args) if isinstance(args, str) else args
        name, path = call["name"].split(".")[-1], args["path"]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    content = args.get("content") or args.get("body") or ""
    if name not in ("read_file", "write_file", "edit_file", "run_tests") or not isinstance(content, str):
        return None
    if name in ("write_file", "edit_file") and not content:
        return None
    return f'<action name="{name}" path="{path}">\n{content}\n</action>'


class GroqLLM:
    def __init__(self, settings: Settings, emit):
        if not settings.api_key:
            raise FatalLLMError("GROQ_API_KEY is empty. Copy .env.example to .env and add your key, or use --mock.")
        self.s, self.emit = settings, emit
        self.limiters = {alias: TokenLimiter(m.tpm, rpm=settings.requests_per_minute) for alias, m in settings.models.items()}
        self.exhausted: set[str] = set()

    def output_budget(self, alias: str, prompt: str, max_output: int | None = None) -> int:
        return min(max_output or self.s.max_output_tokens, self.limiters[alias].tpm - estimate_tokens(prompt) - 200)

    def _route(self, alias: str, prompt: str, max_output: int | None) -> str:
        """Use the model from the spec unless it is unavailable or another one is much sooner."""
        def wait(a: str) -> float:
            return self.limiters[a].wait_time(estimate_tokens(prompt) + self.output_budget(a, prompt, max_output))

        free = [a for a in self.s.models if a not in self.exhausted]
        best = min(free, key=wait)
        return alias if alias in free and wait(alias) <= wait(best) + 5 else best

    def _reserve(self, alias: str, prompt: str, max_output: int | None, tag: str):
        """Wait for a free slot. The model is chosen again on every try, so a
        waiting task takes whichever model frees up first."""
        announced = False
        while True:
            if len(self.exhausted) == len(self.s.models):
                raise FatalLLMError(NO_MODEL)
            chosen = self._route(alias, prompt, max_output)
            limiter = self.limiters[chosen]
            budget = self.output_budget(chosen, prompt, max_output)
            if budget < 800:
                raise RuntimeError(f"prompt too large for the {limiter.tpm} tokens/minute limit")
            need = estimate_tokens(prompt) + budget
            if entry := limiter.try_acquire(need):
                if chosen != alias:
                    self.emit("rerouted", tag=tag, wanted=alias, used=chosen)
                return chosen, budget, entry
            wait = limiter.wait_time(need)
            if wait > 2 and not announced:
                self.emit("waiting", tag=tag, model=chosen, seconds=round(wait))
                announced = True
            time.sleep(min(max(wait, 0.01), 0.5))

    def complete(self, system: str, user: str, alias: str, tag: str, max_output: int | None = None) -> Reply:
        import groq
        from langchain_groq import ChatGroq

        bad_calls = 0
        for _ in range(12):
            prompt = system + user
            chosen, budget, entry = self._reserve(alias, prompt, max_output, tag)
            model, limiter = self.s.models[chosen], self.limiters[chosen]
            need = estimate_tokens(prompt) + budget

            extra = {}
            if "gpt-oss" in model.name:
                extra = {"reasoning_effort": "low"}
            elif "qwen" in model.name:
                extra = {"reasoning_effort": "none"}
            chat = ChatGroq(model=model.name, api_key=self.s.api_key, temperature=0.3,
                            max_tokens=budget, max_retries=0, timeout=120, **extra)
            try:
                msg = chat.invoke([("system", system), ("human", user)])
            except groq.RateLimitError as e:
                entry[1] = 0
                text, seconds = str(e), parse_retry_seconds(str(e))
                self.emit("rate_limited", tag=tag, model=chosen, message=f"{model.name}: {text[:260]}")
                if "per day" in text or seconds > 150:
                    self.exhausted.add(chosen)
                    self.emit("quota", model=chosen, message="daily limit reached")
                else:
                    limiter.block(seconds + 1)
                continue
            except groq.BadRequestError as e:
                entry[1] = estimate_tokens(prompt) + 500
                if "tool_use_failed" in str(e) or "called a tool" in str(e):
                    saved = salvage_function_call(e.body)
                    self.emit("function_call", tag=tag, message=f"{tag}: the model tried a native function call, "
                              + ("reused its content" if saved else "asking again in plain text"))
                    if saved:
                        return Reply(saved, False, 0, chosen)
                    bad_calls += 1
                    if bad_calls > 3:
                        raise
                    if bad_calls == 1:
                        user += "\n\nIMPORTANT: reply with plain text <action ...> blocks only. Do not make a function call."
                    alias = other_model_for(chosen, self.s.models, self.exhausted)
                else:  # this model does not accept the request: stop using it in this run
                    self.exhausted.add(chosen)
                    self.emit("model_disabled", model=chosen, message=f"{model.name}: {str(e)[:260]}")
                continue
            except (groq.AuthenticationError, groq.PermissionDeniedError) as e:
                raise FatalLLMError(f"Groq refused the API key: {e}") from e
            except groq.NotFoundError as e:
                entry[1] = 0
                if len(self.exhausted) + 1 < len(self.s.models):
                    self.exhausted.add(chosen)
                    self.emit("model_disabled", model=chosen, message=f"{model.name} is not available")
                    continue
                raise FatalLLMError(f"Model {model.name} is not available. Change it in .env. ({e})") from e
            except groq.APIStatusError as e:
                entry[1] = 0
                if e.status_code == 413:  # the account's real limit is lower than configured
                    limiter.tpm = int(limiter.tpm * 0.75)
                    continue
                if e.status_code >= 500:
                    limiter.block(5)
                    continue
                raise
            except groq.APIConnectionError:
                entry[1] = 0
                limiter.block(5)
                continue

            usage = msg.usage_metadata or {}
            used = usage.get("total_tokens", need)
            entry[1] = used
            text = msg.content if isinstance(msg.content, str) else "".join(
                p.get("text", "") for p in msg.content if isinstance(p, dict))
            return Reply(text, msg.response_metadata.get("finish_reason") == "length", used, chosen)
        raise RuntimeError("Groq kept failing after 12 tries")


class MockLLM:
    """Replays saved replies from mock_data/ so the pipeline runs with no key.

    It breaks login.html on purpose the first time, to show the recovery path.
    """

    def __init__(self, delay: float = 0.6, break_first: str | None = "login.html"):
        self.dir: Path = ROOT / "mock_data"
        self.delay, self.break_first = delay, break_first

    def output_budget(self, alias: str, prompt: str, max_output: int | None = None) -> int:
        return 6000

    def complete(self, system: str, user: str, alias: str, tag: str, max_output: int | None = None) -> Reply:
        time.sleep(self.delay)
        if tag == "planner":
            return Reply((self.dir / "plan.json").read_text(encoding="utf-8"), model=SMART)
        if tag == "repair":
            return Reply('{"repairs": []}', model=SMART)
        text = (self.dir / "site" / tag).read_text(encoding="utf-8")
        if tag == self.break_first:
            self.break_first = None
            text = text.replace('id="login-form"', 'id="signin"')
        return Reply(f'<action name="write_file" path="{tag}">\n{text}\n</action>\n'
                     f'<action name="run_tests" path="{tag}"></action>', model=alias)
