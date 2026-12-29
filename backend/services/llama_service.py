import asyncio
from collections.abc import AsyncGenerator
import json
import math
import os
import re
from typing import Any

import httpx

from backend.core.config import get_settings

PROVIDER_DEFAULT_BASE_URLS: dict[str, str] = {
    "openai": "https://api.openai.com/v1",
    "groq": "https://api.groq.com/openai/v1",
    "together": "https://api.together.xyz/v1",
}

PROVIDER_DEFAULT_MODELS: dict[str, str] = {
    "openai": "gpt-4o-mini",
    "llama": "llama3.1:8b",
    "ollama": "llama3.1:8b",
    "groq": "llama-3.3-70b-versatile",
    "together": "meta-llama/Llama-3.3-70B-Instruct-Turbo",
    "openai_compatible": "llama3.1:8b",
}

PROVIDER_DEFAULT_EMBEDDING_MODELS: dict[str, str] = {
    "openai": "text-embedding-3-small",
    "llama": "nomic-embed-text",
    "ollama": "nomic-embed-text",
    "groq": "nomic-embed-text",
    "together": "BAAI/bge-large-en-v1.5",
    "openai_compatible": "nomic-embed-text",
}

_PLACEHOLDER_VALUES = {
    "",
    "none",
    "your_llama_base_url",
    "your_llm_base_url",
    "your_llama_api_key",
    "your_llama_api_key_here",
    "your_llm_api_key",
    "your_llm_api_key_here",
}


class LlamaError(Exception):
    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class LlamaConfigError(LlamaError):
    def __init__(self, message: str | None = None) -> None:
        super().__init__(
            message
            or (
                "LLM provider is not configured. Set LLM_PROVIDER / LLM_BASE_URL "
                "(or LLAMA_BASE_URL, e.g. http://localhost:11434/v1 for Ollama) and LLM_MODEL "
                "in your .env file to enable AI responses."
            ),
            status_code=503,
        )


def _extract_json_object(raw: str) -> dict[str, Any]:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.DOTALL).strip()
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else {"data": parsed}
    except json.JSONDecodeError:
        pass

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            parsed = json.loads(cleaned[start : end + 1])
            return parsed if isinstance(parsed, dict) else {"data": parsed}
        except json.JSONDecodeError:
            pass

    raise LlamaError("LLM service returned malformed structured JSON.", status_code=502)


class LLMService:
    """Modular OpenAI-compatible LLM client supporting Llama (Ollama/vLLM), OpenAI, Groq, Together, etc."""

    def __init__(self, timeout: float | None = None) -> None:
        self._timeout_override = timeout

    def _timeout(self) -> float:
        if self._timeout_override is not None:
            return self._timeout_override
        return float(get_settings().llm_timeout_seconds)

    def _provider(self) -> str:
        return (get_settings().llm_provider or "llama").strip().lower()

    def _resolved_base_url(self) -> str:
        settings = get_settings()
        explicit = ""
        env_alias_was_set = False
        for env_name in ("LLM_BASE_URL", "LLAMA_BASE_URL"):
            if env_name in os.environ:
                env_alias_was_set = True
                env_value = (os.environ.get(env_name) or "").strip().rstrip("/")
                if env_value:
                    explicit = env_value
                    break
        if not explicit and not env_alias_was_set:
            explicit = (settings.llm_base_url or "").strip().rstrip("/")
        if explicit and explicit.lower() not in _PLACEHOLDER_VALUES:
            return explicit
        provider = self._provider()
        if provider == "openai":
            return PROVIDER_DEFAULT_BASE_URLS["openai"]
        if provider in PROVIDER_DEFAULT_BASE_URLS and (settings.llm_api_key or "").strip():
            return PROVIDER_DEFAULT_BASE_URLS[provider]
        return ""

    def _resolved_model(self, model: str | None = None) -> str:
        if model and model.strip():
            return model.strip()
        settings = get_settings()
        for env_name in ("LLM_MODEL", "LLAMA_MODEL"):
            env_value = (os.environ.get(env_name) or "").strip()
            if env_name in os.environ and env_value:
                return env_value
        configured = (settings.llm_model or "").strip()
        if configured:
            return configured
        return PROVIDER_DEFAULT_MODELS.get(self._provider(), "llama3.1:8b")

    def _resolved_embedding_model(self) -> str:
        settings = get_settings()
        configured = (settings.llm_embedding_model or "").strip()
        if configured:
            return configured
        return PROVIDER_DEFAULT_EMBEDDING_MODELS.get(self._provider(), "nomic-embed-text")

    def _get_api_key(self) -> str:
        env_alias_was_set = False
        for env_name in ("LLM_API_KEY", "LLAMA_API_KEY"):
            if env_name in os.environ:
                env_alias_was_set = True
                raw = (os.environ.get(env_name) or "").strip()
                if raw and raw.lower() not in _PLACEHOLDER_VALUES:
                    return raw
        if env_alias_was_set:
            return ""
        raw = (get_settings().llm_api_key or "").strip()
        if raw.lower() in _PLACEHOLDER_VALUES:
            return ""
        return raw

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        api_key = self._get_api_key()
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return headers

    def provider_metadata(self) -> dict[str, Any]:
        return {
            "provider": self._provider(),
            "configured": self.is_configured(),
            "base_url_configured": bool(self._resolved_base_url()),
            "api_key_configured": bool(self._get_api_key()),
            "model": self._resolved_model(),
            "embedding_model": self._resolved_embedding_model(),
        }

    def is_configured(self) -> bool:
        provider = self._provider()
        base = self._resolved_base_url()
        if not base:
            return False
        if provider == "openai" and not self._get_api_key():
            return False
        return True

    def _require_endpoint(self) -> str:
        provider = self._provider()
        base = self._resolved_base_url()
        if not base:
            raise LlamaConfigError(
                "LLAMA_BASE_URL / LLM_BASE_URL is not configured. Set LLM_BASE_URL "
                "(e.g. http://localhost:11434/v1 for Ollama, or a Groq/Together/vLLM/OpenAI URL) in .env."
            )
        if provider == "openai" and not self._get_api_key():
            raise LlamaConfigError("LLM_API_KEY is required when LLM_PROVIDER=openai.")
        return base

    def _build_messages(
        self,
        prompt: str,
        *,
        system_instruction: str | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> list[dict[str, str]]:
        messages: list[dict[str, str]] = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        for turn in history or []:
            role = "assistant" if turn.get("role") == "assistant" else "user"
            text = (turn.get("content") or "").strip()
            if text:
                messages.append({"role": role, "content": text})
        messages.append({"role": "user", "content": prompt})
        return messages

    def _raise_for_status(self, response: httpx.Response, *, target_model: str, url: str) -> None:
        if response.status_code in (401, 403):
            raise LlamaError(
                "LLM API authentication failed. Verify your LLM_API_KEY / LLAMA_API_KEY configuration.",
                status_code=502,
            )
        if response.status_code == 404:
            raise LlamaError(
                f"LLM model '{target_model}' or endpoint '{url}' was not found. Verify the model is available.",
                status_code=502,
            )
        if response.status_code == 429:
            raise LlamaError(
                "LLM API rate limit reached. Please wait a moment and try again.",
                status_code=429,
            )
        if response.status_code >= 400:
            raise LlamaError(
                f"LLM service returned an upstream error (HTTP {response.status_code}).",
                status_code=502,
            )

    async def generate_text(
        self,
        prompt: str,
        *,
        system_instruction: str | None = None,
        history: list[dict[str, str]] | None = None,
        temperature: float = 0.2,
        response_mime_type: str | None = None,
        model: str | None = None,
    ) -> str:
        base_url = self._require_endpoint()
        target_model = self._resolved_model(model)
        messages = self._build_messages(
            prompt,
            system_instruction=system_instruction,
            history=history,
        )
        body: dict[str, Any] = {
            "model": target_model,
            "messages": messages,
            "temperature": temperature,
            "stream": False,
        }
        if response_mime_type == "application/json":
            body["response_format"] = {"type": "json_object"}

        url = f"{base_url}/chat/completions"
        max_retries = max(0, int(get_settings().llm_max_retries))
        last_exc: Exception | None = None
        response: httpx.Response | None = None

        for attempt in range(max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=self._timeout()) as client:
                    response = await client.post(url, headers=self._headers(), json=body)
            except httpx.RequestError as exc:
                last_exc = exc
                if attempt < max_retries:
                    await asyncio.sleep(0.5 * (2**attempt))
                    continue
                raise LlamaError(
                    f"Unable to reach the {self._provider()} LLM service at {base_url}. Ensure the endpoint is running.",
                    status_code=502,
                ) from exc

            if response.status_code in (429, 502, 503, 504) and attempt < max_retries:
                await asyncio.sleep(0.5 * (2**attempt))
                continue
            break

        if response is None:
            raise LlamaError("No response received from LLM service.", status_code=502) from last_exc

        self._raise_for_status(response, target_model=target_model, url=url)

        try:
            data = response.json()
            choices = data.get("choices") or []
            if not choices:
                raise LlamaError("LLM service returned no response choices.", status_code=502)
            message = choices[0].get("message") or {}
            text = str(message.get("content") or "").strip()
            if not text:
                raise LlamaError("LLM service returned an empty response.", status_code=502)
            return text
        except LlamaError:
            raise
        except Exception as exc:
            raise LlamaError("Failed to parse LLM response payload.", status_code=502) from exc

    async def stream_text(
        self,
        prompt: str,
        *,
        system_instruction: str | None = None,
        history: list[dict[str, str]] | None = None,
        temperature: float = 0.2,
        model: str | None = None,
    ) -> AsyncGenerator[str, None]:
        """Yield incremental text chunks from OpenAI-compatible SSE streaming endpoints."""
        base_url = self._require_endpoint()
        target_model = self._resolved_model(model)
        body: dict[str, Any] = {
            "model": target_model,
            "messages": self._build_messages(
                prompt,
                system_instruction=system_instruction,
                history=history,
            ),
            "temperature": temperature,
            "stream": True,
        }
        url = f"{base_url}/chat/completions"
        try:
            async with httpx.AsyncClient(timeout=self._timeout()) as client:
                async with client.stream("POST", url, headers=self._headers(), json=body) as response:
                    if response.status_code >= 400:
                        self._raise_for_status(response, target_model=target_model, url=url)
                    async for line in response.aiter_lines():
                        stripped = line.strip()
                        if not stripped.startswith("data:"):
                            continue
                        data_str = stripped[5:].strip()
                        if data_str == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue
                        choices = chunk.get("choices") or []
                        if not choices:
                            continue
                        delta = (choices[0].get("delta") or {}).get("content")
                        if delta:
                            yield str(delta)
        except httpx.RequestError as exc:
            raise LlamaError(
                f"Unable to stream from the {self._provider()} LLM service at {base_url}.",
                status_code=502,
            ) from exc

    async def generate_json(
        self,
        prompt: str,
        *,
        system_instruction: str | None = None,
        temperature: float = 0.15,
    ) -> dict[str, Any]:
        json_instruction = (
            (system_instruction + " " if system_instruction else "")
            + "Respond with ONLY a single valid JSON object and no surrounding markdown or commentary."
        )
        raw = await self.generate_text(
            prompt,
            system_instruction=json_instruction,
            temperature=temperature,
            response_mime_type="application/json",
        )
        return _extract_json_object(raw)

    async def embed_texts(self, texts: list[str]) -> tuple[list[list[float]], str]:
        """Generate embeddings via the configured OpenAI-compatible provider endpoint."""
        base_url = self._require_endpoint()
        model = self._resolved_embedding_model()
        if not model:
            raise LlamaConfigError("LLM_EMBEDDING_MODEL is not configured.")

        url = f"{base_url}/embeddings"
        payload = {
            "model": model,
            "input": [text[:8000] for text in texts],
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout()) as client:
                response = await client.post(url, headers=self._headers(), json=payload)
        except httpx.RequestError as exc:
            raise LlamaError("Failed to reach LLM embedding endpoint.", status_code=502) from exc

        if response.status_code >= 400:
            raise LlamaError(
                f"LLM embedding service error (HTTP {response.status_code}).",
                status_code=502,
            )

        data = response.json()
        items = data.get("data") or []
        embeddings = [item["embedding"] for item in items if isinstance(item, dict) and "embedding" in item]
        if len(embeddings) != len(texts):
            raise LlamaError("LLM embedding count mismatch.", status_code=502)
        return embeddings, "llama"

    async def test_connection(self) -> dict[str, Any]:
        """Execute a live minimal completion against the configured LLM endpoint."""
        meta = self.provider_metadata()
        if not meta["configured"]:
            return {
                **meta,
                "ok": False,
                "error": "LLM provider is not configured.",
            }
        reply = await self.generate_text(
            "Respond with the single word: OK",
            system_instruction="Connectivity check.",
            temperature=0.0,
        )
        return {
            **meta,
            "ok": True,
            "reply_preview": reply[:80],
        }


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (norm_a * norm_b)))


LlamaService = LLMService
llama_service = LLMService()
