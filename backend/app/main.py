from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.routes import build_router
from .core.config import settings
from .llm.gateway import ModelGateway
from .rag.service import KnowledgeService
from .seed import initialize_database


knowledge_service = KnowledgeService(settings.knowledge_dir)
model_gateway = ModelGateway()


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    initialize_database()
    knowledge_service.initialize()
    yield


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="基于 LangGraph 与 LlamaIndex 的可验证智能客服 MVP",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(build_router(knowledge_service, model_gateway))


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "llm_mode": settings.llm_mode, "rag": "llamaindex"}

