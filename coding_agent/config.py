"""Settings, read once from the environment / .env file."""
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

SMART = "smart-model"
FAST = "fast-model"
BACKUP = "backup-model"  # never named in a spec, only used when the other two are busy


@dataclass(frozen=True)
class ModelConfig:
    name: str  # real Groq model id
    tpm: int   # tokens per minute allowed for this model


@dataclass
class Settings:
    api_key: str = field(default_factory=lambda: os.getenv("GROQ_API_KEY", "").strip())
    models: dict[str, ModelConfig] = field(default_factory=lambda: {
        SMART: ModelConfig(os.getenv("SMART_MODEL", "openai/gpt-oss-120b"), int(os.getenv("SMART_TPM", "8000"))),
        FAST: ModelConfig(os.getenv("FAST_MODEL", "openai/gpt-oss-20b"), int(os.getenv("FAST_TPM", "8000"))),
        BACKUP: ModelConfig(os.getenv("BACKUP_MODEL", "qwen/qwen3.8-27b"), int(os.getenv("BACKUP_TPM", "8000"))),
    })
    output_dir: Path = ROOT / "output"
    max_parallel: int = 4    # subagents running at the same time
    max_steps: int = 3       # LLM calls one subagent may use for its task
    max_repairs: int = 2     # times the planner may repair the DAG
    max_output_tokens: int = 3500  # reserved from the per-minute limit before every call
    requests_per_minute: int = field(default_factory=lambda: int(os.getenv("GROQ_RPM", "10")))

    @property
    def workspace_dir(self) -> Path:  # where subagents write
        return self.output_dir / "workspace"

    @property
    def site_dir(self) -> Path:       # verified, merged result
        return self.output_dir / "site"
