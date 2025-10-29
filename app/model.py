import os
from typing import Optional
from app.logger_config import get_logger

logger = get_logger("llm")

try:
    from transformers import AutoTokenizer, AutoModelForCausalLM, pipeline, AutoModelForSeq2SeqLM
except Exception:
    AutoTokenizer = None

class LLMService:
    def __init__(self):
        self.model_name = os.getenv("MODEL_NAME", "google/flan-t5-small")  # small, demo-friendly
        self.device = int(os.getenv("CUDA_DEVICE", "-1"))
        self._init_pipeline()

    def _init_pipeline(self):
        try:
            # seq2seq vs causal depending on model
            if "t5" in self.model_name or "flan" in self.model_name:
                self.pipe = pipeline("text2text-generation", model=self.model_name, device=self.device)
            else:
                self.pipe = pipeline("text-generation", model=self.model_name, device=self.device)
            logger.info("Initialized pipeline with model=%s device=%s", self.model_name, self.device)
        except Exception as e:
            logger.exception("Failed init HF pipeline: %s", e)
            raise

    def generate(self, prompt: str, max_tokens: int = 256) -> str:
        # Basic wrapper
        gen = self.pipe(prompt, max_length=max_tokens, do_sample=False)
        if isinstance(gen, list):
            return gen[0].get("generated_text") or gen[0].get("text") or str(gen[0])
        return str(gen)
