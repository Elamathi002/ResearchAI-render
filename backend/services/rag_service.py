import hashlib
import math
import re
from typing import Any

import chromadb

from backend.core.config import get_settings
from backend.services.llama_service import LlamaConfigError, LlamaError, llama_service


def _lexical_embed(text: str, dims: int = 256) -> list[float]:
    """Deterministic local n-gram vector fallback when Llama embedding endpoint is not configured."""
    vec = [0.0] * dims
    tokens = re.findall(r"[a-z0-9]{2,}", text.lower())
    if not tokens:
        return vec
    for tok in tokens:
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=4).digest()
        idx = int.from_bytes(digest, "little") % dims
        vec[idx] += 1.0
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [v / norm for v in vec]
    return vec


class RAGService:
    def __init__(self) -> None:
        self._client = None

    def _get_client(self):
        settings = get_settings()
        if self._client is None:
            self._client = chromadb.PersistentClient(path=str(settings.chroma_path))
        return self._client

    def reset_client(self) -> None:
        self._client = None

    def _collection_name(self, user_id: str, space: str) -> str:
        safe_id = re.sub(r"[^a-zA-Z0-9_]", "_", user_id)
        return f"u_{safe_id}_{space}"[:63]

    async def _embed_batch(self, texts: list[str]) -> tuple[list[list[float]], str]:
        if llama_service.is_configured():
            try:
                return await llama_service.embed_texts(texts)
            except (LlamaConfigError, LlamaError):
                pass
        return [_lexical_embed(t) for t in texts], "lexical"

    async def index_document_chunks(
        self,
        *,
        user_id: str,
        document_id: str,
        document_title: str,
        chunks: list[dict[str, Any]],
    ) -> tuple[int, str]:
        if not chunks:
            return 0, "none"

        texts = [c["text"] for c in chunks]
        embeddings, space = await self._embed_batch(texts)

        client = self._get_client()
        collection = client.get_or_create_collection(
            name=self._collection_name(user_id, space),
            metadata={"hnsw:space": "cosine"},
        )

        ids = [f"{document_id}_p{c['page']}_c{c['chunk_index']}" for c in chunks]
        metadatas = [
            {
                "user_id": user_id,
                "document_id": document_id,
                "title": document_title[:200],
                "page": int(c["page"]),
                "chunk_index": int(c["chunk_index"]),
            }
            for c in chunks
        ]
        collection.upsert(ids=ids, embeddings=embeddings, documents=texts, metadatas=metadatas)
        return len(chunks), space

    async def query_documents(
        self,
        *,
        user_id: str,
        query: str,
        document_ids: list[str] | None = None,
        top_k: int | None = None,
    ) -> list[dict[str, Any]]:
        settings = get_settings()
        k = top_k or settings.rag_top_k
        client = self._get_client()

        query_vecs, preferred_space = await self._embed_batch([query])
        spaces_to_check = [preferred_space] + (["lexical"] if preferred_space != "lexical" else ["llama"])

        results_list: list[dict[str, Any]] = []
        for space in spaces_to_check:
            col_name = self._collection_name(user_id, space)
            try:
                collection = client.get_collection(name=col_name)
            except Exception:
                continue

            if collection.count() == 0:
                continue

            q_vec = query_vecs[0] if space == preferred_space else _lexical_embed(query)
            where_filter: dict[str, Any] = {"user_id": user_id}
            if document_ids:
                where_filter = {
                    "$and": [
                        {"user_id": user_id},
                        {"document_id": {"$in": document_ids}},
                    ]
                }

            try:
                res = collection.query(
                    query_embeddings=[q_vec],
                    n_results=min(k, collection.count()),
                    where=where_filter,
                )
            except Exception:
                continue

            docs = (res.get("documents") or [[]])[0]
            metas = (res.get("metadatas") or [[]])[0]
            dists = (res.get("distances") or [[]])[0]
            for text, meta, dist in zip(docs, metas, dists):
                if meta.get("user_id") != user_id:
                    continue
                results_list.append(
                    {
                        "document_id": meta.get("document_id"),
                        "title": meta.get("title"),
                        "page": meta.get("page"),
                        "chunk_index": meta.get("chunk_index"),
                        "text": text,
                        "score": round(max(0.0, 1.0 - float(dist or 0.0)), 4),
                    }
                )
            if results_list:
                break

        results_list.sort(key=lambda item: item["score"], reverse=True)
        return results_list[:k]

    def delete_document_vectors(self, *, user_id: str, document_id: str) -> None:
        client = self._get_client()
        for space in ("llama", "lexical"):
            try:
                collection = client.get_collection(name=self._collection_name(user_id, space))
                collection.delete(where={"document_id": document_id})
            except Exception:
                continue


rag_service = RAGService()
