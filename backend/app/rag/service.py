from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass
from pathlib import Path

from llama_index.core import Document, VectorStoreIndex
from llama_index.core.embeddings import BaseEmbedding
from llama_index.core.node_parser import SentenceSplitter


class HashEmbedding(BaseEmbedding):
    """无需下载模型的确定性 Embedding，仅用于本地流程验证。"""

    dimensions: int = 384

    def _embed(self, text: str) -> list[float]:
        normalized = re.sub(r"\s+", "", text.lower())
        tokens = list(normalized) + [normalized[i : i + 2] for i in range(max(0, len(normalized) - 1))]
        vector = [0.0] * self.dimensions
        for token in tokens:
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            index = int.from_bytes(digest, "big") % self.dimensions
            vector[index] += 1.0
        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]

    def _get_query_embedding(self, query: str) -> list[float]:
        return self._embed(query)

    async def _aget_query_embedding(self, query: str) -> list[float]:
        return self._embed(query)

    def _get_text_embedding(self, text: str) -> list[float]:
        return self._embed(text)


@dataclass
class Citation:
    title: str
    section: str | None
    excerpt: str
    score: float


class KnowledgeService:
    def __init__(self, knowledge_dir: Path) -> None:
        self.knowledge_dir = knowledge_dir
        self.embedding = HashEmbedding(model_name="local-hash-embedding")
        self.index: VectorStoreIndex | None = None

    def initialize(self) -> None:
        # 启动时读取 Markdown 知识文档。
        documents: list[Document] = []
        for path in sorted(self.knowledge_dir.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            documents.append(Document(text=text, metadata={"title": path.stem, "source": path.name}))
        if not documents:
            self.index = None
            return
        # 文档分块并建立向量索引，重叠内容用于减少语义截断。
        splitter = SentenceSplitter(chunk_size=360, chunk_overlap=60)
        self.index = VectorStoreIndex.from_documents(
            documents,
            embed_model=self.embedding,
            transformations=[splitter],
            show_progress=False,
        )

    def retrieve(self, query: str, top_k: int = 3) -> list[Citation]:
        if self.index is None:
            return []
        # 召回相关度最高的资料，并过滤低相关结果。
        retriever = self.index.as_retriever(similarity_top_k=top_k)
        results = retriever.retrieve(query)
        citations: list[Citation] = []
        for result in results:
            text = result.node.get_content().strip()
            score = float(result.score or 0.0)
            if score < 0.08:
                continue
            citations.append(
                Citation(
                    title=str(result.node.metadata.get("title", "知识文档")),
                    section=_find_section(text),
                    excerpt=text[:260],
                    score=round(score, 4),
                )
            )
        return citations


def _find_section(text: str) -> str | None:
    for line in text.splitlines():
        if line.startswith("##"):
            return line.lstrip("# ")
    return None
