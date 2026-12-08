"""Module khởi tạo LLM theo định hướng Local-First AI (Ollama là bộ não chính mặc định)."""

from __future__ import annotations

import logging
import re
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from langchain_groq import ChatGroq
from langchain_ollama import ChatOllama

from app.config import settings

logger = logging.getLogger(__name__)

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL | re.IGNORECASE)


def clean_model_output(text: str) -> str:
    """Loại bỏ thẻ suy nghĩ nội bộ <think>...</think> (nếu model như Qwen3 sinh ra)."""
    return _THINK_BLOCK_RE.sub("", text).strip()


def get_ollama_llm(
    temperature: float = 0.2,
    model: str | None = None,
    base_url: str | None = None,
    num_ctx: int | None = None,
    reasoning: bool | None = False,
) -> ChatOllama:
    """
    Khởi tạo LLM chạy 100% cục bộ qua Ollama (nằm gọn trong 4GB VRAM).
    Mặc định tắt reasoning dài dòng (reasoning=False) với dòng Qwen3 để phản hồi nhanh và gọn cho Agent/RAG.
    """
    chosen_model = model or settings.ollama_model
    kwargs: dict[str, Any] = {
        "model": chosen_model,
        "base_url": base_url or settings.ollama_base_url,
        "temperature": temperature,
        "num_ctx": num_ctx or settings.ollama_num_ctx,
    }
    if reasoning is not None and chosen_model.lower().startswith("qwen3"):
        kwargs["reasoning"] = reasoning
    return ChatOllama(**kwargs)


def get_groq_llm(
    temperature: float = 0.2,
    api_key: str | None = None,
    model: str | None = None,
    timeout: int | None = None,
) -> ChatGroq:
    """Khởi tạo LLM Cloud qua Groq (chế độ tùy chọn / đối chứng benchmark)."""
    return ChatGroq(
        api_key=api_key or settings.groq_api_key,
        model=model or settings.groq_model,
        temperature=temperature,
        timeout=timeout or settings.groq_timeout,
        max_retries=1,
    )


def get_primary_chat_model(
    temperature: float = 0.2,
    mode: str | None = None,
    ollama_model: str | None = None,
) -> BaseChatModel:
    """Trả về BaseChatModel chính (hỗ trợ .bind_tools() trực tiếp cho LangGraph Agent)."""
    active_mode = (mode or settings.llm_mode).strip().lower()
    if active_mode == "cloud" and settings.has_valid_groq_key:
        return get_groq_llm(temperature=temperature)
    return get_ollama_llm(temperature=temperature, model=ollama_model)


def get_hybrid_llm(
    temperature: float = 0.2,
    force_local: bool = False,
    mode: str | None = None,
) -> Runnable[Any, BaseMessage]:
    """
    Trả về Runnable theo chế độ Local-First:
    - mode='local' (mặc định): 100% Local Ollama.
    - mode='hybrid': Local Ollama chính, fallback Groq nếu Ollama không chạy.
    - mode='cloud': Groq chính, fallback Local Ollama nếu lỗi 429/mạng.
    """
    active_mode = "local" if force_local else (mode or settings.llm_mode).strip().lower()
    local_llm = get_ollama_llm(temperature=temperature)

    if active_mode == "local" or not settings.has_valid_groq_key:
        return local_llm

    cloud_llm = get_groq_llm(temperature=temperature)
    if active_mode == "cloud":
        return cloud_llm.with_fallbacks([local_llm])

    # mode == "hybrid": ưu tiên Local trước, lỗi mới chuyển Cloud
    return local_llm.with_fallbacks([cloud_llm])


def invoke_with_fallback(
    prompt: str,
    system_prompt: str | None = None,
    temperature: float = 0.2,
    force_local: bool = False,
    mode: str | None = None,
    ollama_model: str | None = None,
    groq_api_key_override: str | None = None,
) -> tuple[str, str]:
    """
    Gọi LLM theo chiến lược Local-First, có log rõ nguồn trả lời.

    Returns:
        tuple[response_text, provider_used]
    """
    messages: list[BaseMessage] = []
    if system_prompt:
        messages.append(SystemMessage(content=system_prompt))
    messages.append(HumanMessage(content=prompt))

    active_mode = "local" if force_local else (mode or settings.llm_mode).strip().lower()
    chosen_ollama = ollama_model or settings.ollama_model

    # Nhánh Cloud (chỉ chạy khi bật rõ mode='cloud' hoặc cố tình test override key)
    if active_mode == "cloud" or groq_api_key_override:
        if groq_api_key_override or settings.has_valid_groq_key:
            try:
                cloud = get_groq_llm(
                    temperature=temperature,
                    api_key=groq_api_key_override or settings.groq_api_key,
                )
                response = cloud.invoke(messages)
                return clean_model_output(str(response.content)), f"Groq Cloud ({settings.groq_model})"
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Groq gặp lỗi (%s: %s) -> Tự động chuyển về Local Ollama (%s)...",
                    type(exc).__name__,
                    exc,
                    chosen_ollama,
                )
        local = get_ollama_llm(temperature=temperature, model=chosen_ollama)
        response = local.invoke(messages)
        return clean_model_output(str(response.content)), f"Ollama Local ({chosen_ollama})"

    # Nhánh mặc định: Local-First (mode='local' hoặc 'hybrid')
    try:
        local = get_ollama_llm(temperature=temperature, model=chosen_ollama)
        response = local.invoke(messages)
        return clean_model_output(str(response.content)), f"Ollama Local ({chosen_ollama})"
    except Exception as exc:  # noqa: BLE001
        if active_mode == "hybrid" and settings.has_valid_groq_key:
            logger.warning(
                "Local Ollama gặp lỗi (%s: %s) -> Fallback sang Groq Cloud (%s)...",
                type(exc).__name__,
                exc,
                settings.groq_model,
            )
            cloud = get_groq_llm(temperature=temperature)
            response = cloud.invoke(messages)
            return clean_model_output(str(response.content)), f"Groq Cloud ({settings.groq_model})"
        raise
