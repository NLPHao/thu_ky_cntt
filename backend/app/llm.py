"""Module khởi tạo LLM với cơ chế Hybrid Fallback: Groq Cloud -> Local Ollama."""

from __future__ import annotations

import logging
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from langchain_groq import ChatGroq
from langchain_ollama import ChatOllama

from app.config import settings

logger = logging.getLogger(__name__)


def get_groq_llm(
    temperature: float = 0.2,
    api_key: str | None = None,
    model: str | None = None,
    timeout: int | None = None,
) -> ChatGroq:
    """Khởi tạo LLM chính chạy trên Groq Cloud API."""
    return ChatGroq(
        api_key=api_key or settings.groq_api_key,
        model=model or settings.groq_model,
        temperature=temperature,
        timeout=timeout or settings.groq_timeout,
        max_retries=1,  # Fail fast để fallback sang Ollama ngay khi lỗi 429/mạng
    )


def get_ollama_llm(
    temperature: float = 0.2,
    model: str | None = None,
    base_url: str | None = None,
) -> ChatOllama:
    """Khởi tạo LLM dự phòng chạy cục bộ qua Ollama (mặc định qwen2.5:3b)."""
    return ChatOllama(
        model=model or settings.ollama_model,
        base_url=base_url or settings.ollama_base_url,
        temperature=temperature,
    )


def get_hybrid_llm(
    temperature: float = 0.2,
    force_local: bool = False,
) -> Runnable[Any, BaseMessage]:
    """Trả về Runnable tích hợp fallback tự động (Groq -> Ollama) dùng cho RAG & LangGraph."""
    fallback_llm: BaseChatModel = get_ollama_llm(temperature=temperature)

    if force_local or not settings.has_valid_groq_key:
        if not force_local:
            logger.warning(
                "Chưa cấu hình GROQ_API_KEY hợp lệ -> sử dụng trực tiếp Local Ollama (%s).",
                settings.ollama_model,
            )
        return fallback_llm

    primary_llm: BaseChatModel = get_groq_llm(temperature=temperature)
    return primary_llm.with_fallbacks([fallback_llm])


def invoke_with_fallback(
    prompt: str,
    system_prompt: str | None = None,
    temperature: float = 0.2,
    force_local: bool = False,
    groq_api_key_override: str | None = None,
) -> tuple[str, str]:
    """
    Gọi LLM theo cơ chế Hybrid Fallback có log rõ nguồn phản hồi.

    Returns:
        tuple[response_text, provider_used]
    """
    messages: list[BaseMessage] = []
    if system_prompt:
        messages.append(SystemMessage(content=system_prompt))
    messages.append(HumanMessage(content=prompt))

    use_groq = (not force_local) and (
        bool(groq_api_key_override) or settings.has_valid_groq_key
    )

    if use_groq:
        try:
            primary = get_groq_llm(
                temperature=temperature,
                api_key=groq_api_key_override or settings.groq_api_key,
            )
            response = primary.invoke(messages)
            return str(response.content), f"Groq ({settings.groq_model})"
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Groq gặp lỗi (%s: %s) -> Tự động chuyển sang Local Ollama (%s)...",
                type(exc).__name__,
                exc,
                settings.ollama_model,
            )
    else:
        reason = "force_local=True" if force_local else "chưa cấu hình GROQ_API_KEY"
        logger.info(
            "Bỏ qua Groq (%s) -> Dùng Local Ollama (%s).",
            reason,
            settings.ollama_model,
        )

    fallback = get_ollama_llm(temperature=temperature)
    response = fallback.invoke(messages)
    return str(response.content), f"Ollama Local ({settings.ollama_model})"
