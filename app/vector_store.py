from typing import List, Dict
from pathlib import Path
import numpy as np
import json
import faiss
from app.logger_config import get_logger

logger = get_logger("vector_store")


class VectorStore:
    def __init__(self, emb_service, persist_path: str = "data/index.json"):
        self.emb = emb_service
        self.persist_path = Path(persist_path)
        self.docs = []
        self.index = None

        if self.persist_path.exists():
            try:
                self._load()
            except Exception as e:
                logger.warning("Failed loading persisted index: %s", e)

        # Build FAISS index lazily if possible
        self._build_index_if_possible()

    def add_documents(self, docs: List[Dict]):
        """docs: [{'id':str,'text':str,'metadata':{}}]"""
        texts = [d["text"] for d in docs]
        embeds = self.emb.embed(texts).astype(np.float32)
        for d, e in zip(docs, embeds):
            d["embedding"] = e.tolist()
            self.docs.append(d)

        self._save()
        self._build_index_if_possible()

    def _ensure_embeddings(self):
        """If any document is missing 'embedding', generate it."""
        missing = [d for d in self.docs if "embedding" not in d or d["embedding"] is None]
        if not missing:
            return

        logger.info("🧩 %d documents missing embeddings — generating now...", len(missing))
        texts = [d["text"] for d in missing]
        embeds = self.emb.embed(texts).astype(np.float32)
        for d, e in zip(missing, embeds):
            d["embedding"] = e.tolist()

        self._save()

    def _build_index_if_possible(self):
        """Build FAISS index if embeddings exist, otherwise generate them."""
        if not self.docs:
            logger.info("No documents found; index will not be built.")
            return

        # Ensure embeddings exist before building index
        if "embedding" not in self.docs[0] or self.docs[0]["embedding"] is None:
            self._ensure_embeddings()

        if "embedding" not in self.docs[0] or self.docs[0]["embedding"] is None:
            logger.warning("Embeddings still missing; skipping FAISS index build.")
            return

        try:
            dim = len(self.docs[0]["embedding"])
            xb = np.array([d["embedding"] for d in self.docs], dtype=np.float32)
            faiss.normalize_L2(xb)
            idx = faiss.IndexFlatIP(dim)
            idx.add(xb)
            self.index = idx
            logger.info("Built FAISS index with %d vectors (dim=%d)", xb.shape[0], dim)
        except Exception as e:
            logger.error("Failed to build FAISS index: %s", e)

    def search(self, query: str, top_k: int = 3):
        q_emb = self.emb.embed_single(query).astype(np.float32)

        if self.index is not None:
            v = q_emb.reshape(1, -1)
            faiss.normalize_L2(v)
            D, I = self.index.search(v, top_k)
            results = []
            for idx in I[0]:
                if 0 <= idx < len(self.docs):
                    results.append(self.docs[idx])
            return results

        # Fallback linear scan
        logger.warning("Using linear scan — FAISS index not available.")
        sims = []
        qn = q_emb / (np.linalg.norm(q_emb) + 1e-12)
        for d in self.docs:
            if "embedding" not in d or d["embedding"] is None:
                continue
            vec = np.array(d["embedding"], dtype=np.float32)
            vn = vec / (np.linalg.norm(vec) + 1e-12)
            sim = float(np.dot(qn, vn))
            sims.append((sim, d))
        sims.sort(key=lambda x: x[0], reverse=True)
        return [d for _, d in sims[:top_k]]

    def _save(self):
        data = [
            {
                "id": d["id"],
                "text": d["text"],
                "metadata": d.get("metadata", {}),
                "embedding": d.get("embedding"),
            }
            for d in self.docs
        ]
        self.persist_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.persist_path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        logger.info("Saved %d documents to %s", len(self.docs), self.persist_path)

    def _load(self):
        with open(self.persist_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)

        # Handle backward compatibility: compute embeddings if missing
        if data and "embedding" not in data[0]:
            logger.info("Loaded raw documents without embeddings — computing now...")
            texts = [d["text"] for d in data]
            embeds = self.emb.embed(texts).astype(np.float32)
            for d, e in zip(data, embeds):
                d["embedding"] = e.tolist()
            self._save()

        self.docs = data
        logger.info("Loaded %d documents from %s", len(self.docs), self.persist_path)
