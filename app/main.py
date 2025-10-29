from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from app.embeddings import EmbeddingService
from app.vector_store import VectorStore
from app.model import LLMService
from app.guard import Guard
from app.logger_config import get_logger

logger = get_logger("app")
app = FastAPI(title="RAG Microservice")

class QueryRequest(BaseModel):
    question: str
    top_k: int = 3
    use_fallback_model: bool = False

emb_service = EmbeddingService()
vector_store = VectorStore(emb_service)
llm_service = LLMService()
guard = Guard()

@app.post("/query")
async def query(req: QueryRequest):
    q = req.question.strip()
    if not q:
        raise HTTPException(status_code=400, detail="Empty question")

    # Guarding: analyze prompt
    flagged, reasons = guard.check_prompt(q)
    if flagged:
        logger.warning("FLAGGED_PROMPT: %s | reasons=%s", q, reasons)
        guard.log_flag(q, reasons)
        raise HTTPException(status_code=403, detail={"error": "prompt flagged", "reasons": reasons})

    # retrieve context
    docs = vector_store.search(q, top_k=req.top_k)

    # build prompt/context augmentation (safe)
    context_text = "\n\n---\n\n".join([
        f"Title: {d.get('metadata', {}).get('title', '')}\n{d.get('text', '')}"
        for d in docs
    ])

    augmented_prompt = (
        f"You are an assistant. Answer concisely using only the context below. "
        f"If the answer is not in the context, say you don't know.\n\n"
        f"CONTEXT:\n{context_text}\n\nQUESTION: {q}"
    )

    try:
        resp = llm_service.generate(augmented_prompt, max_tokens=256)
    except Exception as e:
        logger.exception("LLM generation failed")
        raise HTTPException(status_code=500, detail="LLM generation error")

    resp_flagged, resp_reasons = guard.check_response(resp)
    if resp_flagged:
        logger.warning("FLAGGED_RESPONSE: reasons=%s", resp_reasons)
        guard.log_flag_response(q, resp, resp_reasons)
        raise HTTPException(status_code=500, detail={"error": "model produced unsafe response", "reasons": resp_reasons})

    return {
        "answer": resp,
        "source_count": len(docs),
        "sources": [d.get("metadata", {}) for d in docs],
    }
