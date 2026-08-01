from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_DIR = BACKEND_DIR.parent


def _load_local_env() -> None:
    """加载项目根目录 .env，不覆盖调用进程显式设置的环境变量。"""
    env_file = PROJECT_DIR / ".env"
    if not env_file.exists():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_local_env()


@dataclass(frozen=True)
class Settings:
    app_name: str = "智能客服验证平台"
    app_env: str = os.getenv("APP_ENV", "development")
    database_url: str = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{(BACKEND_DIR / 'data' / 'customer_service.db').as_posix()}",
    )
    jwt_secret: str = os.getenv("JWT_SECRET", "development-only-secret-change-me")
    token_ttl_seconds: int = 60 * 60 * 12
    llm_mode: str = os.getenv("LLM_MODE", "mock")
    llm_base_url: str = os.getenv("LLM_BASE_URL", "")
    llm_api_key: str = os.getenv("LLM_API_KEY", "")
    llm_chat_model: str = os.getenv("LLM_CHAT_MODEL", "")
    llm_vision_model: str = os.getenv("LLM_VISION_MODEL", "")
    frontend_origin: str = os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")
    knowledge_dir: Path = BACKEND_DIR / "data" / "knowledge"
    upload_dir: Path = BACKEND_DIR / "uploads"


settings = Settings()
