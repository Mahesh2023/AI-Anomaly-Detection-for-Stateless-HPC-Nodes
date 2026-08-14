"""
predictor/llm.py — TinyLlama model loading and query interface.

Provides a thread-safe singleton LLM instance and a ``query()`` function
used by all analysis modules.
"""
from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_MODEL_FILENAME = "tinyllama-1.1b-chat-v1.0.Q4_K_M.gguf"
_MODELS_DIR = Path(__file__).resolve().parent.parent / "models"


def _find_model() -> str:
    """Search for the GGUF model file under the models directory."""
    if _MODELS_DIR.exists():
        matches = list(_MODELS_DIR.rglob(_MODEL_FILENAME))
        if matches:
            return str(matches[0])
    return str(
        _MODELS_DIR
        / "models--TheBloke--TinyLlama-1.1B-Chat-v1.0-GGUF"
        / "snapshots"
        / "52e7645ba7c309695bec7ac98f4f005b139cf465"
        / _MODEL_FILENAME
    )


MODEL_PATH: str | None = None


def _get_model_path() -> str:
    """Return cached MODEL_PATH, running _find_model() on first call."""
    global MODEL_PATH
    if MODEL_PATH is None:
        MODEL_PATH = _find_model()
    return MODEL_PATH

_llm = None
_llm_lock = threading.Lock()


def _get_llm() -> Any | None:
    """Lazy-load the LLM (singleton, thread-safe)."""
    global _llm
    if _llm is None:
        with _llm_lock:
            if _llm is None:
                try:
                    from llama_cpp import Llama
                    logger.info("Loading TinyLlama model...")
                    _llm = Llama(
                        model_path=_get_model_path(),
                        n_ctx=2048,
                        n_threads=8,
                        verbose=False,
                    )
                    logger.info("Model loaded successfully")
                except Exception as e:
                    logger.warning("Failed to load LLM model: %s", e)
                    return None
    return _llm


def _dedup_lines(text: str) -> str:
    """Remove duplicate or near-duplicate lines from LLM output."""
    seen = set()
    out = []
    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped:
            out.append(line)
            continue
        key = stripped.lower()[:80]
        if key not in seen:
            seen.add(key)
            out.append(line)
    return "\n".join(out)


def query(prompt: str, max_tokens: int = 400) -> str:
    """Send a prompt to the LLM and return the response text."""
    llm = _get_llm()
    if llm is None:
        return "[Model not available — install llama-cpp-python and download the model]"

    try:
        messages = [
            {
                "role": "system",
                "content": (
                    "You are a concise HPC cluster analyst. Write SHORT bullet points only. "
                    "Never repeat yourself. Max 5 bullet points. Be specific with node names."
                ),
            },
            {"role": "user", "content": prompt},
        ]
        with _llm_lock:
            result = llm.create_chat_completion(
                messages=messages,
                max_tokens=max_tokens,
                temperature=0.4,
                top_p=0.9,
                repeat_penalty=1.3,
            )
        raw = result["choices"][0]["message"]["content"].strip()
        return _dedup_lines(raw)
    except Exception as e:
        return f"[Prediction error: {e}]"
